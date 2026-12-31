"""What this machine has for making reels, and what is missing. Changes and downloads nothing."""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path

from . import chrome, faces, noto, tinyasr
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
        from .speech import WHISPER, installed

        have = installed(folder)
        if tinyasr.NAME in have:
            out.append((True, "Speech model for Russian and English: TinyASR"))
        else:
            size = tinyasr.MEGABYTES
            out.append((False, f"No TinyASR yet, {size} MB, for Russian and English: see the chat"))
        whisper = [name for name in have if name in WHISPER]
        other = f"Whisper {whisper[0]}" if whisper else "Whisper is offered when one is met"
        out.append((True, f"Speech in other languages: {other}"))
    except ImportError as error:
        out.append((False, f"The speech library is not installed: {error.name}"))

    if faces.model_in(folder).exists():
        out.append((True, "Face model"))
    else:
        lacks = "No face model yet, 0.2 MB: the camera does not follow the face"
        out.append((False, f"{lacks}. The setup in the chat brings it"))

    fonts = ", ".join(noto.FONTS[name].title for name in noto.installed(folder))
    other = fonts or "Noto Sans is offered when it is met"
    out.append((True, f"Writing that Inter does not have: {other}"))

    while not folder.exists():
        folder = folder.parent
    free = shutil.disk_usage(folder).free
    out.append((free > 3 * SPARE, f"Free disk: {free / (1 << 30):.0f} GB"))
    return out
