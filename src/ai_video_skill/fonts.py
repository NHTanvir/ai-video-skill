"""Find a font, measure text and break it into lines. drawtext does not wrap, so this must happen before."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

COMMON = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)


class FontError(Exception):
    pass


def find(wanted: Path | None) -> Path:
    if wanted:
        return wanted
    for name in COMMON:
        if Path(name).is_file():
            return Path(name)
    raise FontError('no font found, put a .ttf or .otf file in the project folder and name it in "font"')


@dataclass
class Font:
    path: Path
    glyphs: dict[int, int]
    widths: list[float]  # in em, by glyph number

    @classmethod
    def read(cls, path: Path) -> Font:
        data = path.read_bytes()
        try:
            if data[:4] not in (b"\0\1\0\0", b"OTTO", b"true"):
                raise FontError(f"{path.name} is not a TTF or OTF font")
            tables = {}
            for i in range(struct.unpack_from(">H", data, 4)[0]):
                tag, _, offset, length = struct.unpack_from(">4sIII", data, 12 + 16 * i)
                tables[tag] = data[offset : offset + length]
            em = struct.unpack_from(">H", tables[b"head"], 18)[0]
            count = struct.unpack_from(">H", tables[b"hhea"], 34)[0]
            widths = [struct.unpack_from(">H", tables[b"hmtx"], 4 * i)[0] / em for i in range(count)]
            glyphs = _characters(tables[b"cmap"])
        except (struct.error, KeyError, IndexError, ZeroDivisionError):
            raise FontError(f"{path.name} can't be read as a font") from None
        if not glyphs or not widths:
            raise FontError(f"{path.name} has no Unicode characters")
        return cls(path, glyphs, widths)

    def width(self, text: str) -> float:
        """Width of a line in em."""
        return sum(self.widths[min(self.glyphs.get(ord(char), 0), len(self.widths) - 1)] for char in text)

    def missing(self, text: str) -> list[str]:
        return sorted({char for char in text if not char.isspace() and ord(char) not in self.glyphs})

    def wrap(self, text: str, width: float) -> list[str]:
        """Break text so that each line is at most `width` em wide, if its words allow that."""
        lines = []
        for paragraph in text.split("\n"):
            line = ""
            for word in paragraph.split():
                longer = f"{line} {word}" if line else word
                if line and self.width(longer) > width:
                    lines.append(line)
                    line = word
                else:
                    line = longer
            lines.append(line)
        return lines

    def fit(self, text: str, sizes: list[int], width: int, max_lines: int) -> tuple[int, list[str]] | None:
        """The largest of the sizes at which the text fits, with its lines, or None."""
        for size in sizes:
            lines = self.wrap(text, width / size)
            if len(lines) <= max_lines and all(self.width(line) * size <= width for line in lines):
                return size, lines
        return None


def _characters(cmap: bytes) -> dict[int, int]:
    glyphs: dict[int, int] = {}
    for i in range(struct.unpack_from(">H", cmap, 2)[0]):
        at = struct.unpack_from(">I", cmap, 4 + 8 * i + 4)[0]
        kind = struct.unpack_from(">H", cmap, at)[0]
        if kind == 12:
            for group in range(struct.unpack_from(">I", cmap, at + 12)[0]):
                start, end, first = struct.unpack_from(">III", cmap, at + 16 + 12 * group)
                glyphs.update((code, first + code - start) for code in range(start, min(end, 0x10FFFF) + 1))
        elif kind == 4:
            size = struct.unpack_from(">H", cmap, at + 6)[0]
            for segment in range(0, size, 2):
                end = struct.unpack_from(">H", cmap, at + 14 + segment)[0]
                start, delta, offset = (
                    struct.unpack_from(">H", cmap, at + 16 + n * size + segment)[0] for n in (1, 2, 3)
                )
                slot = at + 16 + 3 * size + segment
                for code in range(start, min(end, 0xFFFE) + 1):
                    found = (
                        struct.unpack_from(">H", cmap, slot + offset + 2 * (code - start))[0]
                        if offset
                        else code
                    )
                    glyph = (found + delta) & 0xFFFF if found or not offset else 0
                    if glyph:
                        glyphs.setdefault(code, glyph)
    return glyphs
