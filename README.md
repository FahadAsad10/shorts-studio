# Shorts Studio

**Turn any idea, blog post or podcast transcript into a vertical short video: a scroll-stopping hook, animated word-by-word captions, motion graphics and an original music bed, ready for TikTok, Instagram Reels and YouTube Shorts.** Claude writes the script; Python renders the MP4; a free browser version needs no install and no account.

**[▶ Open the free studio](https://fahadasad10.github.io/shorts-studio/)** (runs in your browser, nothing is uploaded)

<p align="center"><img src="docs/preview.gif" width="270" alt="A rendered short: hook, count-up stat and karaoke captions"></p>

![Frames from five rendered sample shorts](docs/frames.png)

## Who it's for

Short vertical video is where attention is, and most people and small businesses can't keep up with it. Shorts Studio covers the two jobs that eat the most time:

1. **Write and design a short from scratch.** Give it a topic ("how compound interest works") or paste an article. You get a storyboard (hook, 4-7 scenes, on-screen headlines, narration, numbers to animate, words to highlight, post caption and hashtags) and a finished video in one of five looks.
2. **Repurpose long videos.** Give it the transcript of a podcast, webinar or YouTube video. It finds the 20-60 second moments that work on their own, cuts them, reframes 16:9 to 9:16 over a blurred fill, and burns in captions with a title card.

Captions-first by design: most shorts are watched with the sound off.

## The free browser studio

![The browser studio](docs/studio.png)

- Start from one of 5 sample storyboards, or paste your own idea or text
- Live 9:16 preview with the same layout as the Python renderer; edit any headline, number or line and see it instantly
- 5 styles (aurora, sunset, ocean, forest, mono) and your own handle
- **Podcast to clips**: paste an `.srt`, get the best 3 clips scored and explained, click one to turn it into a short
- **Download the video** (MP4 or WebM, depending on the browser) with music, plus the storyboard JSON and an `.srt` caption file
- Voice preview with your browser's built-in voice

The browser version uses a simple rule-based writer and clip scorer, so it is free for anyone. The Python app below uses Claude for the writing and the clip choice.

## The Python app (Claude + MP4 renderer)

```bash
pip install -r requirements.txt          # ffmpeg is bundled via imageio-ffmpeg
export ANTHROPIC_API_KEY=...             # or: ant auth login

# idea or article -> storyboard (Claude) -> MP4 + .srt + thumbnail
python -m shorts_studio make "Why your coffee tastes bitter" --style sunset --handle @mycafe -o out/coffee.mp4
python -m shorts_studio make article.md --hd -o out/article.mp4

# two steps: write, tweak the JSON (or tweak it in the browser studio), render
python -m shorts_studio write "The 2-minute rule" -o out/board.json
python -m shorts_studio render out/board.json --hd --voice my-voiceover.wav -o out/short.mp4

# long video -> best clips, reframed to 9:16 with captions
python -m shorts_studio clips --srt examples/small-shop-podcast.srt --video talk.mp4 -k 3 -o out/clips

# no key? everything works offline with the rule-based writer
python -m shorts_studio make "your topic" --offline
python -m shorts_studio sample 1 -o out/sample.mp4
```

Docker: `docker build -t shorts-studio . && docker run --rm -v "$PWD:/work" -e ANTHROPIC_API_KEY shorts-studio make "your topic" -o short.mp4`

A 38-second short renders in about 30 seconds at 720×1280 on a laptop CPU (`--hd` for 1080×1920).

## How it works

```
topic / article / transcript
        │  Claude (claude-opus-5-5, structured outputs) or the offline writer
        ▼
   Storyboard JSON  ──────────────►  browser studio (Canvas + Web Audio + MediaRecorder)
        │
        ▼
   Renderer (Pillow, numpy)  ─ frames ─►  ffmpeg (H.264 + AAC)  ─►  .mp4  .srt  .jpg
        ▲
   music bed synthesised in numpy (pads, arpeggio, kick, scene whooshes), ducked under an optional voiceover
```

- `shorts_studio/schema.py`: the storyboard (Pydantic). One format shared by Claude, the renderer and the browser.
- `shorts_studio/writer.py`: `ClaudeWriter` asks Claude for a validated `Storyboard` with a prompt tuned for short-form (hook in 2 seconds, one idea per scene, no invented statistics, a caution line on health and money topics). `offline_storyboard()` is the free fallback.
- `shorts_studio/render.py`: every frame is a pure function of time: drifting colour orbs, story-style progress bars, headline animations, count-up numbers and karaoke captions timed to a natural speaking pace. Also exports `.srt` captions.
- `shorts_studio/audio.py`: an original music bed per style, so there is nothing to license. Mixes in your voiceover WAV and ducks the music under it.
- `shorts_studio/clips.py`: SRT parsing, clip scoring (hook in the first line, numbers, emotional language, a complete ending, 30-45 s sweet spot), Claude clip picking, and the 9:16 reframe with burned-in captions.
- `web/template.html`: the browser studio, a single file with the same timing, layout, writer and clip rules ported to JavaScript. `scripts/build_web.py` inlines the samples into `web/index.html`.

Tests: `pip install -r requirements-dev.txt && pytest -q` (20 tests: storyboard rules, Claude calls against a fake client, deterministic frames, an end-to-end MP4 render, music levels, voice ducking, clip finding and a real 9:16 reframe).

## Honest notes

- The five sample storyboards were written by hand, not by a recorded Claude run. The podcast transcript is fictional.
- The rule-based writer is a preview tool; it reuses your sentences rather than rewriting them. Claude does the actual scriptwriting.
- No AI-generated footage: visuals are motion graphics, which keeps renders fast, free and brand-safe. Stock or generated b-roll could be added as a background layer.
- Voice: bring any voiceover WAV (your own recording or any TTS service). The browser's voice preview is not included in downloads.

## Stack

Python 3.13 · Anthropic Python SDK (structured outputs) · Pydantic · Pillow · NumPy · ffmpeg · HTML Canvas, Web Audio and MediaRecorder · pytest · ruff · Docker · GitHub Actions

Fonts: Inter (SIL Open Font License, see `shorts_studio/fonts/OFL.txt`). Code: MIT. Built by [Fahad Asad](https://fahadasad10.github.io).
