"""The folder of a project where the person puts files by any way they like: SFTP, scp, a panel.

Nobody watches it. The files are looked at when the person has said that they are there, and they
are copied, not moved: they stay the person's own. Uploads of the Studio lie in the same folder
under names like u-0123456789abcdef; those are its business.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

from .jobs import _read, hold
from .project import Project, _write

OF_THE_STUDIO = re.compile(r"u-[0-9a-f]{16}(\..*)?")


def folder(project: Project) -> Path:
    place = project.folder / "inbox"
    place.mkdir(exist_ok=True)
    return place


def files(place: Path) -> list[Path]:
    """What the person has put there, folders included, in the order of names: 2 before 10."""
    found = []
    for path in place.rglob("*"):
        parts = path.relative_to(place).parts
        if any(part.startswith(".") for part in parts) or OF_THE_STUDIO.fullmatch(parts[0]):
            continue
        if path.is_file() and not path.is_symlink():
            found.append(path)
    return sorted(found, key=lambda path: _by_numbers(path.relative_to(place).as_posix()))


def links(place: Path) -> list[str]:
    """Links that lie there instead of files. They are not followed: one may lead anywhere, and
    what the agent reads for the person is asked about by its path."""
    return sorted(path.name for path in place.rglob("*") if path.is_symlink())


def _by_numbers(name: str) -> list:
    pieces = re.split(r"(\d+)", name.lower())
    return [int(piece) if i % 2 else piece for i, piece in enumerate(pieces)]


def look(project: Project, wait: float = 1.0) -> tuple[list[Path], list[Path]]:
    """(files nobody has taken yet, files that are still growing)."""
    taken = _taken(project)
    place = folder(project)
    new = {path: _state(path) for path in files(place)}
    new = {path: state for path, state in new.items() if taken.get(_name(place, path)) != state}
    if new:
        time.sleep(wait)
    ready = [path for path, state in new.items() if path.exists() and _state(path) == state]
    return ready, [path for path in new if path not in ready]


def remember(project: Project, path: Path) -> None:
    """This file has been taken: it is not offered again unless it is replaced."""
    place = folder(project)
    if place not in path.parents or not path.exists():
        return
    with hold(project.folder / "jobs" / "inbox.lock", wait=10):
        now = {**_taken(project), _name(place, path): _state(path)}
        _write(project.folder / "jobs" / "inbox.json", now)


def name_of(project: Project, path: Path) -> str:
    """A file as the person calls it: in the folder together with its folders."""
    place = folder(project)
    return _name(place, path) if place in path.parents else path.name


def give_back(removed: Path, place: Path) -> int:
    """The reel is being removed, and the folder may hold the only copies: everything stays at
    `place`, also what is never offered for a reel, but not the uploads of the Studio."""
    mine = list(removed.iterdir()) if removed.exists() else []
    mine = [path for path in mine if not OF_THE_STUDIO.fullmatch(path.name)]
    for path in mine:
        place.mkdir(parents=True, exist_ok=True)
        os.replace(path, place / path.name)
    return len(mine)


def _taken(project: Project) -> dict:
    return _read(project.folder / "jobs" / "inbox.json") or {}


def _name(place: Path, path: Path) -> str:
    return path.relative_to(place).as_posix()


def _state(path: Path) -> list[int]:
    facts = path.stat()
    return [facts.st_size, facts.st_mtime_ns]
