#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy", "potracer", "resvg-py", "opencv-python-headless", "scipy"]
# ///
"""Regression check: convert every sample, compare with the committed SVGs.

usage: uv run tests/check_samples.py

Fails when a sample's mismatch reaches 0.5% or its size moves more than 10%
from the committed SVG.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills/rasterless/scripts"
SHADED = {"orbs.png": ["--levels", "24", "--spheres"]}


def run(script, src, out, flags=()):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), str(src), "-o", str(out), *flags],
                       capture_output=True, text=True)
    m = re.search(r"mismatch ([\d.]+)%", r.stdout)
    return float(m.group(1)) if m else None, r.stdout + r.stderr


def main():
    inputs = sorted(p for d in ("samples", "samples/basics") for p in (ROOT / d).iterdir()
                    if p.suffix in (".png", ".jpg", ".webp"))
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for src in inputs:
            out = Path(tmp) / (src.stem + ".svg")
            script = "rasterless_shaded.py" if src.name in SHADED else "rasterless.py"
            mismatch, log = run(script, src, out, SHADED.get(src.name, ()))
            want = src.with_suffix(".svg").stat().st_size
            got = out.stat().st_size if out.exists() else 0
            ok = mismatch is not None and mismatch < 0.5 and abs(got - want) <= 0.1 * want
            failed += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {src.relative_to(ROOT)}: mismatch {mismatch}%, "
                  f"{got / 1024:.1f} KB (committed {want / 1024:.1f} KB)" + ("" if ok else "\n" + log))
    print(f"{len(inputs) - failed}/{len(inputs)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
