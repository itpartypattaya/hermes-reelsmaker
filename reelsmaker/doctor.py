"""What this machine has for making reels, and what is missing. Changes and downloads nothing."""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path

from . import chrome, faces
from .media import SPARE

SYSTEMS = {("Windows", "AMD64"), ("Linux", "x86_64"), ("Darwin", "arm64")}


def check(folder: Path) -> list[tuple[bool, str]]:
    """(is it all right, what to tell the person) for every need. `folder`: the data of the
    plugin."""
    out = []
    machine = (platform.system(), platform.machine())
    known = machine in SYSTEMS
    out.append((known, f"System {' '.join(machine)}{'' if known else ' is not supported'}"))

    program = shutil.which("ffmpeg")
    filters = b""
    if program:
        ask = [program, "-hide_banner", "-filters"]
        filters = subprocess.run(
            ask, stdin=subprocess.DEVNULL, capture_output=True, timeout=30
        ).stdout
    lacks = [name for name in ("zscale", "perspective", "loudnorm") if name.encode() not in filters]
    if not program:
        out.append((False, "ffmpeg is not found: it comes with Hermes, run hermes doctor"))
    elif lacks:
        out.append((False, f"This ffmpeg has no {', '.join(lacks)}: use the one of Hermes"))
    else:
        out.append((True, "ffmpeg"))

    try:
        out.append((True, f"Chromium: {chrome.find_chromium().name}"))
    except (chrome.ChromeError, KeyError) as error:
        out.append((False, f"Chromium for captions is not found: {error}"))

    try:
        from .speech import MODELS, installed

        have = installed()
        best = next(iter(MODELS))
        if have:
            out.append((True, f"Speech model: {have[0]}"))
        else:
            size = MODELS[best] / 1000
            out.append((False, f"No speech model yet: {best}, {size:.1f} GB, is offered in chat"))
    except ImportError as error:
        out.append((False, f"The speech library is not installed: {error.name}"))

    if faces.model_in(folder).exists():
        out.append((True, "Face model"))
    else:
        lacks = "No face model yet, 0.2 MB: the camera does not follow the face"
        out.append((False, f"{lacks}. The setup in the chat brings it"))

    while not folder.exists():
        folder = folder.parent
    free = shutil.disk_usage(folder).free
    out.append((free > 3 * SPARE, f"Free disk: {free / (1 << 30):.0f} GB"))
    return out
