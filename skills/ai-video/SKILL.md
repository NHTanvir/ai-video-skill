---
name: ai-video
description: Turns screenshots and a JSON storyboard into an MP4 promo, demo or changelog video with FFmpeg, with captions, transitions and music. Use when the user has screenshots or pictures and wants a short product video without a video editor or Remotion.
---

# AI video

You write `storyboard.json`. The tool builds the FFmpeg command, so never write filter graphs yourself.

1. Check the tools: `ffmpeg -version` and `ai-video-skill --version`. If the second is missing, install it with `pip install git+https://github.com/NHTanvir/ai-video-skill`. If FFmpeg is missing, ask the user to install it.
2. Put the screenshots in one project folder and look at each of them. Then run `ai-video-skill init FOLDER`. It writes `storyboard.json` with one shot per picture in that folder.
3. Edit the storyboard:
   - Start with a title card that says what the viewer gets. End with one that says what to do next.
   - One idea per shot, 2 to 4 seconds each. A whole film of 10 to 30 seconds is enough.
   - Captions: up to about 8 words, in the user's own terms. Don't invent features or numbers.
   - Tall page screenshots: `"motion": "scroll-down"`. Others: `zoom-in`, `pan-left`, `pan-right` or `hold`. Photos: add `"fit": "cover"`.
   - Use `fade` for most transitions and one other kind at most.
   - `"size"`: `landscape`, `square` or `vertical`.

   ```json
   {
     "size": "landscape",
     "shots": [
       { "title": "Headline", "subtitle": "One sentence", "seconds": 2.5 },
       { "image": "shots/home.png", "motion": "scroll-down", "seconds": 4, "caption": "What this shows" },
       { "title": "Try it today", "subtitle": "example.com", "seconds": 2 }
     ]
   }
   ```

4. Run `ai-video-skill validate storyboard.json`. Fix every line that starts with `error:`. It names the place, such as `shots[2].image`.
5. Run `ai-video-skill render storyboard.json`. To render again, add `--force`.
6. Run `ai-video-skill qa storyboard.json storyboard.mp4 --json --sheet sheet.png --force`. Fix each finding, then open `sheet.png` and look: is every text readable, and does a caption cover something important?
7. Give the user the MP4 and the SRT file, and say how long the film is.

Music is a file from the user (`"music": "track.mp3"`). Don't download any. With `"bpm"` at the top, give lengths in `"beats"` instead of `"seconds"`, so that shots last a whole number of beats.

`ai-video-skill presets` lists all sizes, motions and transitions. Exit codes: 0 fine, 1 problems in the storyboard or video, 2 wrong use, missing file or FFmpeg error.
