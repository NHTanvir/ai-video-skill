"""Build the FFmpeg command for a film.

Text never becomes part of the filter graph: each line is written to a text file in a working folder, and drawtext reads
it with expansion turned off. Colons, quotes, percent signs and backslashes therefore need no escaping.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .fonts import Font
from .storyboard import AUDIO, Film, Problems, Shot

ZOOM = 0.12
LINE = 1.3  # line height as a multiple of the font size


@dataclass
class Command:
    args: list[str]
    texts: dict[str, str] = field(default_factory=dict)  # files to write into the working folder


def needs_font(film: Film) -> bool:
    return any(shot.title or (shot.caption and film.burn_captions) for shot in film.shots)


def build(film: Film, font: Font | None, output: Path, threads: int = 0) -> Command:
    """The arguments after `ffmpeg`. The command must run in a folder with `texts` and the font as "font"."""
    width, height = film.size
    inputs: list[str] = []
    chains: list[str] = []
    texts: dict[str, str] = {}
    problems: list[tuple[str, str]] = []
    source = 0
    for index, shot in enumerate(film.shots):
        if shot.image:
            # image2 without a pattern: "%d" in a file name is only a file name.
            inputs += [
                "-f",
                "image2",
                "-pattern_type",
                "none",
                "-framerate",
                str(film.fps),
                "-i",
                str(shot.image),
            ]
            filters = [f"[{source}:v]{_picture(shot, width, height, film.fps)}"]
            source += 1
        else:
            filters = [f"color=c={_color(shot.background)}:s={width}x{height}:r={film.fps}"]
        if font:
            filters += _words(film, shot, font, texts, problems)
        filters += [f"trim=end_frame={shot.frames}", _clock(film.fps), "setsar=1", "format=yuv420p"]
        chains.append(",".join(filters) + f"[s{index}]")
    if problems:
        raise Problems(problems)

    last = "s0"
    for index, shot in enumerate(film.shots[1:], 1):
        if shot.transition == "cut":
            join = "concat=n=2:v=1:a=0"
        else:
            join = f"xfade=transition={shot.transition}:duration={shot.overlap / film.fps:.6f}:offset={shot.start / film.fps:.6f}"
        chains.append(f"[{last}][s{index}]{join},{_clock(film.fps)}[f{index}]")
        last = f"f{index}"
    sound: list[str] = ["-an"]
    if film.music:
        inputs += ["-stream_loop", "-1", "-f", AUDIO[film.music.suffix.lower()], "-i", str(film.music)]
        fade = min(1.5, film.seconds / 4)
        chains.append(
            f"[{source}:a:0]atrim=duration={film.seconds:.6f},asetpts=PTS-STARTPTS,loudnorm=I=-14:TP=-1.5:LRA=11,"
            f"aresample=48000,afade=t=in:d=0.2,afade=t=out:st={film.seconds - fade:.6f}:d={fade:.6f}[music]"
        )
        sound = ["-map", "[music]", "-c:a", "aac", "-b:a", "160k"]
    args = ["-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
    for part in inputs:
        # No input may open anything but files on this computer.
        args += ["-protocol_whitelist", "file", part] if part == "-i" else [part]
    args += ["-filter_complex", ";".join(chains), "-map", f"[{last}]"]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(film.fps)]
    args += ["-frames:v", str(film.frames), *sound, "-movflags", "+faststart"]
    if threads:
        args += ["-threads", str(threads)]
    return Command([*args, "-f", "mp4", str(output)], texts)


def _color(value: str) -> str:
    return "0x" + value[1:]


def _clock(fps: int) -> str:
    """Number the frames again from 0. xfade needs a constant frame rate and the same time base on both sides."""
    return f"setpts=N/{fps}/TB,fps={fps},settb=1/{fps}"


def _picture(shot: Shot, width: int, height: int, fps: int) -> str:
    """Scale a picture to the frame and move it. Movement is calculated at twice the size, which keeps it smooth."""
    frames = shot.frames
    if shot.motion == "scroll-down":
        step = f"(n/{max(1, frames - 1)})"
        return (
            f"scale={width}:-2:flags=lanczos,pad={width}:'max(ih,{height})':0:(oh-ih)/2:{_color(shot.background)},setsar=1,"
            f"loop=loop={frames - 1}:size=1:start=0,setpts=N/{fps}/TB,crop={width}:{height}:0:'(ih-oh)*{step}*{step}*(3-2*{step})'"
        )
    big = f"{width * 2}:{height * 2}"
    if shot.fit == "cover":
        box = f"scale={big}:force_original_aspect_ratio=increase:flags=lanczos,crop={big}"
    else:
        box = f"scale={big}:force_original_aspect_ratio=decrease:flags=lanczos,pad={big}:(ow-iw)/2:(oh-ih)/2:{_color(shot.background)}"
    part = f"(on/{max(1, frames - 1)})"
    middle = "(iw-iw/zoom)/2"
    zoom, x = {
        "hold": ("1", middle),
        "zoom-in": (f"1+{ZOOM}*{part}", middle),
        "zoom-out": (f"{1 + ZOOM}-{ZOOM}*{part}", middle),
        "pan-right": (str(1 + ZOOM), f"(iw-iw/zoom)*{part}"),
        "pan-left": (str(1 + ZOOM), f"(iw-iw/zoom)*(1-{part})"),
    }[shot.motion]
    return f"{box},setsar=1,zoompan=z='{zoom}':x='{x}':y='(ih-ih/zoom)/2':d={frames}:s={width}x{height}:fps={fps}"


def _words(
    film: Film, shot: Shot, font: Font, texts: dict[str, str], problems: list[tuple[str, str]]
) -> list[str]:
    """Title and subtitle in the middle of a card, or a caption in a box at the bottom of a picture."""
    width, height = film.size
    unit = min(width, height)
    room = int(width * 0.84)
    blocks: list[tuple[int, list[str]]] = []
    caption = shot.caption if film.burn_captions else ""
    for name, text, sizes, most in (
        ("title", shot.title, (0.11, 0.095, 0.08, 0.068, 0.058), 4),
        ("subtitle", shot.subtitle, (0.046, 0.04, 0.035), 3),
        ("caption", caption, (0.046, 0.04, 0.035), 3),
    ):
        if not text:
            continue
        missing = font.missing(text)
        if missing:
            shown = ", ".join(f'"{char}" (U+{ord(char):04X})' for char in missing[:8])
            problems.append((f"{shot.at}.{name}", f"the font {font.path.name} has no {shown}"))
            continue
        fitted = font.fit(text, [round(unit * size) for size in sizes], room, most)
        if not fitted:
            problems.append(
                (f"{shot.at}.{name}", f"is too long for {most} lines in the smallest size, shorten it")
            )
            continue
        blocks.append(fitted)
    heights = [round(size * LINE) * len(lines) for size, lines in blocks]
    gap = round(unit * 0.03)
    total = sum(heights) + gap * (len(heights) - 1)
    filters = []
    if caption and blocks:
        size, lines = blocks[0]
        pad = round(size * 0.55)
        box = min(width, round(max(font.width(line) for line in lines) * size) + 2 * pad)
        top = height - round(height * 0.06) - total - pad
        filters.append(
            f"drawbox=x={(width - box) // 2}:y={top - pad}:w={box}:h={total + 2 * pad}:color=black@0.72:t=fill"
        )
        color = "0xFFFFFF"
    else:
        top = (height - total) // 2
        color = _color(shot.color)
    for (size, lines), block in zip(blocks, heights, strict=True):
        step = round(size * LINE)
        for number, line in enumerate(lines):
            if not line:
                continue
            name = f"text{len(texts)}.txt"
            texts[name] = line
            baseline = top + number * step + round(step * 0.5 + size * 0.36)
            filters.append(
                f"drawtext=fontfile=font:textfile={name}:expansion=none:fontsize={size}:fontcolor={color}"
                f":x=(w-text_w)/2:y={baseline}-ascent"
            )
        top += block + gap
    return filters
