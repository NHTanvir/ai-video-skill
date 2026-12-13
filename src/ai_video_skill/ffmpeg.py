"""Run FFmpeg, always with a list of arguments and never through a shell, and check the finished file."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .graph import Command
from .storyboard import Film


class FFmpegError(Exception):
    pass


def find(wanted: str | None) -> str:
    name = wanted or os.environ.get("FFMPEG") or "ffmpeg"
    path = shutil.which(name)
    if not path:
        raise FFmpegError(f"{name} was not found, install FFmpeg or pass --ffmpeg PATH")
    return str(Path(path).resolve())


def render(ffmpeg: str, command: Command, font: Path | None, output: Path) -> None:
    """Render to a new file beside the output and rename it at the end, so a failed run leaves nothing behind."""
    partial = Path(command.args[-1])
    with tempfile.TemporaryDirectory(prefix="ai-video-") as folder:
        for name, text in command.texts.items():
            Path(folder, name).write_text(text, "utf-8", newline="")
        if font:
            shutil.copyfile(font, Path(folder, "font"))
        try:
            done = _run([ffmpeg, *command.args], folder)
            if done.returncode != 0:
                raise FFmpegError(f"FFmpeg failed:\n{done.stderr.strip()[-2000:]}")
            os.replace(partial, output)
        finally:
            partial.unlink(missing_ok=True)


def _run(args: list[str], folder: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=folder,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
    )


def examine(ffmpeg: str, film: Film, video: Path) -> list[dict]:
    """Decode the whole video once and compare it with the storyboard."""
    detect = ["-vf", "blackdetect=d=0.3:pix_th=0.02:pic_th=0.995", "-af", "silencedetect=n=-50dB:d=1,ebur128"]
    args = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-nostats",
        "-progress",
        "pipe:1",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-i",
        str(video.resolve()),
    ]
    done = _run([*args, *detect, "-f", "null", "-"])
    if done.returncode != 0:
        raise FFmpegError(f"FFmpeg can't read {video}:\n{done.stderr.strip()[-600:]}")
    return findings(film, done.stdout, done.stderr)


def findings(film: Film, progress: str, log: str) -> list[dict]:
    """Turn the output of FFmpeg's detectors into a list of problems."""
    found: list[dict] = []

    def say(check: str, message: str, **more: float) -> None:
        found.append({"check": check, "message": message, **more})

    counts = re.findall(r"^frame=\s*(\d+)", progress, re.M)
    frames = int(counts[-1]) if counts else 0
    if frames != film.frames:
        say("length", f"has {frames} frames, the storyboard gives {film.frames} ({film.seconds:.2f} s)")
    stream = re.search(r"Stream #\S+.*?Video:.*?\b(\d{2,5})x(\d{2,5})\b", log)
    size = (int(stream[1]), int(stream[2])) if stream else None
    if size != film.size:
        say(
            "size",
            f"is {size[0]}x{size[1]}, the storyboard says {film.size[0]}x{film.size[1]}"
            if size
            else "has no picture",
        )
    for start, end in re.findall(r"black_start:\s*([\d.]+) black_end:\s*([\d.]+)", log):
        say(
            "black",
            f"black picture from {float(start):.2f} s to {float(end):.2f} s",
            start=float(start),
            end=float(end),
        )
    has_sound = re.search(r"Stream #\S+.*?Audio:", log) is not None
    if film.music and not has_sound:
        say("sound", "the storyboard has music, the video has no sound")
    if has_sound:
        starts = [float(value) for value in re.findall(r"silence_start: (-?[\d.]+)", log)]
        ends = [float(value) for value in re.findall(r"silence_end: (-?[\d.]+)", log)]
        for index, start in enumerate(starts):
            end = ends[index] if index < len(ends) else film.seconds
            say(
                "silence", f"no sound from {max(0, start):.2f} s to {end:.2f} s", start=max(0, start), end=end
            )
        levels = re.findall(r"^\s*I:\s+(-?[\d.]+) LUFS", log, re.M)
        if levels and not -18 <= float(levels[-1]) <= -10:
            say("loudness", f"is {levels[-1]} LUFS, the target is -14", lufs=float(levels[-1]))
    return found


def sheet(ffmpeg: str, film: Film, video: Path, picture: Path) -> None:
    """One frame from the middle of each shot, side by side, for a quick look."""
    middles = [shot.start + (shot.overlap + shot.frames) // 2 for shot in film.shots]
    columns = 2 if len(middles) == 4 else min(3, len(middles))
    rows = -(-len(middles) // columns)
    chosen = "+".join(f"eq(n,{frame})" for frame in middles)
    graph = f"select='{chosen}',scale=480:-2,tile={columns}x{rows}:padding=8:margin=8:color=gray"
    args = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "mov",
        "-i",
        str(video.resolve()),
    ]
    done = _run(
        [
            *args,
            "-vf",
            graph,
            "-fps_mode",
            "passthrough",
            "-frames:v",
            "1",
            "-update",
            "1",
            str(picture.resolve()),
        ]
    )
    if done.returncode != 0 or not picture.is_file():
        raise FFmpegError(f"FFmpeg can't make the sheet:\n{done.stderr.strip()[-600:]}")
