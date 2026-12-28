"""The screen of the Studio, as far as it can be checked without a browser."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_studio  # noqa: E402

PLUGIN = ROOT / "desktop" / "plugin.js"


def test_the_arithmetic_and_the_words_of_the_screen():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node runs these tests, it is not here")
    files = [str(path) for path in sorted((ROOT / "studio" / "tests").glob("*.test.js"))]
    done = subprocess.run([node, "--test", *files], capture_output=True, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stdout.decode("utf-8", "replace")[-4000:]


def test_what_hermes_loads_is_built_from_the_sources():
    if shutil.which("bun") is None:
        pytest.skip("bun builds the screen, it is not here")
    assert PLUGIN.read_bytes().replace(b"\r\n", b"\n") == build_studio.built(), (
        "run python tools/build_studio.py"
    )


def test_hermes_can_load_the_file():
    """Hermes gives a plugin three modules and refuses it when it asks for a fourth."""
    code = PLUGIN.read_text(encoding="utf-8")
    asked = set(re.findall(r"^(?:import|export)\b[^;]*?\"([^\"\n]+)\";$", code, re.M))
    assert asked == set(build_studio.GIVEN)
    assert not re.search(r"\bimport\(|\beval\(|new Function\(", code)
    # The words of people go in as text; the graphics only read the markup, to compare pictures.
    assert not re.search(r"(?:inner|outer)HTML\s*=(?!=)|insertAdjacentHTML|InnerHTML", code)


def test_every_half_of_the_plugin_has_one_name():
    manifest = json.loads((ROOT / "dashboard" / "manifest.json").read_text(encoding="utf-8"))
    named = re.search(r"^var ID = \"([^\"]+)\"", PLUGIN.read_text(encoding="utf-8"), re.M)
    assert manifest["name"] == named[1] == "hermes-reelsmaker"
