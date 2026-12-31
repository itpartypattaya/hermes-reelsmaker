"""An environment of our own for the media libraries.

They are large (about 450 MB) and native. In the shared environment of Hermes they would have to
agree with everything else that lives there, and a running Hermes would see them only after a
restart. So the plugin keeps them apart, in its data folder, and makes that environment once,
after the person has said yes.

Only the standard library here: this runs before anything is installed.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path

from . import tinyasr
from .project import ProjectError

REQUIREMENTS = Path(__file__).with_name("requirements.txt")
MEGABYTES = 450
OURS = re.compile(r"env-\d+\.\d+-[0-9a-f]{8}")
READY = "ready"  # written last: without it the environment is a half-made one
NEEDED = ("av", "faster_whisper", "PIL", "psutil", "numpy", "wasmtime")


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
        f"The media libraries are not installed yet: about {MEGABYTES} MB from pypi.org, the "
        f"speech model for Russian and English, {tinyasr.MEGABYTES} MB from "
        "raw.githubusercontent.com, and a model that finds faces, 0.2 MB from "
        "media.githubusercontent.com. All once, into a folder of their own. Any "
        "other language will need a larger model, which is asked about when it is met. Ask the "
        "person; after a yes call reelsmaker_make with what=setup."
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
        quiet = ["--quiet", "--python"]
        _run([uv, "venv", *quiet, sys.executable, str(place)], say)
        _run([uv, "pip", "install", *quiet, str(python), "-r", str(REQUIREMENTS)], say)
    else:
        _run([sys.executable, "-m", "venv", str(place)], say)
        quiet = ["--quiet", "--disable-pip-version-check"]
        _run([str(python), "-m", "pip", "install", *quiet, "-r", str(REQUIREMENTS)], say)
    _run([str(python), "-P", "-c", f"import {', '.join(NEEDED)}"], say)
    (place / READY).touch()
    for old in home.iterdir():  # of an earlier version of the plugin, and nothing else
        if OURS.fullmatch(old.name) and old != place:
            shutil.rmtree(old, ignore_errors=True)
    return str(python)


def _run(command: list[str], say: Callable[..., None]) -> None:
    kept = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    try:
        done = watched(command, say, 1800, kept)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ProjectError(f"The media libraries were not installed: {error}") from error
    if done.returncode:
        reason = done.stderr.decode("utf-8", "replace").strip()[-600:]
        raise ProjectError(f"The media libraries were not installed: {reason}")


def watched(
    command: list[str], say: Callable[..., None], limit: float, env: dict | None = None
) -> subprocess.CompletedProcess:
    """`subprocess.run` for a long command that the person may stop: `say` is asked twice a
    second and raises when they have. The command ends with us, whatever the reason."""
    apart: dict = {"start_new_session": True}
    if os.name == "nt":
        apart = {"creationflags": subprocess.CREATE_NO_WINDOW}
    # Files and not pipes: nobody reads while we wait, and a full pipe would stop the command.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=env, **apart
        )
        end = time.monotonic() + limit
        try:
            while process.poll() is None:
                if time.monotonic() > end:
                    raise subprocess.TimeoutExpired(command, limit)
                say()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(0.5)  # not a sleep: a short command must not cost half a second
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    process.kill()
                else:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(command, process.returncode, out.read(), err.read())
