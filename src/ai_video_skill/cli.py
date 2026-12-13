"""The command line: init, validate, render, qa, captions and presets."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from . import __version__, ffmpeg, fonts, graph
from .storyboard import MOTIONS, SIZES, TRANSITIONS, Film, Problems, load, srt

EXITS = "Exit codes: 0 fine, 1 the storyboard or the video has problems, 2 wrong use, missing file or FFmpeg error."


class UsageError(Exception):
    pass


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except Problems as error:
        for at, message in error.items:
            print(f"error: {at}: {message}", file=sys.stderr)
        return 1
    except (UsageError, ffmpeg.FFmpegError, fonts.FontError, OSError, UnicodeDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-video-skill", description="Turn screenshots and a storyboard into an MP4.", epilog=EXITS
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def command(name: str, run, text: str, storyboard=True) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=text, description=text, epilog=EXITS)
        sub.set_defaults(run=run)
        if storyboard:
            sub.add_argument("storyboard", type=Path)
        return sub

    sub = command(
        "init", _init, "write a first storyboard.json for the pictures in a folder", storyboard=False
    )
    sub.add_argument("folder", type=Path, nargs="?", default=Path("."))
    command("validate", _validate, "check a storyboard and show its timeline")
    sub = command("render", _render, "render the MP4, and an .srt file when there are captions")
    sub.add_argument("--out", type=Path, help="output file in the project folder (default: STORYBOARD.mp4)")
    sub.add_argument("--force", action="store_true", help="replace existing output files")
    sub.add_argument("--dry-run", action="store_true", help="print the FFmpeg command and write nothing")
    sub.add_argument(
        "--threads",
        type=int,
        default=0,
        choices=range(0, 65),
        metavar="N",
        help="encoder threads (default: FFmpeg decides)",
    )
    sub.add_argument("--ffmpeg", help="FFmpeg program (default: $FFMPEG, then ffmpeg on the PATH)")
    sub = command("qa", _qa, "compare a finished video with its storyboard")
    sub.add_argument("video", type=Path)
    sub.add_argument("--json", action="store_true", help="print the findings as JSON")
    sub.add_argument("--sheet", type=Path, help="also write a PNG with one frame per shot")
    sub.add_argument("--force", action="store_true", help="replace an existing sheet")
    sub.add_argument("--ffmpeg", help="FFmpeg program (default: $FFMPEG, then ffmpeg on the PATH)")
    command("captions", _captions, "print the captions as SRT")
    command("presets", _presets, "list sizes, motions and transitions", storyboard=False)
    return parser


def _prepare(film: Film) -> fonts.Font | None:
    return fonts.Font.read(fonts.find(film.font)) if graph.needs_font(film) else None


def _init(args: argparse.Namespace) -> int:
    folder: Path = args.folder
    pictures = sorted(
        path.name for path in folder.iterdir() if path.suffix.lower() in (".png", ".jpg", ".jpeg")
    )
    if not pictures:
        raise UsageError(f"no PNG or JPEG files in {folder}")
    shots: list[dict] = [
        {"title": "Your headline", "subtitle": "One sentence about the product", "seconds": 2.5}
    ]
    shots += [
        {"image": name, "motion": "zoom-in", "seconds": 3, "caption": f"What {name} shows"}
        for name in pictures[:20]
    ]
    shots.append({"title": "Where to go next", "seconds": 2.5})
    target = folder / "storyboard.json"
    try:
        with target.open("x", encoding="utf-8") as file:
            file.write(
                json.dumps({"size": "landscape", "fps": 30, "shots": shots}, indent=2, ensure_ascii=False)
                + "\n"
            )
    except FileExistsError:
        raise UsageError(f"{target} already exists") from None
    print(f"{target}: {len(shots)} shots, replace the placeholder texts")
    return 0


def _validate(args: argparse.Namespace) -> int:
    film = load(args.storyboard)
    graph.build(film, _prepare(film), Path("out.mp4"))
    for number, shot in enumerate(film.shots):
        start, end = shot.start / film.fps, (shot.start + shot.frames) / film.fps
        name = shot.image.name if shot.image else f'"{shot.title}"'.replace("\n", " ")
        print(f"{number:>2}  {start:6.2f} - {end:6.2f} s  {shot.transition:<10}  {name}")
    print(f"ok: {len(film.shots)} shots, {film.seconds:.2f} s, {film.size[0]}x{film.size[1]}, {film.fps} fps")
    return 0


def _render(args: argparse.Namespace) -> int:
    film = load(args.storyboard)
    font = _prepare(film)
    output = (args.out or args.storyboard.with_suffix(".mp4")).resolve()
    if output.suffix.lower() != ".mp4":
        raise UsageError("--out must end with .mp4")
    if not output.is_relative_to(film.folder):
        raise UsageError(f"{output} is outside the project folder {film.folder}")
    captions = srt(film)
    side = output.with_suffix(".srt")
    partial = output.with_name(f".{output.stem}.{os.getpid()}.part")
    command = graph.build(film, font, output if args.dry_run else partial, args.threads)
    if args.dry_run:
        print("# The command runs in a temporary folder with these files:")
        if font:
            print(f"# font: copy of {font.path}")
        for name, text in command.texts.items():
            print(f"# {name}: {text}")
        print(shlex.join(["ffmpeg", *command.args]))
        return 0
    for path in [output, *([side] if captions else [])]:
        if path.exists() and not args.force:
            raise UsageError(f"{path} already exists, use --force to replace it")
    program = ffmpeg.find(args.ffmpeg)
    output.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.render(program, command, font.path if font else None, output)
    print(
        f"{output}: {film.seconds:.2f} s, {film.size[0]}x{film.size[1]}, {output.stat().st_size / 1e6:.1f} MB"
    )
    if captions:
        temporary = side.with_name(f".{side.stem}.{os.getpid()}.srt.part")
        temporary.write_text(captions, "utf-8")
        os.replace(temporary, side)
        print(f"{side}: {captions.count(' --> ')} captions")
    return 0


def _qa(args: argparse.Namespace) -> int:
    film = load(args.storyboard)
    if not args.video.is_file():
        raise UsageError(f"{args.video} does not exist")
    if args.sheet and args.sheet.suffix.lower() != ".png":
        raise UsageError("--sheet must end with .png")
    if args.sheet and args.sheet.exists() and not args.force:
        raise UsageError(f"{args.sheet} already exists, use --force to replace it")
    program = ffmpeg.find(args.ffmpeg)
    found = ffmpeg.examine(program, film, args.video)
    if args.sheet:
        ffmpeg.sheet(program, film, args.video, args.sheet)
    if args.json:
        print(json.dumps({"ok": not found, "findings": found}, indent=2))
    else:
        for item in found:
            print(f"{item['check']}: {item['message']}")
        print(f"{len(found)} finding(s)")
    return 1 if found else 0


def _captions(args: argparse.Namespace) -> int:
    print(srt(load(args.storyboard)), end="")
    return 0


def _presets(args: argparse.Namespace) -> int:
    print("Sizes\n" + "\n".join(f"  {name:<12} {w}x{h}" for name, (w, h) in SIZES.items()))
    print("\nMotions\n" + "\n".join(f"  {name:<12} {text}" for name, text in MOTIONS.items()))
    print("\nTransitions\n  " + ", ".join(TRANSITIONS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
