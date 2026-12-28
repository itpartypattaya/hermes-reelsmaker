"""The one place where the panel meets the long work: speech, rendering, files, graphics.

Everything the panel wants from `reelsmaker.jobs`, `render` and `media` is a method here, so a
change over there is followed in this file only. The page for development and the tests put
another engine in its place (`studio/mock/engine.py`).
"""

from __future__ import annotations

import contextlib
import importlib
import re
import sys
from pathlib import Path
from typing import Any

from ..reelsmaker.project import Project, ProjectError, Reel

BUSY = ("start", "wait", "run")
VIDEO = re.compile(r"(\d+)(?:-[0-9a-f]+)?\.mp4")
ROOT = __package__.rpartition(".")[0]


class NoEngine(ProjectError):
    """This installation can show and edit a reel, but not make one."""

    code = "no_engine"


def _part(name: str) -> Any:
    try:
        return importlib.import_module(f"{ROOT}.reelsmaker.{name}")
    except ImportError as error:
        raise NoEngine(f"A part of the plugin is missing: {error}") from error


class Engine:
    def python(self) -> str:
        """The interpreter that has the media libraries; the panel puts the setting in its place."""
        return sys.executable

    def status(self, project: Project) -> dict | None:
        """The last long work: kind, state, step, percent, ready, error, code. None: there was none.

        A project that nothing was started in needs no engine to say so."""
        if not (project.folder / "jobs" / "state.json").exists():
            return None
        return _part("jobs").status(project)

    def start(self, project: Project, kind: str) -> None:
        _part("jobs").start(project, kind, self.python(), wait=0)

    def stop(self, project: Project) -> None:
        _part("jobs").stop(project)

    def videos(self, project: Project, kind: str) -> dict[int, Path]:
        """Finished files of one kind by the revision whose edit they show.

        base: 540p without graphics, what the player shows. final: the file for the person."""
        found = {}
        for path in (project.folder / "out").glob(f"{project.id}-{kind}-*.mp4"):
            name = VIDEO.fullmatch(path.name.removeprefix(f"{project.id}-{kind}-"))
            if name is None:  # still being written
                continue
            rev = int(name[1])
            # The name carries the edit too: after a recovery a number may mean another one.
            with contextlib.suppress(ProjectError):  # there is no such revision any more
                if path == _part("jobs").result_path(project, kind, project.revision(rev)):
                    found[rev] = path
        return found

    def doubts(self, project: Project, source_id: str) -> set[str]:
        """Words that the recogniser was not sure of."""
        if not (project.folder / "analysis" / f"{source_id}.json").exists():
            return set()
        known = _part("jobs").analysis(project, source_id) or {}
        return {word for word, _ in known.get("unsure", [])}

    def stage(self, project: Project, reel: Reel) -> dict | None:
        """What to draw over the video, for `createStage`; None when there is nothing."""
        return _part("render").stage_of(project, reel)

    def font(self) -> bytes:
        _, file = _part("render").FONT
        return file.read_bytes()

    def suffixes(self) -> set[str]:
        media = _part("media")
        return media.VIDEOS | media.PHOTOS

    # The files of the person are opened by native decoders. A damaged one may bring such a decoder
    # down, so it happens in a process of its own and never in that of Hermes.

    def take(self, project: Project, path: Path) -> dict:
        for attempt in range(3):  # a file does not depend on what the agent changed meanwhile
            try:
                return _part("jobs").helper(self.python(), "take", project.folder, path, "person")
            except ProjectError as error:
                if error.code != "conflict" or attempt == 2:
                    raise
        raise AssertionError

    def stills(self, project: Project, wanted: list[tuple[Path, int, Path]]) -> None:
        """Write small pictures: (source, its frame, the JPEG to write) for each."""
        facts = [each for one in wanted for each in one]
        _part("jobs").helper(self.python(), "stills", project.folder, *facts, limit=120)
