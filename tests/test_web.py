import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_browser_studio_is_built_from_the_template():
    spec = importlib.util.spec_from_file_location("build_web", ROOT / "scripts" / "build_web.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    built = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert built == mod.build(), "run: python scripts/build_web.py"
    assert "/*SAMPLES*/" not in built and "Compound interest in 30 seconds" in built
