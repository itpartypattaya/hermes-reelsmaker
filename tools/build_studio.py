"""Build what browsers load: desktop/plugin.js, the Studio for Hermes, from studio/, and
reelsmaker/stage/stage.js, the page of the renderer, from stage/.

    python tools/build_studio.py            write it
    python tools/build_studio.py --check    fail when it is not what the sources give

The result is not minified: people read it before they install it. It needs bun of the version
below, another one may write the same program in other words.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUDIO = ("--target", "browser", "--format", "esm", "--jsx-runtime", "automatic")
STUDIO += ("--define", 'process.env.NODE_ENV="production"')
MADE = {  # what comes out: where it begins and how it is built
    ROOT / "desktop" / "plugin.js": ("studio/plugin.jsx", STUDIO),
    ROOT / "reelsmaker" / "stage" / "stage.js": (
        "stage/stage.ts",
        ("--format", "iife", "--target", "browser"),
    ),
}
BUN = "1.5.0"
GIVEN = ("@hermes/plugin-sdk", "react", "react/jsx-runtime")  # Hermes has them for every plugin


def built(begin: str, how: tuple) -> bytes:
    bun = shutil.which("bun")
    if bun is None:
        raise SystemExit(f"bun {BUN} is needed: https://bun.sh")
    have = subprocess.run([bun, "--version"], capture_output=True, text=True).stdout.strip()
    if have != BUN:
        raise SystemExit(f"bun {BUN} is needed, here is {have}")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "out.js"
        command = [bun, "build", begin, "--outfile", str(out), *how]
        for name in GIVEN:
            command += ["--external", name]
        done = subprocess.run(
            command, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True
        )
        if done.returncode:
            raise SystemExit(done.stderr or done.stdout)
        return out.read_bytes().replace(b"\r\n", b"\n")


def main() -> None:
    for out, (begin, how) in MADE.items():
        new, name = built(begin, how), out.relative_to(ROOT).as_posix()
        if "--check" not in sys.argv[1:]:
            out.parent.mkdir(exist_ok=True)
            out.write_bytes(new)
            print(f"{name}: {len(new) >> 10} KB")
        elif not out.exists() or out.read_bytes().replace(b"\r\n", b"\n") != new:
            raise SystemExit(f"{name} is not built from {begin}: run tools/build_studio.py")


if __name__ == "__main__":
    main()
