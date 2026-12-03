"""Command line: python -m shorts_studio --help"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .render import Renderer, to_srt
from .schema import Storyboard, total_duration
from .styles import THEMES
from .writer import ClaudeWriter, offline_storyboard, samples


def _bar(done: int, total: int) -> None:
    if done == total or done % 15 == 0:
        sys.stderr.write(f"\r  rendering {done}/{total} frames ({done * 100 // total}%)")
        if done == total:
            sys.stderr.write("\n")


def _write(source: str, style: str, handle: str, offline: bool) -> Storyboard:
    if not offline and ClaudeWriter.available():
        print("Writing the storyboard with Claude…", file=sys.stderr)
        return ClaudeWriter().write(source, style, handle)
    print("Writing the storyboard offline (set ANTHROPIC_API_KEY to let Claude write it)…", file=sys.stderr)
    return offline_storyboard(source, style, handle)


def _render(board: Storyboard, out: Path, hd: bool, music: bool, voice: str | None) -> None:
    w, h = (1080, 1920) if hd else (720, 1280)
    r = Renderer(board, w, h)
    print(f"{board.title}: {len(board.scenes)} scenes, {total_duration(board):.1f} s, {w}x{h}", file=sys.stderr)
    r.render(out, music=music, voice_wav=voice, progress=_bar)
    out.with_suffix(".srt").write_text(to_srt(board, r.tl), encoding="utf-8")
    r.frame(min(1.2, r.tl.total / 2)).save(out.with_suffix(".jpg"), quality=90)
    print(f"Saved {out} (+ .srt captions, .jpg thumbnail)", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="shorts_studio", description="Turn ideas, articles and transcripts into shorts.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, render: bool = True):
        sp.add_argument("--style", choices=sorted(THEMES), default="aurora")
        sp.add_argument("--handle", default="@yourbrand")
        sp.add_argument("--offline", action="store_true", help="never call the API")
        if render:
            sp.add_argument("-o", "--out", default="out/short.mp4")
            sp.add_argument("--hd", action="store_true", help="1080x1920 instead of 720x1280")
            sp.add_argument("--no-music", action="store_true")
            sp.add_argument("--voice", help="a voiceover WAV to mix in (music ducks under it)")

    sp = sub.add_parser("make", help="topic or text file -> storyboard -> MP4")
    sp.add_argument("source", help="a topic, or a path to a .txt/.md article or transcript")
    common(sp)

    sp = sub.add_parser("write", help="topic or text file -> storyboard JSON")
    sp.add_argument("source")
    sp.add_argument("-o", "--out", default="out/storyboard.json")
    common(sp, render=False)

    sp = sub.add_parser("render", help="storyboard JSON (from here or the browser studio) -> MP4")
    sp.add_argument("storyboard")
    sp.add_argument("-o", "--out", default="out/short.mp4")
    sp.add_argument("--hd", action="store_true")
    sp.add_argument("--no-music", action="store_true")
    sp.add_argument("--voice")

    sp = sub.add_parser("sample", help="render one of the built-in sample storyboards")
    sp.add_argument("n", type=int, nargs="?", default=1, help="1-5")
    sp.add_argument("-o", "--out", default="out/sample.mp4")
    sp.add_argument("--hd", action="store_true")
    sp.add_argument("--no-music", action="store_true")
    sp.add_argument("--voice")

    sp = sub.add_parser("clips", help="long video transcript (.srt) -> best short clips")
    sp.add_argument("--srt", required=True)
    sp.add_argument("--video", help="the source video; without it, only the clip plan is printed")
    sp.add_argument("-k", type=int, default=3)
    sp.add_argument("--style", choices=sorted(THEMES), default="aurora")
    sp.add_argument("--offline", action="store_true")
    sp.add_argument("-o", "--out", default="out/clips")

    a = p.parse_args(argv)
    if a.cmd in ("make", "write"):
        src = Path(a.source)
        text = src.read_text(encoding="utf-8") if src.suffix in (".txt", ".md", ".srt") and src.exists() else a.source
        board = _write(text, a.style, a.handle, a.offline)
        if a.cmd == "write":
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(board.model_dump_json(indent=1), encoding="utf-8")
            print(f"Saved {a.out}", file=sys.stderr)
            return
        _render(board, Path(a.out), a.hd, not a.no_music, a.voice)
    elif a.cmd == "render":
        board = Storyboard.model_validate(json.loads(Path(a.storyboard).read_text(encoding="utf-8")))
        _render(board, Path(a.out), a.hd, not a.no_music, a.voice)
    elif a.cmd == "sample":
        boards = samples()
        _render(boards[max(1, min(a.n, len(boards))) - 1], Path(a.out), a.hd, not a.no_music, a.voice)
    elif a.cmd == "clips":
        from .clips import ClaudeClipPicker, find_clips_offline, parse_srt, render_clip

        cues = parse_srt(Path(a.srt).read_text(encoding="utf-8"))
        use_claude = not a.offline and ClaudeClipPicker.available()
        clips = ClaudeClipPicker().pick(cues, a.k) if use_claude else find_clips_offline(cues, a.k)
        for n, c in enumerate(clips, 1):
            print(f"{n}. [{c.start:6.1f}s - {c.end:6.1f}s] {c.duration:4.1f}s  score {c.score:3d}  {c.title}")
            print(f"   {c.why}")
            if a.video:
                out = Path(a.out) / f"clip-{n}.mp4"
                render_clip(a.video, c, out, style=a.style)
                print(f"   saved {out}")


if __name__ == "__main__":
    main()
