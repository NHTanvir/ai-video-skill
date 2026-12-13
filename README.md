# ai-video-skill — AI video skill that renders product promo videos with FFmpeg, no Remotion

[![CI](https://github.com/NHTanvir/ai-video-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/NHTanvir/ai-video-skill/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

An agent skill and a command line tool that turn screenshots and a JSON storyboard into an MP4. It is for developers who want a short promo, demo or changelog video from an agent, without a video editor, a browser or a React project.

![Four frames of the example film: a title card, two screenshots with captions and a closing card](examples/output/sheet.png)

One frame per shot of [examples/storyboard.json](examples/storyboard.json), made by `qa --sheet`.

## Install

You need Python 3.11 or newer and [FFmpeg](https://ffmpeg.org/download.html) with drawtext and libx264.

```
pip install git+https://github.com/NHTanvir/ai-video-skill
npx skills add NHTanvir/ai-video-skill
```

The first line installs the tool, the second the skill for your agent. You can also copy `skills/ai-video/` into `.claude/skills/`.

## Use

Ask your agent for "a 15 second video from the screenshots in `shots/`". Or do it yourself, here with the example in this repository:

```
$ cd examples
$ ai-video-skill validate storyboard.json
 0    0.00 -   2.50 s  cut         "See every slow build"
 1    2.00 -   6.00 s  fade        app.png
 2    5.50 -   8.50 s  slideleft   app.png
 3    8.00 -  10.00 s  circleopen  "Try it today"
ok: 4 shots, 10.00 s, 1920x1080, 30 fps
$ ai-video-skill render storyboard.json
storyboard.mp4: 10.00 s, 1920x1080, 0.5 MB
storyboard.srt: 2 captions
$ ai-video-skill qa storyboard.json storyboard.mp4 --sheet sheet.png
0 finding(s)
```

`render` prints full paths, they are shortened here. `ai-video-skill init FOLDER` writes a first storyboard for the pictures in a folder.

Mistakes are reported together, each with its place:

```
error: shots[1].image: file 'missing.png' does not exist in the project folder
error: shots[2].motion: must be one of hold, zoom-in, zoom-out, pan-left, pan-right, scroll-down
```

## Reference

| Command | What it does |
| --- | --- |
| `init [FOLDER]` | Writes `storyboard.json` for the pictures in a folder |
| `validate STORYBOARD` | Checks the storyboard and shows the timeline |
| `render STORYBOARD` | Writes the MP4, and an SRT file when there are captions. Options: `--out FILE`, `--force`, `--dry-run`, `--threads N`, `--ffmpeg PATH` |
| `qa STORYBOARD VIDEO` | Looks for a wrong length or size, black pictures, missing sound, silence and wrong loudness. Options: `--json`, `--sheet PNG`, `--force`, `--ffmpeg PATH` |
| `captions STORYBOARD` | Prints the captions as SRT |
| `presets` | Lists sizes, motions and transitions |

| Film field | Meaning | Default |
| --- | --- | --- |
| `size` | `landscape` 1920x1080, `square` 1080x1080, `vertical` 1080x1920, or `[width, height]` | `landscape` |
| `fps` | Frames per second, 10 to 60 | 30 |
| `music` | MP3, WAV, FLAC, OGG, Opus, M4A or AAC file. Repeated when it is short, faded out at the end | none |
| `bpm` | Beats per minute, for lengths in `beats` | none |
| `font` | TTF or OTF file | a bold system font |
| `background`, `color` | Colours of cards and empty areas, and of card text | `#101418`, `#FFFFFF` |
| `burn_captions` | `false` keeps captions out of the picture, the SRT file is still written | `true` |
| `shots` | 1 to 60 shots | |

| Shot field | Meaning | Default |
| --- | --- | --- |
| `image` or `title` | A PNG or JPEG picture, or a text card. `subtitle` goes with `title` | |
| `seconds` or `beats` | Length, including its transitions | 3 seconds |
| `motion` | `hold`, `zoom-in`, `zoom-out`, `pan-left`, `pan-right`, `scroll-down` | `zoom-in` |
| `fit` | `contain` shows the whole picture, `cover` fills the frame. Zooms and pans still cut a little off the edges | `contain` |
| `caption` | Text at the bottom of a picture | |
| `transition` | `cut`, `fade`, `dissolve`, `slideleft`, `slideright`, `wipeleft`, `wiperight`, `circleopen` | `fade` |
| `transition_seconds` | Length of the transition from the shot before | 0.5 |
| `background`, `color` | As above, for one shot. `color` is for cards | |

| Exit code | Meaning |
| --- | --- |
| 0 | Fine |
| 1 | The storyboard or the video has problems |
| 2 | Wrong use, missing file or FFmpeg error |

All files must be inside the folder of the storyboard, also the output. FFmpeg is started without a shell and may open local files only. Existing files are replaced only with `--force`.

## When to use something else

Use [video-shotcraft](https://github.com/Vincentwei1021/video-shotcraft) when you want animated scenes with camera moves, its large library of shots and an editor, and when [Remotion's licence](https://www.remotion.dev/docs/license) fits your team. This project only moves flat pictures, fades between them and adds text.

## Questions

### How do I turn screenshots into a video with FFmpeg?

Run `ai-video-skill init` in the folder with the screenshots, replace the placeholder texts and run `render`. If you want the plain FFmpeg command, `render --dry-run` prints it together with the text files that it needs.

### Why is my video shorter than the sum of its shots?

In a cross-fade both shots are visible at once, so each transition takes its length off the total. Four shots of 3 seconds with three fades of 0.5 seconds give 10.5 seconds. `validate` shows the exact times, and a `cut` takes nothing off.

### Why does FFmpeg's drawtext break on colons, quotes or percent signs?

They have a meaning in a filter graph, so they need several levels of escaping. This tool writes every line of text to a file and tells drawtext not to expand it. `Save 50%: it's live` comes out as you typed it.

## Limits

- Text is broken at spaces. Chinese and Japanese text without spaces, and scripts that join or reorder letters, such as Arabic and Hindi, are not laid out correctly.
- A character that the font lacks, such as an emoji, is an error.
- With `beats`, shots last a whole number of beats. There is no beat detection, and each transition moves later cuts by its length, so use `cut` to stay on the beat.
- No voice-over, video clips or animated text.
- Tested on Linux with FFmpeg 9.0. CI uses the FFmpeg of Ubuntu 24.04. macOS and Windows were not tested.

## Contributing

```
pip install -e ".[dev]"
ruff check .
pytest
```

Tests that render a film are skipped when FFmpeg is missing. Set `FFMPEG` to use a program that is not on the PATH.

## License

[MIT](LICENSE). FFmpeg is a separate program with its own licence. It is not included.
