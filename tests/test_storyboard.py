import pytest

from ai_video_skill.storyboard import Problems, parse, srt


def places(data, folder):
    with pytest.raises(Problems) as error:
        parse(data, folder)
    return [at for at, _ in error.value.items]


def test_cross_fades_shorten_the_film_and_cuts_do_not(project):
    shots = [
        {"image": "a.png", "seconds": 3},
        {"image": "b.png", "seconds": 2},
        {"image": "a.png", "seconds": 2, "transition": "cut"},
        {"title": "End", "seconds": 2, "transition": "dissolve", "transition_seconds": 1},
    ]
    film = parse({"fps": 30, "shots": shots}, project)
    assert [shot.start for shot in film.shots] == [0, 75, 135, 165]
    assert film.seconds == 3 + 2 + 2 + 2 - 0.5 - 1


def test_beats_become_frames(project):
    film = parse({"bpm": 120, "fps": 30, "shots": [{"title": "x", "beats": 8}]}, project)
    assert film.shots[0].frames == 120


def test_every_mistake_is_reported_with_its_place(project):
    data = {
        "size": [1921, 1080],
        "fps": True,
        "musik": "x",
        "shots": [
            {"image": "a.png", "transition": "fade"},
            {"image": "missing.png"},
            {"image": "a.png", "motion": "spin", "second": 2},
            {"image": "a.png", "title": "both"},
            {"title": "x", "beats": 2},
            {"title": "x", "seconds": float("nan")},
            {"title": "x", "color": "red"},
        ],
    }
    assert places(data, project) == [
        "musik",
        "size",
        "fps",
        "shots[0].transition",
        "shots[1].image",
        "shots[2].second",
        "shots[2].motion",
        "shots[3]",
        "shots[4].beats",
        "shots[5].seconds",
        "shots[6].color",
    ]


def test_transitions_must_fit_into_their_shots(project):
    short = {"title": "x", "seconds": 1, "transition_seconds": 0.6}
    assert places({"shots": [{"title": "x"}, short, short]}, project) == ["shots[2].transition_seconds"]
    assert places(
        {"shots": [{"title": "x"}, {"title": "y", "seconds": 1, "transition_seconds": 1}]}, project
    ) == ["shots[1].transition_seconds"]


def test_files_stay_inside_the_project_folder(project):
    (project.parent / "secret.png").write_bytes((project / "a.png").read_bytes())
    (project / "link.png").symlink_to(project.parent / "secret.png")
    (project / "fake.png").write_text("#EXTM3U")
    for name in (
        "../secret.png",
        str(project.parent / "secret.png"),
        "link.png",
        "fake.png",
        "https://example.com/a.png",
    ):
        assert places({"shots": [{"image": name}]}, project) == ["shots[0].image"], name


def test_captions_change_in_the_middle_of_a_cross_fade(project):
    shots = [
        {"image": "a.png", "seconds": 2, "caption": "One"},
        {"image": "b.png", "seconds": 2, "caption": "Two\n\nlines"},
    ]
    text = srt(parse({"fps": 20, "shots": shots}, project))
    assert text == "1\n00:00:00,000 --> 00:00:01,750\nOne\n\n2\n00:00:01,750 --> 00:00:03,500\nTwo\nlines\n"
