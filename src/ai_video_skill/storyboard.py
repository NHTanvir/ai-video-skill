"""Read and check a storyboard, and work out when each shot starts."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

SIZES = {"landscape": (1920, 1080), "square": (1080, 1080), "vertical": (1080, 1920)}
MOTIONS = {
    "hold": "no movement",
    "zoom-in": "slowly closer to the middle",
    "zoom-out": "slowly away from the middle",
    "pan-left": "the view moves to the left",
    "pan-right": "the view moves to the right",
    "scroll-down": "from top to bottom of a tall page screenshot",
}
TRANSITIONS = ("cut", "fade", "dissolve", "slideleft", "slideright", "wipeleft", "wiperight", "circleopen")
AUDIO = {
    ".mp3": "mp3",
    ".wav": "wav",
    ".flac": "flac",
    ".ogg": "ogg",
    ".opus": "ogg",
    ".m4a": "mov",
    ".aac": "aac",
}

FILM_FIELDS = ("size", "fps", "bpm", "music", "font", "background", "color", "burn_captions", "shots")
TIME_FIELDS = ("seconds", "beats", "transition", "transition_seconds")
IMAGE_FIELDS = ("image", "motion", "fit", "caption", "background", *TIME_FIELDS)
CARD_FIELDS = ("title", "subtitle", "background", "color", *TIME_FIELDS)
MAX_SHOTS, MAX_SECONDS, MAX_TEXT = 60, 600, 300


class Problems(Exception):
    """Mistakes in a storyboard: pairs of JSON path and message."""

    def __init__(self, items: list[tuple[str, str]]):
        super().__init__("\n".join(f"{at}: {message}" for at, message in items))
        self.items = items


@dataclass(frozen=True)
class Shot:
    at: str
    frames: int
    start: int  # first frame in the film, counted from 0
    overlap: int  # frames shared with the shot before it
    transition: str
    background: str
    color: str
    image: Path | None = None
    motion: str = "zoom-in"
    fit: str = "contain"
    caption: str = ""
    title: str = ""
    subtitle: str = ""


@dataclass(frozen=True)
class Film:
    folder: Path
    size: tuple[int, int]
    fps: int
    shots: tuple[Shot, ...]
    music: Path | None
    font: Path | None
    burn_captions: bool

    @property
    def frames(self) -> int:
        return self.shots[-1].start + self.shots[-1].frames

    @property
    def seconds(self) -> float:
        return self.frames / self.fps


def inside(folder: Path, name: str) -> Path:
    """The real path of a file in the project folder. Links that lead out of the folder are refused too."""
    path = (folder / name).resolve()
    if not path.is_relative_to(folder):
        raise ValueError("is outside the project folder")
    if not path.is_file():
        raise ValueError(f"file {name!r} does not exist in the project folder")
    return path


def load(file: Path) -> Film:
    """Read a storyboard. Raises OSError when it can't be read and Problems when something in it is wrong."""
    text = file.read_text("utf-8-sig")
    try:
        data = json.loads(text)
    except ValueError as error:
        raise Problems([(str(file), f"is not valid JSON: {error}")]) from None
    return parse(data, file.resolve().parent)


def parse(data: object, folder: Path) -> Film:
    if not isinstance(data, dict):
        raise Problems([("storyboard", 'must be an object like {"shots": [...]}')])
    reader = _Reader(folder.resolve())
    reader.unknown(data, "", FILM_FIELDS)
    size = reader.size(data.get("size", "landscape"))
    fps = int(reader.number(data, "", "fps", 30, 10, 60, whole=True))
    bpm = reader.number(data, "", "bpm", 0, 40, 240)
    background = reader.hex(data, "", "background", "#101418")
    color = reader.hex(data, "", "color", "#FFFFFF")
    music = reader.file(data, "", "music", tuple(AUDIO))
    font = reader.file(data, "", "font", (".ttf", ".otf"))
    burn = data.get("burn_captions", True)
    if not isinstance(burn, bool):
        reader.say("burn_captions", "must be true or false")
    raw_shots = data.get("shots")
    if not isinstance(raw_shots, list) or not 1 <= len(raw_shots) <= MAX_SHOTS:
        reader.say("shots", f"must be a list of 1 to {MAX_SHOTS} shots")
        raw_shots = []

    shots: list[Shot] = []
    end = 0
    for index, raw in enumerate(raw_shots):
        at = f"shots[{index}]"
        if not isinstance(raw, dict):
            reader.say(at, "must be an object")
            continue
        if ("image" in raw) == ("title" in raw):
            reader.say(at, 'needs either "image" or "title"')
            continue
        is_image = "image" in raw
        reader.unknown(raw, f"{at}.", IMAGE_FIELDS if is_image else CARD_FIELDS)
        frames = reader.duration(raw, at, fps, bpm)
        transition = reader.choice(raw, at, "transition", "cut" if index == 0 else "fade", TRANSITIONS)
        overlap = 0
        if index == 0 and transition != "cut":
            reader.say(f"{at}.transition", "the first shot has nothing before it, remove the transition")
        elif transition != "cut":
            overlap = max(1, round(reader.number(raw, f"{at}.", "transition_seconds", 0.5, 0.1, 5) * fps))
        elif "transition_seconds" in raw:
            reader.say(
                f"{at}.transition_seconds", "a cut has no length, remove it or choose another transition"
            )
        if shots and overlap + shots[-1].overlap > shots[-1].frames:
            reader.say(
                f"{at}.transition_seconds",
                f"the transitions are longer than {shots[-1].at}, make that shot longer",
            )
        if overlap >= frames:
            reader.say(f"{at}.transition_seconds", "the transition is as long as the shot or longer")
        common = {
            "at": at,
            "frames": frames,
            "start": end - overlap,
            "overlap": overlap,
            "transition": transition,
            "background": reader.hex(raw, f"{at}.", "background", background),
            "color": reader.hex(raw, f"{at}.", "color", color),
        }
        end += frames - overlap
        if is_image:
            shots.append(
                Shot(
                    **common,
                    image=reader.file(raw, f"{at}.", "image", (".png", ".jpg", ".jpeg")),
                    motion=reader.choice(raw, at, "motion", "zoom-in", tuple(MOTIONS)),
                    fit=reader.choice(raw, at, "fit", "contain", ("contain", "cover")),
                    caption=reader.text(raw, at, "caption"),
                )
            )
        else:
            shots.append(
                Shot(**common, title=reader.text(raw, at, "title"), subtitle=reader.text(raw, at, "subtitle"))
            )
    if end > MAX_SECONDS * fps:
        reader.say("shots", f"the film would be {end / fps:.0f} seconds long, {MAX_SECONDS} is the most")
    if reader.problems:
        raise Problems(reader.problems)
    return Film(folder.resolve(), size, fps, tuple(shots), music, font, burn)


class _Reader:
    """Reads fields and collects every mistake, so that all of them can be fixed in one go."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.problems: list[tuple[str, str]] = []

    def say(self, at: str, message: str) -> None:
        self.problems.append((at, message))

    def unknown(self, raw: dict, at: str, known: tuple[str, ...]) -> None:
        for key in raw:
            if key not in known:
                self.say(f"{at}{key}", f"unknown field, use {', '.join(known)}")

    def number(
        self, raw: dict, at: str, key: str, default: float, low: float, high: float, whole=False
    ) -> float:
        if key not in raw:
            return default
        value = raw[key]
        good = isinstance(value, int if whole else (int, float)) and not isinstance(value, bool)
        if not good or not math.isfinite(value) or not low <= value <= high:
            self.say(f"{at}{key}", f"must be a {'whole ' if whole else ''}number from {low:g} to {high:g}")
            return default or low
        return value

    def duration(self, raw: dict, at: str, fps: int, bpm: float) -> int:
        if "seconds" in raw and "beats" in raw:
            self.say(at, 'use "seconds" or "beats", not both')
        if "beats" in raw:
            if not bpm:
                self.say(f"{at}.beats", 'needs "bpm" at the top of the storyboard')
            return max(1, round(self.number(raw, f"{at}.", "beats", 4, 1, 64) * 60 / (bpm or 120) * fps))
        return round(self.number(raw, f"{at}.", "seconds", 3, 0.5, 60) * fps)

    def choice(self, raw: dict, at: str, key: str, default: str, allowed: tuple[str, ...]) -> str:
        value = raw.get(key, default)
        if value not in allowed:
            self.say(f"{at}.{key}", f"must be one of {', '.join(allowed)}")
            return default
        return value

    def text(self, raw: dict, at: str, key: str) -> str:
        value = raw.get(key, "")
        if not isinstance(value, str) or (key in raw and not value.strip()) or len(value) > MAX_TEXT:
            self.say(f"{at}.{key}", f"must be text with 1 to {MAX_TEXT} characters")
            return ""
        lines = value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        return "\n".join(re.sub(r"[\x00-\x1f\x7f]+", " ", line).strip() for line in lines).strip()

    def hex(self, raw: dict, at: str, key: str, default: str) -> str:
        value = raw.get(key, default)
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            self.say(f"{at}{key}", "must be a colour like #1A2B3C")
            return default
        return value

    def size(self, value: object) -> tuple[int, int]:
        if isinstance(value, str) and value in SIZES:
            return SIZES[value]
        if (
            isinstance(value, list)
            and len(value) == 2
            and all(type(n) is int and 128 <= n <= 3840 and n % 2 == 0 for n in value)
        ):
            return (value[0], value[1])
        self.say("size", f"must be {', '.join(SIZES)}, or [width, height] with even numbers from 128 to 3840")
        return SIZES["landscape"]

    def file(self, raw: dict, at: str, key: str, endings: tuple[str, ...]) -> Path | None:
        if key not in raw:
            return None
        value = raw[key]
        if not isinstance(value, str) or not value or "\0" in value:
            self.say(f"{at}{key}", "must be the path of a file")
            return None
        try:
            path = inside(self.folder, value)
        except (ValueError, OSError) as error:
            self.say(f"{at}{key}", str(error))
            return None
        if path.suffix.lower() not in endings:
            self.say(f"{at}{key}", f"must be a {', '.join(endings)} file")
            return None
        if key == "image":
            with path.open("rb") as file:
                start = file.read(8)
            if start != b"\x89PNG\r\n\x1a\n" and start[:3] != b"\xff\xd8\xff":
                self.say(f"{at}{key}", f"{value!r} is not a PNG or JPEG picture")
                return None
        return path


def srt(film: Film) -> str:
    """Captions as SubRip text. During a cross-fade one caption follows the other in the middle of it."""
    cues = []
    for index, shot in enumerate(film.shots):
        if not shot.caption:
            continue
        after = film.shots[index + 1] if index + 1 < len(film.shots) else None
        start = (shot.start + shot.overlap / 2) / film.fps
        end = (after.start + after.overlap / 2) / film.fps if after else film.seconds
        cues.append(
            f"{len(cues) + 1}\n{_stamp(start)} --> {_stamp(end)}\n{re.sub(chr(10) + '+', chr(10), shot.caption)}\n"
        )
    return "\n".join(cues)


def _stamp(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    return f"{milliseconds // 3600000:02}:{milliseconds // 60000 % 60:02}:{milliseconds // 1000 % 60:02},{milliseconds % 1000:03}"
