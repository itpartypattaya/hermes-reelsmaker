"""Backend of the Studio.

It takes numbers of projects, files and revisions, never paths, and reads and writes only inside
the data folder of the plugin. Edits go through `ops.edit` like those of the agent, signed
"person" and made for the revision the person was looking at.

A refusal that the person should hear about ("the agent has changed the reel meanwhile") is an
ordinary answer with `refused`, so the screen can tell it from a lost connection.

No `from __future__ import annotations` here: Hermes need not put this module into `sys.modules`,
and then pydantic cannot look up annotations kept as text.
"""

import base64
import contextlib
import hashlib
import importlib
import json
import logging
import re
import shutil
import sys
import threading
import time
import types
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field


def _own() -> Any:
    """This plugin as a package of its own name, read anew each time Hermes loads this file.

    Hermes loads it alone, by its path. Putting the folder on `sys.path` would offer our `tools`
    and `tests` to all of Hermes, and after an update the old modules would stay in memory."""
    name = "hermes_reelsmaker_panel"
    for old in [each for each in sys.modules if each == name or each.startswith(f"{name}.")]:
        del sys.modules[old]
    package = types.ModuleType(name)
    package.__path__ = [str(Path(__file__).resolve().parent.parent)]
    sys.modules[name] = package
    return importlib.import_module(f"{name}.dashboard.view")


view = _own()
ops, Project, ProjectError = view.ops, view.Project, view.ops.ProjectError
_core = sys.modules[ops.__name__.replace(".ops", ".project")]
Conflict, NotFound = _core.Conflict, _core.NotFound

CHUNK = 1 << 20
UPLOAD = re.compile(r"u-[0-9a-f]{16}")
OF_AN_UPLOAD = re.compile(r"(u-[0-9a-f]{16})(\.\w+)?")  # its bytes, its record, a draft of it
PATIENCE = 15  # s to wait for another request about the same file
SPARE = 2 << 30  # bytes left free beside an upload: its copy in the project and a render
DOUBT = 600  # s after which a film that broke the decoder is tried once more
ABANDONED = 7 * 24 * 3600  # s without a new piece, and an upload is taken for forgotten
STOPPED = 3600  # s without a new byte: a copy into a project is given half of it at most
STILLS = 600  # small pictures kept with a project, about 20 KB each
# What a hand can do in the Studio, and with which fields. The rest belongs to the chat.
BY_HAND = {
    "move": {"clip", "after"},
    "trim": {"clip", "trim"},
    "cut": {"clip"},
    "restore": {"piece"},
    "join": {"clip"},
    "caption": {"clip", "words", "text"},
    "change_scene": {"scene", "at"},
    "look": {"clip", "color"},
    "change_insert": {"insert", "at", "color"},
    "set": {"music", "color", "meant"},
    "change_task": {"task", "state", "agreed"},
    "undo": set(),
}
CAPTION = 120  # letters that a hand puts in the place of a word
BREAKS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
LEVEL = (-60, 0)  # dB
# A frame of a source, and the five numbers of its colour when it has one.
PLACE = re.compile(r"(\d{1,9})(:-?(?:100|\d\d?)(?:\.-?(?:100|\d\d?)){4})?")
SHIFT = 10 * 60 * 30  # frames an edge moves at most: a photo has no end of its own to stop it


class Edits(BaseModel):
    base_rev: int
    edits: list[dict] = Field(min_length=1, max_length=20)


class Make(BaseModel):
    what: Literal["draft", "final", "setup"]
    rev: int


class Begin(BaseModel):
    name: str = Field(max_length=400)
    size: int = Field(gt=0)
    mark: str = Field(pattern="^[0-9a-f]{64}$")  # of the whole file, see `_mark`


class Part(BaseModel):
    at: int = Field(ge=0)
    data: str = Field(max_length=2 * CHUNK)


class Stop(BaseModel):
    launch: str = Field("", max_length=40)  # of the work that the person has seen


class End(BaseModel):
    choice: str = Field("", max_length=40)  # marks one press of "Choose": what is asked once more


class Refused(ProjectError):
    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code


def _check_by_hand(edits: list[dict], asked: set[str]) -> None:
    """`asked` are the names that may stand in the captions or not."""
    for each in edits:
        allowed = BY_HAND.get(str(each.get("op")))
        if allowed is None or not set(each) <= allowed | {"op"}:
            raise Refused("refused", "The Studio cannot make this edit, write it in the chat.")
        if each["op"] == "caption" and each.get("text", 0) is not None:
            text = each.get("text")  # null is what was heard, "" takes the word off the screen
            line = isinstance(text, str) and len(text) <= CAPTION and not BREAKS.search(text)
            if not line or (text and not text.strip()):
                raise Refused("refused", f"A caption is one line of up to {CAPTION} letters.")
        if each["op"] == "change_task":
            said = (each.get("state"), each.get("agreed", False))
            if said not in (("done", True), ("skipped", False), ("todo", False)):
                raise Refused("refused", "Here a point is done, not needed or not done yet.")
        if each["op"] == "trim":
            trim = each.get("trim")
            if isinstance(trim, list) and any(isinstance(v, int) and abs(v) > SHIFT for v in trim):
                raise Refused("refused", "An edge cannot be moved that far.")
        if each["op"] == "set":
            if set(each) == {"op", "color"}:  # its numbers are checked by the edit
                continue
            if "meant" in each:
                said = each["meant"] if set(each) == {"op", "meant"} else None
                known = isinstance(said, dict) and len(said) == 1 and set(said) <= asked
                if not known or not isinstance(next(iter(said.values())), bool):
                    raise Refused(
                        "refused", "Here only the names that are asked about are settled."
                    )
                continue
            music = each.get("music", 0) if "color" not in each else 0
            if music is None:  # taken out
                continue
            if not isinstance(music, dict) or len(music) != 1 or not set(music) <= {"level", "at"}:
                raise Refused("refused", "In the Studio the music is moved, made quieter or not.")
            level = music.get("level", 0)
            if type(level) not in (int, float) or not LEVEL[0] <= level <= LEVEL[1]:
                raise Refused("refused", f"The level goes from {LEVEL[0]} to {LEVEL[1]} dB.")


def _mark(path: Path) -> str:
    """What a file is known by: the hash of the hashes of its pieces. A browser cannot hash a file
    of 500 MB in one go, `crypto.subtle` wants all of it in memory."""
    pieces = hashlib.sha256()
    with open(path, "rb") as file:
        while piece := file.read(CHUNK):
            pieces.update(hashlib.sha256(piece).digest())
    return pieces.hexdigest()


def _facts(upload: Path) -> dict:
    """The record of an upload, {} when there is none that can be read."""
    try:
        return json.loads(upload.with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Panel:
    def __init__(self, engine: Any = None):
        self.engine = engine
        self.seen: dict = {}
        self.drawing = threading.Lock()  # one process at a time looks into the sources
        self.acting = threading.Lock()  # an edit and a render do not begin at the same moment
        # Films that broke the decoder and pictures that failed, with the time it happened.
        self.damaged: dict[Path, float] = {}
        self.locks = threading.Lock()
        self.files: dict[str, threading.Lock] = {}
        self.listing = threading.Lock()
        self.listed: dict[Path, tuple[float, list[dict]]] = {}  # when it was begun, and the rows

    @contextlib.contextmanager
    def sending(self, project: Any, number: str) -> Iterator[None]:
        """Two windows may send the same file at once: its pieces and its end go one by one.

        Taking a large file in lasts longer than Hermes waits for an answer. Whoever asks meanwhile
        hears that it is going on, and finds the result a little later."""
        if not UPLOAD.fullmatch(number):
            raise Refused("gone", "There is no such upload.")
        with self.locks:
            lock = self.files.setdefault(f"{project.folder}/{number}", threading.Lock())
        if not lock.acquire(timeout=PATIENCE):
            raise Refused("taking", "The file is being taken in.")
        try:
            yield
        finally:
            lock.release()

    def sweep(self, root: Path) -> None:
        """Take away the uploads nobody came back to, of all the reels: they may be gigabytes.

        What has become a source stays with its small record, and so does what is being taken in.
        What has no record is no upload: somebody has put it into the folder by hand."""
        found: dict[Path, list[Path]] = {}
        for path in root.glob("r-*/inbox/u-*"):
            if own := OF_AN_UPLOAD.fullmatch(path.name):
                found.setdefault(path.with_name(own[1]), []).append(path)
        for upload, files in found.items():
            with self.locks:
                lock = self.files.setdefault(
                    f"{upload.parent.parent}/{upload.name}", threading.Lock()
                )
            if not lock.acquire(blocking=False):
                continue
            try:
                last, facts = max(path.stat().st_mtime for path in files), _facts(upload)
                if time.time() - last < ABANDONED or not facts or "source" in facts:
                    continue
                for path in files:
                    path.unlink()
            except OSError:  # somebody else holds it or has taken it away
                continue
            finally:
                lock.release()
        for draft in root.glob("r-*/sources/.*.part"):  # of a process that was stopped at its work
            with contextlib.suppress(OSError):
                if time.time() - draft.stat().st_mtime > STOPPED:
                    draft.unlink()

    def build_router(self, services: Any) -> APIRouter:
        router = APIRouter()

        def engine() -> Any:
            """Hermes gives its services only inside a request, for the profile that sent it."""
            return self.engine or view.Engine(services.services)

        def root() -> Path:
            try:
                return Path(services.services.data_dir) / "projects"
            except RuntimeError as error:  # the plugin is off for this agent
                raise HTTPException(409, str(error)) from error

        def opened(reel: str) -> Any:
            project = Project.open(root(), reel)
            if not (project.folder / "reel.json").exists():
                raise Refused("not_found", f"There is no project {reel}.")
            return project

        def answer(act: Callable[[], dict]) -> dict:
            try:
                return act()
            except ProjectError as error:
                refused = {"code": error.code, "text": str(error)}
                if isinstance(error, Conflict):
                    refused["rev"] = error.rev
                return {"refused": refused}

        def show(project: Any) -> dict:
            return view.describe(project, engine(), self.seen)

        def idle(project: Any) -> None:
            work = engine().status(project)
            if work and work["state"] in view.BUSY:
                raise Refused("working", "Work on this reel is going on, wait for its end.")

        @router.get("/reels")
        def reels() -> dict:
            """All the reels, the one touched last first. Windows that ask together get one answer
            together, if it was begun after they had asked: an older one may lack the last edit."""
            asked, place = time.perf_counter(), root()
            with self.listing:
                if place not in self.listed or self.listed[place][0] < asked:
                    self.listed[place] = (time.perf_counter(), rows_of(place))
                return {"reels": self.listed[place][1]}

        def rows_of(place: Path) -> list[dict]:
            found, rows = [], []
            for path in place.glob("r-*/reel.json"):
                with contextlib.suppress(FileNotFoundError):  # removed at this moment
                    found.append((path.stat().st_mtime, path.parent))
            for changed, folder in sorted(found, reverse=True)[:30]:
                row = {"id": folder.name, "changed": changed}
                try:
                    row |= view.in_short(Project(folder), engine())
                except Exception as error:  # one that cannot be shown does not hide the others
                    if not (folder / "reel.json").exists():  # removed at this moment
                        continue
                    if not isinstance(error, ProjectError):
                        logging.getLogger(__name__).exception("%s cannot be shown", folder.name)
                    newer = getattr(error, "code", "") == "unknown_schema"
                    row |= {"title": "", "phase": "newer" if newer else "broken"}
                rows.append(row)
            return rows

        @router.post("/reels")
        def create() -> dict:
            def act() -> dict:
                brand = engine().brand_of_new(root().parent)
                return {"id": Project.create(root(), by="person", **brand).id}

            return answer(act)

        @router.get("/reel/{reel}")
        def look(reel: str, have: str = "") -> dict:
            def act() -> dict:
                project = opened(reel)
                try:
                    now = show(project)
                except (
                    NotFound,
                    ValueError,
                ) as error:  # a version is lost, or a note is half written
                    raise Refused("broken", str(error)) from error
                names = ("rev", "phase", "video", "final", "findings", "cover", "written", "lost")
                # How far a work has come is no news about the reel: it goes by itself.
                work = now["work"] or {}
                facts = [now[name] for name in names]
                facts.append([source["names"] for source in now["sources"]])
                facts += [work.get(name) for name in ("kind", "state", "error", "code")]
                stamp = hashlib.sha256(json.dumps(facts).encode()).hexdigest()[:16]
                if have != stamp:
                    return {"stamp": stamp, "reel": now}
                return {"same": True, **({"work": work} if work else {})}

            return answer(act)

        @router.post("/reel/{reel}/edit")
        def edit(reel: str, body: Edits) -> dict:
            def act() -> dict:
                project = opened(reel)
                now = project.load()
                settles = any("meant" in each for each in body.edits)
                asked = {
                    name
                    for clip in now.data["clips"]
                    if settles
                    for name in engine().maybe(project, now, clip).values()
                }
                _check_by_hand(body.edits, asked)
                music = now.data.get("music")
                for each in body.edits:
                    if each["op"] == "set" and "music" in each:
                        if not music:
                            raise Refused("refused", "There is no music in the reel.")
                with self.acting:
                    idle(project)
                    result = ops.edit(project, body.base_rev, "person", body.edits)
                with contextlib.suppress(RuntimeError):  # it only saves other windows a second
                    news = {"project": project.id, "rev": result["rev"]}
                    services.services.events.emit("changed", news)
                return {"rev": result["rev"], "notes": result["notes"], "reel": show(project)}

            return answer(act)

        @router.post("/reel/{reel}/make")
        def make(reel: str, body: Make) -> dict:
            def act() -> dict:
                project = opened(reel)
                with self.acting:
                    rev = project.load().rev
                    if rev != body.rev:
                        raise Conflict("The reel has changed since it was shown.", body.rev, rev)
                    engine().start(project, body.what, rev)
                return {"reel": show(project)}

            return answer(act)

        @router.post("/reel/{reel}/stop")
        def stop(reel: str, body: Stop) -> dict:
            def act() -> dict:
                project = opened(reel)
                engine().stop(project, body.launch)
                return {"reel": show(project)}

            return answer(act)

        @router.post("/reel/{reel}/lost/{number}/forget")
        def forget_lost(reel: str, number: str) -> dict:
            """The person has read which file did not come by its link."""

            def act() -> dict:
                project = opened(reel)
                engine().forget_lost(project, number)
                return {"reel": show(project)}

            return answer(act)

        @router.get("/reel/{reel}/chat")
        def chat(reel: str) -> dict:
            """Where the words of the person go, asked when there are some."""

            def act() -> dict:
                sessions = getattr(services.services, "sessions", None)
                return {"chat": view.chat(opened(reel), sessions)}

            return answer(act)

        @router.get("/reel/{reel}/video/{kind}/{rev}")
        def video(reel: str, kind: Literal["base", "final"], rev: int, at: int = 0) -> dict:
            def act() -> dict:
                project = opened(reel)
                try:
                    with open(engine().video(project, kind, rev), "rb") as file:
                        file.seek(max(0, at))
                        return {"data": base64.b64encode(file.read(CHUNK)).decode()}
                except (FileNotFoundError, NotFound) as error:
                    raise Refused("gone", "This video is no longer there.") from error

            return answer(act)

        def draw(project: Any, missing: list[tuple[Path, int | str, Path]]) -> None:
            """All together; when that breaks, file by file, so a damaged one hides only itself.
            When the machine is too slow, no file is to blame, and more processes make it slower."""
            try:
                engine().stills(project, missing)
                self.damaged |= {out: time.time() for _, _, out in missing if not out.exists()}
            except ProjectError as error:
                if error.code in ("no_libraries", "slow"):
                    raise
                missing = [each for each in missing if not each[2].exists()]
                files = {each[0] for each in missing}
                if len(files) == 1:  # its place stays empty on the screen, and nobody waits again
                    self.damaged |= {file: time.time() for file in files}
                    return
                for file in files:
                    draw(project, [each for each in missing if each[0] == file])

        @router.get("/reel/{reel}/stills")
        def stills(reel: str, want: str = Query(max_length=900)) -> dict:
            """Pictures of the sources, want=s1:30,s2:0. They are made together, by one process, and
            kept: a source never changes. After a frame may stand the `shade` it is shown in."""

            def act() -> dict:
                project = opened(reel)
                sources, folder = project.load().sources, project.folder / "stills"
                folder.mkdir(exist_ok=True)
                asked = {}
                names = dict.fromkeys(want.split(","))
                if len(names) > 24:
                    raise Refused("refused", "Too many pictures at once.")
                for name in names:
                    source, _, place = name.partition(":")
                    if source not in sources or not (found := PLACE.fullmatch(place)):
                        raise Refused("not_found", f"There is no picture {name}.")
                    known = sources[source]
                    # a photo is the same in every frame
                    place = min(int(found[1]), known.get("frames", 1) - 1)
                    shade = found[2] or ""
                    path = folder / f"{known['sha256'][:16]}-{place}{shade.replace(':', '-')}.jpg"
                    frame = f"{place}{shade}" if shade else place
                    asked[name] = (project.folder / known["file"], frame, path)

                def lacking() -> list[tuple[Path, int | str, Path]]:
                    since = time.time() - DOUBT
                    return [
                        each
                        for each in {each[2]: each for each in asked.values()}.values()
                        if not each[2].exists()
                        and max(self.damaged.get(path, 0) for path in (each[0], each[2])) <= since
                    ]

                if lacking():
                    with self.drawing:
                        if missing := lacking():  # another window may have asked for the same
                            try:
                                draw(project, missing)
                            except ProjectError as error:
                                if error.code != "slow":
                                    raise
                        old = sorted(folder.glob("*.jpg"), key=lambda path: path.stat().st_mtime)
                        for path in set(old[:-STILLS]) - {each[2] for each in asked.values()}:
                            path.unlink(missing_ok=True)
                pictures = {}
                for name, (_, _, path) in asked.items():
                    with contextlib.suppress(FileNotFoundError):
                        pictures[name] = path.read_bytes()
                coded = {name: base64.b64encode(data).decode() for name, data in pictures.items()}
                late = {each[2] for each in lacking()}  # not damaged: the machine had no time
                late = [
                    name for name, each in asked.items() if name not in coded and each[2] in late
                ]
                return {"pictures": coded, **({"late": late} if late else {})}

            return answer(act)

        @router.get("/reel/{reel}/font/{name}")
        def font(reel: str, name: str, at: int = 0) -> dict:
            """In pieces: Chinese is 18 MB, and the machine of the agent may be far away."""

            def act() -> dict:
                path = engine().fonts(opened(reel)).get(name)
                if path is None:
                    raise Refused("gone", "The reel has no such font now.")
                with open(path, "rb") as file:
                    file.seek(max(0, at))
                    piece = base64.b64encode(file.read(CHUNK)).decode()
                return {"data": piece, "size": path.stat().st_size}

            return answer(act)

        @router.get("/reel/{reel}/cover")
        def cover(reel: str) -> dict:
            def act() -> dict:
                project = opened(reel)
                file = engine().found(project, project.load(), []).get("cover")
                if not file:
                    raise Refused("gone", "This cover is no longer there.")
                return {"data": base64.b64encode(Path(file).read_bytes()).decode()}

            return answer(act)

        # A file goes straight to the machine of the agent in pieces. The same file offered again,
        # after a lost connection or a closed page, goes on from where it stopped.

        # Of a finished one only its small record stays: when the answer was lost on its way, the
        # file is not sent all over again.

        def upload(project: Any, number: str) -> tuple[Path, dict]:
            path = project.folder / "inbox" / number
            if not (facts := _facts(path)):
                raise Refused("gone", "This upload is not there, choose the file again.")
            return path, facts

        def finished(project: Any, facts: dict) -> str:
            """The source that this upload has become, unless a recovery has taken it back."""
            known = project.load().sources.get(facts.get("source", ""))
            same = known and facts.get("sha256", known["sha256"]) == known["sha256"]
            return known["id"] if same else ""

        def note(path: Path, facts: dict) -> None:
            draft = path.with_suffix(".part")
            draft.write_text(json.dumps(facts), encoding="utf-8")
            draft.replace(path.with_suffix(".json"))

        def play(project: Any, source: str) -> None:
            """Music dropped into a reel without music can mean only one thing. Somebody who has
            chosen another one meanwhile goes first."""
            for _ in range(5):
                reel = project.load()
                if reel.sources[source]["kind"] != "music" or "music" in reel.data:
                    return
                with contextlib.suppress(Conflict):
                    chosen = [{"op": "set", "music": {"src": source}}]
                    ops.edit(project, reel.rev, "person", chosen)
                    return

        def taken(project: Any, source: str, new: bool) -> dict:
            return {"source": source, "new": new, "reel": show(project)}

        @router.post("/reel/{reel}/upload")
        def begin(reel: str, body: Begin) -> dict:
            def act() -> dict:
                project = opened(reel)
                engine().python()  # said before the file is on its way, not after
                suffix = Path(body.name).suffix.lower()
                if suffix not in engine().suffixes():
                    raise Refused("bad_file", f"{suffix or 'This file'} is no video, photo, music.")
                inbox = project.folder / "inbox"
                inbox.mkdir(exist_ok=True)
                name = hashlib.sha256(f"{body.size}|{body.mark}|{suffix}".encode()).hexdigest()
                path = inbox / f"u-{name[:16]}"
                with self.sending(project, path.name):
                    self.sweep(root())  # all but this one, it is held here
                    names = [body.name]  # one file may be offered under two
                    if facts := _facts(path):
                        names = list(dict.fromkeys([*facts.get("names", []), body.name]))
                        if source := finished(project, facts):
                            engine().name(project, source, names)
                            return {"upload": path.name, "have": body.size}
                        cut_off = path.with_name(path.name + suffix)
                        if cut_off.exists() and not path.exists():  # Hermes was closed at `end`
                            try:
                                cut_off.replace(path)
                            except PermissionError as error:  # its process is at it still
                                raise Refused("taking", "The file is being taken in.") from error
                    have = path.stat().st_size if path.exists() else 0
                    if 2 * body.size - have + SPARE > shutil.disk_usage(inbox).free:
                        raise Refused("no_space", "There is not enough free space for this file.")
                    facts = {"size": body.size, "mark": body.mark, "suffix": suffix}
                    note(path, {**facts, "names": names})
                return {"upload": path.name, "have": have}

            return answer(act)

        @router.post("/reel/{reel}/upload/{number}")
        def part(reel: str, number: str, body: Part) -> dict:
            def act() -> dict:
                project = opened(reel)
                try:
                    raw = base64.b64decode(body.data, validate=True)
                except ValueError as error:
                    raise Refused("damaged", "A damaged piece of the file.") from error
                with self.sending(project, number):
                    path, facts = upload(project, number)
                    if finished(project, facts):
                        return {"have": facts["size"]}
                    have = path.stat().st_size if path.exists() else 0
                    if body.at != have:  # sent twice, or something before it was lost
                        return {"have": have}
                    if have + len(raw) > facts["size"]:
                        raise Refused("bad_file", "The file is longer than it was said to be.")
                    with open(path, "ab") as file:
                        file.write(raw)
                return {"have": have + len(raw)}

            return answer(act)

        @router.post("/reel/{reel}/upload/{number}/end")
        def end(reel: str, number: str, body: End) -> dict:
            def act() -> dict:
                project = opened(reel)
                with self.sending(project, number):
                    path, facts = upload(project, number)
                    if source := finished(project, facts):
                        # Music that was there already: the person may have taken it out since.
                        if not body.choice or body.choice not in facts.get("played", []):
                            play(project, source)
                            note(path, {**facts, "played": [*facts.get("played", []), body.choice]})
                        return taken(project, source, new=False)
                    have = path.stat().st_size if path.exists() else 0
                    if have < facts["size"]:
                        return {"have": have}
                    engine().python()  # before anything is moved: without it the file only waits
                    named = path.with_name(path.name + facts["suffix"])
                    try:
                        if _mark(path) != facts["mark"]:
                            raise Refused("damaged", "The file came damaged, send it again.")
                        path.replace(named)
                        source = engine().take(project, named)
                        engine().name(project, source["id"], facts.get("names", []))
                        facts |= {"source": source["id"], "sha256": source["sha256"]}
                        note(path, facts)
                    except ProjectError as error:
                        if error.code in ("busy", "slow"):  # nothing is wrong with the file
                            named.replace(path)
                            if error.code == "slow":
                                raise
                            raise Refused("taking", str(error)) from error  # it is asked again soon
                        path.with_suffix(".json").unlink()
                        path.unlink(missing_ok=True)
                        if error.code == "bad_file":  # of the right kind and whole, but not a film
                            raise Refused("not_opened", str(error)) from error
                        raise
                    finally:  # taken or refused, this copy is not needed
                        named.unlink(missing_ok=True)
                    play(project, source["id"])
                    note(path, {**facts, "played": [body.choice]})
                return taken(project, source["id"], source["new"])

            return answer(act)

        @router.post("/reel/{reel}/upload/{number}/forget")
        def forget(reel: str, number: str) -> dict:
            def act() -> dict:
                project = opened(reel)
                with self.sending(project, number):
                    path, _ = upload(project, number)
                    path.unlink(missing_ok=True)
                    path.with_suffix(".json").unlink()
                return {}

            return answer(act)

        return router


dashboard_backend = Panel()
