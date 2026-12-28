"""Build desktop/plugin.js, the one file of the Studio that Hermes loads, from studio/.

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
OUT = ROOT / "desktop" / "plugin.js"
BUN = "1.5.0"
GIVEN = ("@hermes/plugin-sdk", "react", "react/jsx-runtime")  # Hermes has them for every plugin


def built() -> bytes:
    bun = shutil.which("bun")
    if bun is None:
        raise SystemExit(f"bun {BUN} is needed: https://bun.sh")
    have = subprocess.run([bun, "--version"], capture_output=True, text=True).stdout.strip()
    if have != BUN:
        raise SystemExit(f"bun {BUN} is needed, here is {have}")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "plugin.js"
        command = [bun, "build", "studio/plugin.jsx", "--outfile", str(out)]
        command += ["--target", "browser", "--format", "esm"]
        command += ["--define", 'process.env.NODE_ENV="production"', "--jsx-runtime", "automatic"]
        for name in GIVEN:
            command += ["--external", name]
        done = subprocess.run(
            command, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True
        )
        if done.returncode:
            raise SystemExit(done.stderr or done.stdout)
        return out.read_bytes().replace(b"\r\n", b"\n")


def main() -> None:
    new = built()
    if "--check" not in sys.argv[1:]:
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_bytes(new)
        print(f"{OUT.relative_to(ROOT)}: {len(new) >> 10} KB")
    elif not OUT.exists() or OUT.read_bytes().replace(b"\r\n", b"\n") != new:
        raise SystemExit("desktop/plugin.js is not built from studio/: run tools/build_studio.py")


if __name__ == "__main__":
    main()
