"""Build web/index.html (the browser studio) from web/template.html, inlining the samples."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build() -> str:
    template = (ROOT / "web" / "template.html").read_text(encoding="utf-8")
    samples = json.loads((ROOT / "shorts_studio" / "samples.json").read_text(encoding="utf-8"))
    srt = (ROOT / "examples" / "small-shop-podcast.srt").read_text(encoding="utf-8")

    def js(value) -> str:
        return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")

    return template.replace("/*SAMPLES*/", js(samples)).replace("/*SRT*/", js(srt))


if __name__ == "__main__":
    (ROOT / "web" / "index.html").write_text(build(), encoding="utf-8")
    print("wrote web/index.html")
