"""The one place where the panel meets the long work: speech, rendering, files, graphics.

Everything the panel wants from `reelsmaker.jobs`, `render` and `media` is a method here, so a
change over there is followed in this file only. The page for development and the tests put
another engine in its place (`studio/mock/engine.py`).
"""

from __future__ import annotations

import contextlib
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..reelsmaker import checks, color, environment, framing, jobs, media, noto, render
from ..reelsmaker.brand import Look, default, family, home_of, layout_of, stamp
from ..reelsmaker.fetch import is_link
from ..reelsmaker.ops import names_in
from ..reelsmaker.project import Project, ProjectError, Reel
from ..reelsmaker.texts import more_fonts

BUSY = jobs.BUSY
STILLS_LIMIT = 25  # s; eight pictures take two or three, and somebody is waiting
TAKE_LIMIT = 1800  # s; a large file on a slow disk, as behind a link; studio/net.js waits longer
VIDEO = re.compile(r"(\d+)-[0-9a-f]+\.mp4")
# Hermes puts a number of its own before the name of a file that came into a chat, or gives it
# nothing but the number. "file.mp4" is what `fetch` says of a file whose link names none.
IN_CHAT = re.compile(r"^doc_[0-9a-f]{12}_")
NO_NAME = re.compile(r"[a-z]+_(?!\d+\.)[0-9a-f]{12}\.\w+|file\.\w*")


class Late(ProjectError):
    """The machine was too busy, or the process did not start. The file itself is as good as before,
    and the same may be asked again."""

    code = "slow"


class Engine:
    def __init__(self, services: Any):
        self.services = services

    def python(self) -> str:
        """The interpreter that has the media libraries; `NoLibraries` while there is none."""
        named = str(self.services.settings.get("python") or "")
        return environment.python_for_media(Path(self.services.data_dir), named)

    def status(self, project: Project) -> dict | None:
        """The last long work: kind, state, step, percent, ready, error, code; None before it."""
        return jobs.status(project)

    def start(self, project: Project, kind: str, rev: int | None = None) -> None:
        """`rev` is the version the person was looking at when they pressed the button."""
        if kind == "setup":  # it is what brings the libraries, so it runs without them
            home = str(self.services.data_dir)
            work = jobs.start(project, kind, sys.executable, wait=0, home=home)
        else:
            work = jobs.start(project, kind, self.python(), wait=0, rev=rev)
        if work.get("already") and (kind, rev) != (
            work.get("kind"),
            work.get("rev") if rev else rev,
        ):
            raise jobs.Told("Other work on this reel is going on.", "other_work")

    def stop(self, project: Project, launch: str = "") -> None:
        jobs.stop(project, launch=launch)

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
                if path == self.video(project, kind, rev):
                    found[rev] = path
        return found

    def video(self, project: Project, kind: str, rev: int) -> Path:
        return jobs.result_path(project, kind, project.revision(rev))

    def font_has_come(self, project: Project, reel: Reel) -> bool:
        """Whether the last video of this edit was drawn without a font that is here now."""
        return jobs.font_has_come(project, reel)

    def doubts(self, project: Project, source_id: str) -> set[str]:
        """Words that the recogniser was not sure of."""
        known = jobs.analysis(project, source_id) or {}
        return {word for word, _ in known.get("unsure", [])}

    def maybe(self, project: Project, reel: Reel, source_id: str) -> dict[str, str]:
        """Words that may be a name or not: {the word: the name}."""
        out = {}
        if transcript := reel.sources[source_id].get("transcript"):
            words = project.transcript(transcript).words
            for name, run in names_in(project, reel.data, words):
                if not name.sure:
                    out |= {word.id: name.name for word in run}
        return out

    def otherwise(self, project: Project, reel: Reel, source_id: str) -> list[dict]:
        """Where a second model has heard other words: {words, heard, other}."""
        return jobs.heard_otherwise(project, reel, source_id)

    def heard(self, project: Project, source_id: str) -> str:
        """Of a video without words: "silence", "unclear" when somebody speaks and not a word was
        made out, "" while nobody has listened to it."""
        known = jobs.analysis(project, source_id)
        if known is None or known.get("words"):
            return ""
        return "unclear" if known.get("speech") else "silence"

    def stage(self, project: Project, reel: Reel) -> dict | None:
        """What to draw over the video, for `createStage`; None when there is nothing."""
        return render.stage_of(project, reel)

    def look(self, project: Project, reel: Reel) -> Look:
        return Look(project, reel.data.get("brand"))

    def fonts(self, project: Project) -> dict[str, Path]:
        """The files of the fonts by their names on the page: of this reel, and of the edit before
        it, which the Studio shows beside."""
        reel, out = project.load(), {}
        change = project.last_change(reel.rev)
        for each in [reel] if change == 1 else [project.revision(change - 1), reel]:
            look = self.look(project, each)
            out |= {family(path): path for path in look.fonts.values()}
            out |= more_fonts(project, each, look)
        return out

    def aim(self, project: Project, reel: Reel, item: dict, first: int, last: int) -> list[float]:
        """Which part of a picture wider than the window is shown, as the renderer crops it."""
        layout = layout_of(project, reel)
        return framing.shot(project, reel, item, first, last, layout)["aim"]

    def shade(self, project: Project, reel: Reel, item: dict, first: int, last: int) -> str:
        """The colour of these frames of a source as the renderer takes it, in short."""
        return color.in_short(color.of(project, reel, item, first, last))

    def level(self, reel: Reel) -> float:
        return render.music_level(reel)

    def written(self, project: Project, reel: Reel) -> list[dict]:
        """What the checks find in the edit alone, before anything is drawn."""
        return checks.written(project, reel)

    def found(self, project: Project, reel: Reel, written: list[dict]) -> dict:
        """`findings`: what was `written` and what the render of this very edit has added, and its
        `cover`, when it is there."""
        return jobs.found(project, reel, written=written)

    def brand(self, project: Project, reel: Reel) -> str:
        """Changes when the brand of the reel does, and when a font has come."""
        fonts = noto.installed(home_of(project))
        return ".".join([stamp(project, reel.data.get("brand")), *fonts])

    def brand_of_new(self, data: Path) -> dict:
        """What a reel begins with, as when the agent starts one."""
        slug = default(data)
        return {"brand": slug} if slug else {}

    def suffixes(self) -> set[str]:
        return media.VIDEOS | media.PHOTOS | media.MUSIC

    # The files of the person are opened by native decoders. A damaged one may bring such a decoder
    # down, so it happens in a process of its own and never in that of Hermes.

    def _ask(self, project: Project, command: str, *facts: object, limit: float) -> Any:
        try:
            return jobs.helper(self.python(), command, project.folder, *facts, limit=limit)
        except ProjectError as error:
            if isinstance(error.__context__, (subprocess.TimeoutExpired, OSError)):
                raise Late(str(error)) from error
            raise

    def take(self, project: Project, path: Path) -> dict:
        return self._ask(project, "take", path, "person", limit=TAKE_LIMIT)

    def name(self, project: Project, source_id: str, names: list[str]) -> None:
        """What the person calls the file: in a project it is named by its content."""
        source = project.load().sources[source_id]
        for name in names:
            jobs.add_name(project, source, name)

    def names(self, project: Project, reel: Reel) -> dict[str, list[str]]:
        """What the person calls the files, by source; an address is no name."""
        known, out = jobs.names(project), {}
        for source in reel.data["sources"]:
            names = [IN_CHAT.sub("", name) for name in known.get(source["sha256"], [])]
            names = [name for name in names if not (NO_NAME.fullmatch(name) or is_link(name))]
            out[source["id"]] = list(dict.fromkeys(names))
        return out

    def lost(self, project: Project) -> list[dict]:
        """Files that did not come by their links. An address without its key: nobody reads it."""
        return [
            {**row, "name": row["name"].partition("?")[0] if is_link(row["name"]) else row["name"]}
            for row in jobs.lost(project)
        ]

    def forget_lost(self, project: Project, lost_id: str) -> None:
        jobs.found_again(project, lost_id)

    def stills(self, project: Project, wanted: list[tuple[Path, int | str, Path]]) -> None:
        """Write small pictures: (source, its frame, the JPEG to write) for each. After the frame
        and a colon may stand a colour, as `shade` gives it."""
        facts = [each for one in wanted for each in one]
        self._ask(project, "stills", *facts, limit=STILLS_LIMIT)
