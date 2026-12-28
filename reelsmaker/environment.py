"""An environment of our own for the media libraries.

They are large (about 450 MB) and native. In the shared environment of Hermes they would have to
agree with everything else that lives there, and a running Hermes would see them only after a
restart. So the plugin keeps them apart, in its data folder, and makes that environment once,
after the person has said yes.

Only the standard library here: this runs before anything is installed.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path

from .project import ProjectError

REQUIREMENTS = Path(__file__).with_name("requirements.txt")
MEGABYTES = 450
READY = "ready"  # written last: without it the environment is a half-made one
NEEDED = ("av", "faster_whisper", "PIL", "psutil", "numpy")


class NoLibraries(ProjectError):
    """The media libraries are not here yet; installing them needs the person's yes."""

    code = "no_libraries"


def _place(home: Path) -> Path:
    """The name follows the list of requirements: an update with other pins makes a new one."""
    mark = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()[:8]
    return home / f"env-{sys.version_info.major}.{sys.version_info.minor}-{mark}"


def _python_in(place: Path) -> Path:
    return place / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def python_for_media(home: Path, named: str = "") -> str:
    """The interpreter that has the libraries: the one named in the settings, ours, or that of
    Hermes when they happen to be there. `home` is the data folder of the plugin."""
    if named:
        return named
    place = _place(home)
    if (place / READY).exists() and _python_in(place).exists():
        return str(_python_in(place))
    if all(find_spec(name) for name in NEEDED):
        return sys.executable
    raise NoLibraries(
        f"The media libraries are not installed yet: about {MEGABYTES} MB from pypi.org, and the "
        "speech model, 1.6 GB from huggingface.co. Both once, into a folder of their own. Ask "
        "the person; after a yes call reelsmaker_make with what=setup."
    )


def install(home: Path, say: Callable[..., None]) -> str:
    """Make the environment, or finish one that was cut off, and return its interpreter."""
    place = _place(home)
    python = _python_in(place)
    if (place / READY).exists() and python.exists():
        return str(python)
    shutil.rmtree(place, ignore_errors=True)  # half-made
    uv = shutil.which("uv")
    say(step="installing the media libraries", percent=5)
    if uv:
        _run([uv, "venv", "--quiet", "--python", sys.executable, str(place)])
        _run([uv, "pip", "install", "--quiet", "--python", str(python), "-r", str(REQUIREMENTS)])
    else:
        _run([sys.executable, "-m", "venv", str(place)])
        quiet = ["--quiet", "--disable-pip-version-check"]
        _run([str(python), "-m", "pip", "install", *quiet, "-r", str(REQUIREMENTS)])
    _run([str(python), "-c", f"import {', '.join(NEEDED)}"])
    (place / READY).touch()
    for old in home.glob("env-*"):  # of an earlier version of the plugin
        if old != place:
            shutil.rmtree(old, ignore_errors=True)
    return str(python)


def _run(command: list[str]) -> None:
    kept = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    try:
        done = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, timeout=1800, env=kept
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ProjectError(f"The media libraries were not installed: {error}") from error
    if done.returncode:
        reason = done.stderr.decode("utf-8", "replace").strip()[-600:]
        raise ProjectError(f"The media libraries were not installed: {reason}")
