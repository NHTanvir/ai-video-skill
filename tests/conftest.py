import os
import shutil
import struct
import zlib

import pytest


def png(path, width=64, height=48, color=(200, 120, 40)):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = (b"\0" + bytes(color) * width) * height
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def project(tmp_path):
    """A project folder with two pictures."""
    folder = tmp_path / "project"
    folder.mkdir()
    png(folder / "a.png")
    png(folder / "b.png", 40, 200, (20, 90, 60))
    return folder.resolve()


@pytest.fixture
def ffmpeg():
    program = shutil.which(os.environ.get("FFMPEG") or "ffmpeg")
    if not program:
        assert not os.environ.get("REQUIRE_FFMPEG"), "CI must run the render tests"
        pytest.skip("FFmpeg is not installed")
    return program
