import json
import math
import struct
import wave

import pytest

from ai_video_skill.cli import main


def write(project, **data):
    path = project / "storyboard.json"
    path.write_text(json.dumps({"size": [320, 180], "fps": 10, **data}), "utf-8")
    return str(path)


def test_init_makes_a_storyboard_once(project, capsys):
    assert main(["init", str(project)]) == 0
    shots = json.loads((project / "storyboard.json").read_text("utf-8"))["shots"]
    assert [shot.get("image") for shot in shots] == [None, "a.png", "b.png", None]
    assert main(["init", str(project)]) == 2
    assert "already exists" in capsys.readouterr().err


def test_dry_run_prints_the_command_and_writes_nothing(project, capsys):
    story = write(project, shots=[{"image": "a.png"}, {"image": "b.png", "motion": "scroll-down"}])
    before = sorted(project.iterdir())
    assert main(["render", story, "--dry-run"]) == 0
    assert "ffmpeg -hide_banner" in capsys.readouterr().out
    assert sorted(project.iterdir()) == before


def test_exit_codes(project, capsys):
    story = write(project, shots=[{"image": "a.png"}])
    assert main(["validate", story]) == 0
    assert "ok: 1 shots, 3.00 s, 320x180, 10 fps" in capsys.readouterr().out
    assert main(["validate", str(project / "none.json")]) == 2
    assert main(["render", story, "--ffmpeg", "no-such-ffmpeg"]) == 2
    assert "install FFmpeg" in capsys.readouterr().err
    assert main(["render", story, "--out", str(project.parent / "x.mp4")]) == 2
    assert "outside the project folder" in capsys.readouterr().err
    assert main(["validate", write(project, shots=[{"image": "nope.png"}])]) == 1
    assert "shots[0].image: file 'nope.png' does not exist" in capsys.readouterr().err
    (project / "storyboard.json").write_text("{", "utf-8")
    assert main(["validate", story]) == 1


def test_existing_files_are_kept_without_force(project, capsys):
    story = write(project, shots=[{"image": "a.png"}])
    (project / "storyboard.mp4").write_text("mine")
    assert main(["render", story]) == 2
    assert "--force" in capsys.readouterr().err
    assert (project / "storyboard.mp4").read_text() == "mine"


def tone(path, seconds=1):
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", ""))
        file.writeframes(
            b"".join(struct.pack("<h", int(9000 * math.sin(i / 4))) for i in range(8000 * seconds))
        )


def test_real_render_has_the_right_length_and_passes_qa(project, ffmpeg, capsys):
    tone(project / "tone.wav")
    (project / "shot%03d 'x'.png").write_bytes((project / "a.png").read_bytes())
    shots = [
        {"title": "50%: it's %{pts}\\n", "subtitle": '[a]; "b", c=d', "seconds": 1.2},
        *(
            {"image": "b.png", "motion": m, "fit": f, "seconds": 1, "caption": f"{m}: 100%"}
            for m, f in [("zoom-in", "cover"), ("pan-left", "contain")]
        ),
        {"image": "shot%03d 'x'.png", "motion": "scroll-down", "seconds": 1, "transition": "cut"},
        {"image": "b.png", "motion": "scroll-down", "seconds": 1, "transition": "circleopen"},
    ]
    story = write(project, music="tone.wav", shots=shots)
    assert main(["render", story, "--threads", "2"]) == 0, capsys.readouterr().err
    video = project / "storyboard.mp4"
    assert (project / "storyboard.srt").read_text("utf-8").count("-->") == 2
    assert not list(project.glob(".*"))
    capsys.readouterr()
    assert main(["qa", story, str(video), "--json", "--sheet", str(project / "sheet.png")]) == 0, (
        capsys.readouterr().out
    )
    assert json.loads(capsys.readouterr().out) == {"ok": True, "findings": []}
    assert (project / "sheet.png").read_bytes()[:4] == b"\x89PNG"


def test_qa_finds_a_black_shot_and_a_wrong_length(project, ffmpeg, capsys):
    story = write(
        project,
        shots=[
            {"image": "a.png", "seconds": 1},
            {"title": "x", "background": "#000000", "color": "#000000", "seconds": 1, "transition": "cut"},
        ],
    )
    assert main(["render", story]) == 0
    write(project, shots=[{"image": "a.png", "seconds": 3}])
    capsys.readouterr()
    assert main(["qa", story, str(project / "storyboard.mp4"), "--json"]) == 1
    assert [item["check"] for item in json.loads(capsys.readouterr().out)["findings"]] == ["length", "black"]


@pytest.mark.parametrize("damage", ["music", "image"])
def test_a_failed_render_leaves_nothing_behind(project, ffmpeg, capsys, damage):
    (project / "bad.mp3").write_bytes(b"not music")
    (project / "bad.png").write_bytes(b"\x89PNG\r\n\x1a\nbroken")
    data = (
        {"music": "bad.mp3", "shots": [{"image": "a.png"}]}
        if damage == "music"
        else {"shots": [{"image": "bad.png"}]}
    )
    assert main(["render", write(project, **data)]) == 2
    assert "FFmpeg failed" in capsys.readouterr().err
    assert not list(project.glob("*.mp4")) and not list(project.glob(".*"))
