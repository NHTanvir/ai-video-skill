from pathlib import Path

import pytest

from ai_video_skill.ffmpeg import findings
from ai_video_skill.fonts import Font
from ai_video_skill.graph import build
from ai_video_skill.storyboard import Problems, parse

NASTY = 'Save 50%: it\'s %{pts} \\n [a];"b", c'


def font(letters=range(32, 127)):
    """Every character is half an em wide."""
    return Font(Path("test.ttf"), dict.fromkeys(letters, 0), [0.5])


def graph(command):
    return command.args[command.args.index("-filter_complex") + 1]


def test_text_goes_to_files_and_never_into_the_graph(project):
    film = parse({"shots": [{"title": NASTY}, {"image": "a.png", "caption": NASTY}]}, project)
    command = build(film, font(), project / "out.mp4")
    assert " ".join(command.texts.values()) == f"{NASTY} {NASTY}"
    assert "Save" not in " ".join(command.args)
    assert graph(command).count("expansion=none") == graph(command).count("drawtext=") == len(command.texts)


def test_offsets_follow_the_timeline(project):
    shots = [
        {"title": "a", "seconds": 2},
        {"title": "b", "seconds": 2},
        {"title": "c", "seconds": 2, "transition": "wipeleft"},
    ]
    command = build(parse({"shots": shots}, project), font(), project / "out.mp4")
    assert "xfade=transition=fade:duration=0.500000:offset=1.500000" in graph(command)
    assert "xfade=transition=wipeleft:duration=0.500000:offset=3.000000" in graph(command)
    assert command.args[command.args.index("-frames:v") + 1] == "150"


def test_inputs_can_open_local_files_only(project):
    (project / "t.mp3").write_bytes(b"x")
    command = build(
        parse({"music": "t.mp3", "shots": [{"image": "a.png"}]}, project), None, project / "out.mp4"
    )
    inputs = [i for i, part in enumerate(command.args) if part == "-i"]
    assert len(inputs) == 2
    assert all(command.args[i - 2 : i] == ["-protocol_whitelist", "file"] for i in inputs)
    assert command.args[inputs[1] - 4 : inputs[1] - 2] == ["-f", "mp3"]


def test_words_wrap_and_shrink():
    assert font().wrap("one two three", 4) == ["one two", "three"]
    assert font().fit("a" * 20, [100, 50], 500, 1) == (50, ["a" * 20])
    assert font().fit("a" * 30, [100, 50], 500, 3) is None


def test_long_text_and_missing_glyphs_are_reported(project):
    film = parse(
        {"shots": [{"title": "word " * 50}, {"image": "a.png", "caption": "Go \U0001f680"}]}, project
    )
    with pytest.raises(Problems) as error:
        build(film, font(), project / "out.mp4")
    assert [at for at, _ in error.value.items] == ["shots[0].title", "shots[1].caption"]
    assert "U+1F680" in str(error.value)


def test_detector_output_becomes_findings(project):
    (project / "t.mp3").write_bytes(b"x")
    film = parse({"size": "square", "music": "t.mp3", "shots": [{"title": "a", "seconds": 4}]}, project)
    log = """
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p, 640x360, 30 fps
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo
[blackdetect @ 0x1] black_start:1.5 black_end:2.25 black_duration:0.75
[silencedetect @ 0x1] silence_start: 2.5
    I:         -24.0 LUFS
"""
    found = findings(film, "frame=10\nframe=90\n", log)
    assert [item["check"] for item in found] == ["length", "size", "black", "silence", "loudness"]
    assert (found[2]["start"], found[2]["end"], found[3]["end"]) == (1.5, 2.25, 4.0)
