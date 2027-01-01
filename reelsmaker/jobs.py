"""Long work: its own process, its progress in a file, its result next to the project.

Nothing here depends on a chat, a terminal or a notice that arrives in time. Whoever opens the
project later sees in `jobs/state.json` what was asked, how far it got and what came out, and a
work that was cut off goes on from its finished parts.

Whether a worker is alive is told by a lock that the system itself releases when its owner dies.
A process number would not do: it may already belong to another program, and on Windows
`Popen([sys.executable, ...]).pid` is the number of a launcher, not of Python.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from . import color, environment, faces, fetch, letters, noto, spelling, tinyasr
from .brand import Look, home_of
from .ops import EditRefused, edit_now, names_in, with_names
from .project import FPS, Project, ProjectError, Reel, _patiently, _try_lock, _unlock, _write
from .schema import montage
from .sound import LOCAL_MIN
from .texts import more_fonts

KINDS = ("setup", "font", "fetch", "prepare", "draft", "final")
BARE = ("setup", "font")  # these need nothing but Python itself
BUSY = ("start", "wait", "run")
TRIES = 3  # starts of one work that keeps dying; after that the person has to know
SLOW_START = 20  # s a worker may take to appear on a loaded machine
TELEGRAM = 48_000_000  # bytes; a bot may send 50 MB, and it is not said which megabytes


class Stopped(Exception):
    """The person asked to stop."""


class CannotHear(ProjectError):
    """The file cannot be listened to in the way that was asked for."""

    code = "cannot_hear"


# --- locks and state --------------------------------------------------------------------------


@contextlib.contextmanager
def hold(path: Path, wait: float = 0.0) -> Iterator[bool]:
    """True while the lock is ours, False when somebody else keeps it longer than `wait` s."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as file:
        end = time.monotonic() + wait
        while not (mine := _try_lock(file.fileno())) and time.monotonic() < end:
            time.sleep(0.05)
        try:
            yield mine
        finally:
            if mine:
                _unlock(file.fileno())


def held(path: Path) -> bool:
    if not path.exists():
        return False
    with hold(path) as mine:
        return not mine


def _file(project: Project, name: str) -> Path:
    return project.folder / "jobs" / name


def _read(path: Path) -> dict | None:
    """The content of the file, or None when there is none. One that is damaged does not shut the
    reel: it is put aside, and what it told is found out or asked for again.

    Now and then Windows takes the old file away some milliseconds before it puts the new one in
    its place. The draft of the new one lies beside it then: this file is coming, not missing."""
    end = time.monotonic() + 1
    while True:
        coming = any(path.parent.glob(f"{path.name}.*.tmp"))
        try:
            found = json.loads(_patiently(path.read_bytes).decode("utf-8"))
            if isinstance(found, dict):
                return found
        except FileNotFoundError:
            if not coming or time.monotonic() > end:
                return None
            time.sleep(0.01)
            continue
        except ValueError:
            pass
        with contextlib.suppress(OSError):  # somebody else has done it at this moment
            path.replace(path.with_name(f"{path.name}.broken"))
        return None


def status(project: Project) -> dict | None:
    """The last work of the project, or None. A worker that died shows as "cut_off", and as
    "stopped" when it had been asked to stop: what the person has stopped does not go on."""
    state = _read(_file(project, "state.json"))
    if state is None or state["state"] not in BUSY or held(_file(project, "worker.lock")):
        return state
    if state["state"] == "start" and time.time() - state["at"] < SLOW_START:
        return state
    state = _read(_file(project, "state.json"))  # it may have ended between the two looks
    if state["state"] in BUSY:
        state["state"] = "stopped" if _file(project, "stop").exists() else "cut_off"
    return state


# --- starting and stopping --------------------------------------------------------------------


SUFFIX = {"cover": ".jpg"}


def result_path(project: Project, kind: str, reel: Reel, look: Look | None = None) -> Path:
    """A file is named by the revision whose edit it shows, not by later paperwork.

    `kind` is draft, final, cover or base, the reel without graphics for the player of the Studio.
    And by the edit itself with the films it is made of: after a recovery the same number and the
    same name of a source may stand for something else.
    """
    rev = project.origin(reel.rev)
    films = {source["id"]: source["sha256"] for source in reel.data["sources"]}
    used = {item["src"] for item in reel.data["clips"] + reel.data["inserts"]}
    shown: list = [montage(reel.data), {name: films[name] for name in sorted(used)}]
    if "brand" in reel.data:  # another colour of the brand is another reel
        shown.append((look or Look(project, reel.data["brand"])).mark())
    if kind != "base":  # a font that has come draws the characters otherwise, and it has none
        shown += _more(project, reel, look)
    measured = [
        "failed" if faces.failed(project, source) else faces.known(project, source) is not None
        for source in (reel.sources[name] for name in sorted(used))
    ]
    shown.append(measured)  # a title stands elsewhere once the faces are known
    if corrected := color.seen(project, reel):  # without a light the auto colour changes nothing
        shown.append({"light": corrected})
    talk = [wordless_talk(project, reel, clip) for clip in reel.data["clips"]]
    if any(talk):  # and such a clip sounds otherwise once somebody has listened to it
        shown.append(talk)
    what = json.dumps(shown, sort_keys=True).encode()
    mark = hashlib.sha256(what).hexdigest()[:6]
    return project.folder / "out" / f"{project.id}-{kind}-{rev}-{mark}{SUFFIX.get(kind, '.mp4')}"


def _more(project: Project, reel: Reel, look: Look | None) -> list[str]:
    if not noto.installed(home_of(project)):
        return []
    return sorted(more_fonts(project, reel, look or Look(project, reel.data.get("brand"))))


def _drawn(project: Project, reel: Reel, look: Look | None = None) -> dict:
    """What is known of the last drawing of this edit: `drawn`, the remarks, and its `fonts`."""
    return _read(result_path(project, "base", reel, look).with_suffix(".json")) or {}


def font_has_come(project: Project, reel: Reel, look: Look | None = None) -> bool:
    """Whether this edit was drawn before a font for it was here, or while a damaged one was."""
    note = _drawn(project, reel, look)
    return bool(note) and note.get("fonts", []) != _more(project, reel, look)


def start(
    project: Project,
    kind: str,
    python: str = sys.executable,
    wait: float = 6.0,
    tries: int = 1,
    rev: int | None = None,
    **options: Any,
) -> dict:
    """Start a worker unless one is at it, wait a moment for a quick end and return the state.

    `python` is the interpreter that has the media libraries. `rev` is for a work that goes on:
    the person asked for that edit, whatever has been changed since.
    """
    if kind not in KINDS:
        raise ProjectError(f"There is no work called {kind!r}: use {', '.join(KINDS)}.")
    folder = _file(project, "")
    folder.mkdir(exist_ok=True)
    fresh = tries == 1  # somebody asks for it, it is not a work that goes on
    call = {"what": "setup" if kind == "font" else kind, **options}
    if fresh and kind == "prepare":  # why not is told at once, not by a work that has failed
        try:
            to_hear(project, options)
        except CannotHear:
            _forget(project, call, exactly=True)
            raise
    with hold(_file(project, "start.lock"), wait=10) as mine:
        now = status(project)
        if not mine or (now and now["state"] in BUSY):
            return {**(now or {}), "already": True}
        if not fresh and now and now["state"] == "stopped":  # a moment ago, from the Studio
            return now
        reel = project.load() if rev is None else project.revision(rev)
        rev = reel.rev
        if fresh and now and now["state"] == "cut_off":  # nobody will go on with it after this
            brought = _links({"options": options})
            keep_waiting(project, add=[link for link in _links(now) if link not in brought])
        if kind in ("draft", "final"):
            ready = result_path(project, kind, reel)
            copied = not options.get("telegram") or not _too_large(ready) or light(ready).exists()
            if ready.exists() and _is_whole(project, reel) and copied:
                done = {"state": "done", "percent": 100, "file": str(ready)}
                done["ready"] = [clip["id"] for clip in reel.data["clips"]]
                done |= found(project, reel)
                state = {"kind": kind, "rev": rev, "options": options, "at": time.time(), **done}
                _write(_file(project, "state.json"), state)
                # The Studio keeps the base before this one: this is the one seen last.
                os.utime(result_path(project, "base", reel))
                _forget(project, call)
                return state
        _file(project, "stop").unlink(missing_ok=True)
        state = {"kind": kind, "rev": rev, "options": options, "state": "start", "percent": 0}
        state["tries"] = tries
        state["launch"] = secrets.token_hex(4)
        _write(_file(project, "state.json"), {**state, "at": time.time()})
        try:
            _spawn(project, python, state)
        except OSError as error:
            why = f"The process that makes the reel did not start: {error}"
            failed = {**state, "state": "failed", "error": why, "code": "error", "at": time.time()}
            _write(_file(project, "state.json"), failed)
            keep_waiting(project, add=_links(state))
            raise ProjectError(why) from error
        if fresh:
            _forget(project, call)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        now = status(project)
        if now and now["state"] not in BUSY:
            break
        time.sleep(0.2)
    return status(project) or {}


def light(file: Path) -> Path:
    """Where the copy for Telegram of a video lies when there is one."""
    return file.with_name(f"{file.stem}-telegram.mp4")


def _too_large(file: Path) -> bool:
    return file.exists() and file.stat().st_size > TELEGRAM


def _is_whole(project: Project, reel: Reel) -> bool:
    """Nothing is left to do for this edit: its base is there, what was drawn has been checked, and
    there are no faces, and no light, that could be found now and could not be then."""
    if not result_path(project, "base", reel).exists() or "drawn" not in _drawn(project, reel):
        return False
    if font_has_come(project, reel) or color.due(project, reel):
        return False
    return not (_unmeasured(project, reel) and faces.model_path(project).exists())


def _unmeasured(project: Project, reel: Reel) -> list[dict]:
    """Where faces are still to be looked for. A film that could not be read is tried again only
    with the next `prepare`: with every draft it would cost the same time for nothing."""
    used = {item["src"] for item in reel.data["clips"] + reel.data["inserts"]}
    new = [source for source in faces.unseen(project) if source["id"] in used]
    return [source for source in new if not faces.failed(project, source)]


def found(
    project: Project, reel: Reel, look: Look | None = None, written: list[dict] | None = None
) -> dict:
    """What the checks say about this very edit, and its cover, once it has been drawn.

    What was drawn is known since then; `written`, what is wrong with the words, depends on the
    instruction and the rules of the brand too and is asked anew."""
    from . import checks

    out: dict = {}
    written = checks.written(project, reel, look) if written is None else written
    old = font_has_come(project, reel, look)
    out["findings"] = [*written, *([] if old else _drawn(project, reel, look).get("drawn", []))]
    cover = result_path(project, "cover", reel, look)
    if cover.exists():
        out["cover"] = str(cover)
    return out


def waiting(project: Project) -> list[str]:
    """Files and links the person has sent and nobody could take yet, in the order they came."""
    return (_read(_file(project, "waiting.json")) or {"files": []})["files"]


def put_off(project: Project) -> list[str]:
    """Links whose download the person has stopped: kept, and brought only when they ask."""
    return (_read(_file(project, "waiting.json")) or {}).get("stopped", [])


def keep_waiting(
    project: Project,
    add: Iterable[str] = (),
    drop: Iterable[str] = (),
    stopped: Iterable[str] = (),
) -> None:
    """Add files and links to those that wait, or let go of those that have got their answer."""
    # A messenger brings files in separate messages, and the calls may overlap.
    with hold(_file(project, "waiting.lock"), wait=10):
        before = {"files": waiting(project), "stopped": put_off(project)}
        add, gone, stopped = list(add), set(drop), list(stopped)
        files = [name for name in dict.fromkeys([*before["files"], *add]) if name not in gone]
        aside = dict.fromkeys([*before["stopped"], *stopped])
        aside = [name for name in aside if name not in gone.union(add)]
        now = {"files": files, "stopped": aside}
        if now != before:
            _write(_file(project, "waiting.json"), now)


def _links(state: dict) -> list[str]:
    """What a download has still to bring: the worker takes the finished ones off the list."""
    return [found["link"] for found in state["options"].get("links", [])]


# The agent names once what did not come by its link, and the next work takes the place of the
# download. For the Studio it is kept until the same link gives its file or the person closes it.


def lost(project: Project) -> list[dict]:
    """Files that did not come by their links, {id, name, code}, the first one first."""
    return (_read(_file(project, "lost.json")) or {"files": []})["files"]


def lose(project: Project, link: str, name: str, code: str) -> None:
    row = {"id": _of_link(link), "name": fetch.shown(name), "code": code}
    with hold(_file(project, "waiting.lock"), wait=10):
        rest = [old for old in lost(project) if old["id"] != row["id"]]
        _write(_file(project, "lost.json"), {"files": [*rest, row]})


def found_again(project: Project, lost_id: str) -> None:
    """It has come after all, or nobody waits for it any more."""
    with hold(_file(project, "waiting.lock"), wait=10):
        before = lost(project)
        now = [old for old in before if old["id"] != lost_id]
        if now != before:
            _write(_file(project, "lost.json"), {"files": now})


def _of_link(link: str) -> str:
    return hashlib.sha256(link.encode()).hexdigest()[:16]


# What was asked for while another work was going on. It does not start by itself: only the agent
# knows whether the person still wants it. But it is named until it is done or stopped.


def asked(project: Project) -> list[dict]:
    """The calls of reelsmaker_make that could not start, in the order they came."""
    return (_read(_file(project, "asked.json")) or {"calls": []})["calls"]


def ask_later(project: Project, call: dict) -> None:
    """`call` is {"what": ...} with the other arguments that were given."""
    videos = ("draft", "final")

    def replaced(old: dict) -> bool:  # of two wishes about the video the last one counts
        return _same(old, call) or (old["what"] in videos and call["what"] in videos)

    with hold(_file(project, "waiting.lock"), wait=10):
        rest = [old for old in asked(project) if not replaced(old)]
        _write(_file(project, "asked.json"), {"calls": [*rest, call]})


def _same(one: dict, other: dict) -> bool:
    return all(one.get(name) == other.get(name) for name in ("what", "font", "source"))


def _forget(project: Project, call: dict, exactly: bool = False) -> None:
    """It has been answered. A draft that goes first does not take the place of a final, and a
    refusal is an answer to that very call, `exactly`, and to no other about the same file."""
    given = {name: value for name, value in call.items() if value}
    with hold(_file(project, "waiting.lock"), wait=10):
        before = asked(project)
        now = [old for old in before if not (old == given if exactly else _same(old, call))]
        if call["what"] == "final":
            now = [old for old in now if old["what"] != "draft"]
        if now != before:
            _write(_file(project, "asked.json"), {"calls": now})


def shows_now(project: Project, work: dict) -> bool:
    """Whether a video that is being made shows the edit as it is now."""
    rev = project.load().rev
    # After a recovery there may be no such revision any more.
    return work["rev"] <= rev and project.origin(work["rev"]) == project.origin(rev)


def is_that(project: Project, work: dict, kind: str, options: dict) -> bool:
    """Whether the work that is going on is the very one that is asked for."""
    if work.get("kind") != kind:
        return False
    if kind in ("draft", "final"):
        return shows_now(project, work)
    has = work["options"]
    if options.get("source") != has.get("source"):  # none is all of them
        return False
    told = {name: options.get(name) for name in ("font", "lang", "model", "download", "anyway")}
    return all(has.get(name) == value for name, value in told.items() if value)


def names(project: Project) -> dict[str, list[str]]:
    """The sources as the person calls them: names of the files by their sha256. In a project a
    file is named by its content, and one file may have been sent under two names."""
    return _read(_file(project, "names.json")) or {}


def add_name(project: Project, source: dict, name: str) -> None:
    name = " ".join(name.split())[:200]
    with hold(_file(project, "names.lock"), wait=10):
        known = names(project)
        same = known.setdefault(source["sha256"], [])
        if name not in same:
            same.append(name)
            _write(_file(project, "names.json"), known)


def go_on(project: Project, python: str = sys.executable) -> dict:
    """Start the work that was cut off once more, with what it was asked for."""
    state = status(project)
    if state is None or state["state"] != "cut_off":
        return state or {}
    tries = state.get("tries", 1) + 1
    if tries > TRIES:
        why = "Most likely the machine has too little free memory: close other programs and try "
        why += "again."
        log = _file(project, "worker.log")
        if log.exists() and log.stat().st_mtime >= state["at"]:
            # Its last words may be the reason, and may be a warning that means nothing.
            said = log.read_text(encoding="utf-8", errors="replace").strip()[-300:]
            why = f"The last it said: {said}\nIf that tells nothing: {why}" if said else why
        error = f"The work was cut off {TRIES} times in a row. {why}"
        return {**state, "state": "failed", "error": error}
    again = {"tries": tries, "rev": state["rev"], **state["options"]}
    return start(project, state["kind"], python, **again)


class Told(ProjectError):
    """A refusal that came from the other process, with the code it had there."""

    def __init__(self, text: str, code: str):
        super().__init__(text)
        self.code = code


def _environment(python: str) -> dict:
    """Our package on the path. Another Python than that of Hermes must not see its packages."""
    path = [str(Path(__file__).resolve().parent.parent)]
    if python == sys.executable and os.environ.get("PYTHONPATH"):
        path.append(os.environ["PYTHONPATH"])
    return {**os.environ, "PYTHONPATH": os.pathsep.join(path), "PYTHONUTF8": "1"}


def helper(python: str, *arguments: object, limit: float = 390, say: Any = None) -> Any:
    """Run a command of `__main__` and return its answer. Hermes gives a tool 420 s.

    With `say` it is a part of a work that the person may stop."""
    command = [python, "-P", "-m", "reelsmaker", *map(str, arguments)]
    try:
        if say:
            done = environment.watched(command, say, limit, _environment(python))
        else:
            done = subprocess.run(
                command,
                env=_environment(python),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=limit,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
    except subprocess.TimeoutExpired:
        raise ProjectError(f"It took more than {limit:.0f} s and was given up.") from None
    except OSError as error:
        raise ProjectError(f"The media process did not start: {error}") from error
    if done.returncode:
        reason = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no reason"]
        raise ProjectError(f"The media process broke (code {done.returncode}): {reason[0][:300]}")
    said = json.loads(done.stdout.splitlines()[-1])
    if "error" in said:
        raise Told(said["error"], said["code"])
    return said["answer"]


def _spawn(project: Project, python: str, state: dict) -> None:
    # -P: not a package of the same name from the folder Hermes happened to be started in.
    command = [python, "-P", "-m", "reelsmaker", "work", str(project.folder), state["launch"]]
    settings = _environment(python)
    if state["kind"] not in (*BARE, "fetch") and not state["options"].get("download"):
        settings["HF_HUB_OFFLINE"] = "1"  # nothing under us may go to the network by itself
    apart: dict = {"start_new_session": True}
    if os.name == "nt":
        apart_flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        apart = {"creationflags": apart_flags}
    else:  # on a server the agent itself goes first
        command = ["nice", "-n", "15", *command]
    with open(_file(project, "worker.log"), "ab") as log:
        subprocess.Popen(
            command,
            env=settings,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            **apart,
        )


def stop(project: Project, wait: float = 10.0, launch: str = "") -> dict | None:
    """Ask the worker to stop. It does so by itself, so that no half of its work is left open.
    What was to come after it is not wanted either. `launch` names the work that the person has
    seen: another one may have begun meanwhile."""
    # Nothing begins between the look and the stop.
    with hold(_file(project, "start.lock"), wait=10):
        state = status(project)
        if launch and state and state.get("launch") != launch:
            raise Told("That work has ended, and another one has begun since.", "not_that")
        with hold(_file(project, "waiting.lock"), wait=10):
            if asked(project):
                _write(_file(project, "asked.json"), {"calls": []})
        if state is None or state["state"] not in (*BUSY, "cut_off"):
            return state
        _file(project, "stop").touch()
    end = time.monotonic() + wait
    while time.monotonic() < end and (status(project) or {}).get("state") in BUSY:
        time.sleep(0.1)
    state = status(project)
    if state["state"] == "stopped":  # the worker does it too, but it may have died meanwhile
        keep_waiting(project, stopped=_links(state))
    return state


# --- the worker -------------------------------------------------------------------------------


def work(folder: Path, launch: str) -> None:
    """What the worker process does: the work named in the state file of the project.

    `launch` says which start this worker belongs to. One that took too long to appear finds
    another in the file, and that work is not its own.
    """
    project = Project.open(folder.parent, folder.name)
    with hold(_file(project, "worker.lock"), wait=30) as mine:  # the last one may be ending
        if not mine:
            return
        state = _read(_file(project, "state.json")) or {}
        if state.get("state") not in BUSY or state.get("launch") != launch:
            return
        reporter = _Reporter(project, state)
        try:
            while True:
                # One heavy work on the machine at a time: two would run out of memory together.
                # A download takes no memory and may last for an hour: nobody waits for it.
                turn = hold(folder.parent / "heavy.lock", wait=1)
                with contextlib.nullcontext(True) if state["kind"] == "fetch" else turn as free:
                    if free:
                        reporter(state="run", percent=0)
                        make = {"setup": _setup, "font": _font, "fetch": _fetch}
                        make["prepare"] = _prepare
                        done = make.get(state["kind"], _render)(project, state, reporter)
                        break
                reporter(state="wait")
            reporter.last(state="done", percent=100, **done)
        except Stopped:
            keep_waiting(project, stopped=_links(state))
            refused = state["options"].get("refused")
            reporter.last(state="stopped", **({"refused": refused} if refused else {}))
        except Exception as error:  # whatever it was, the person has to hear about it
            code = getattr(error, "code", "error")
            reporter.last(state="failed", error=str(error)[:800] or repr(error), code=code)
            if not isinstance(error, ProjectError):
                raise


class _Reporter:
    """Writes the progress, at most once a second, and carries the request to stop."""

    def __init__(self, project: Project, state: dict):
        self.project = project
        self.state = {**state, "pid": os.getpid()}
        self.written = 0.0

    def __call__(self, **news: Any) -> None:
        if _file(self.project, "stop").exists():
            raise Stopped
        moved = any(self.state.get(name) != news[name] for name in news if name != "percent")
        self.state.update(news)
        if moved or time.monotonic() - self.written > 1:
            self._write()

    def last(self, **news: Any) -> None:
        self.state.pop("step", None)
        self.state.update(news)
        self._write()

    def _write(self) -> None:
        _write(_file(self.project, "state.json"), {**self.state, "at": time.time()})
        self.written = time.monotonic()


def _setup(project: Project, state: dict, say: _Reporter) -> dict:
    """The media libraries and a speech model, after the person's yes. Knows only what Python
    itself has: the libraries are what it is here to bring."""
    python = environment.install(Path(state["options"]["home"]), say)
    say(step="downloading the speech model", percent=30)
    return {"model": helper(python, "model", project.folder, limit=3 * 3600, say=say)}


def _font(project: Project, state: dict, say: _Reporter) -> dict:
    """One font, after the person's yes to it, and nothing else."""
    name = state["options"]["font"]
    whole = noto.FONTS[name].size

    def tick(have: int) -> None:
        say(percent=min(99, 100 * have // whole), step="downloading the font")

    noto.download(home_of(project), name, tick)
    return {"font": name}


def _fetch(project: Project, state: dict, say: _Reporter) -> dict:
    """Bring the files by the links, one after another, each into the project as it comes."""
    folder = project.folder / "downloads"
    links = state["options"]["links"]  # what has come leaves it: see `_links`
    total = sum(found["size"] for found in links)
    before = 0
    # Beside the links and for the same reason: another worker may have to finish this.
    taken = state["options"].setdefault("taken", [])
    refused = state["options"].setdefault("refused", [])
    while links:
        found = links[0]

        def tick(have: int, before: int = before) -> None:
            say(percent=int(100 * (before + have) / total), step="downloading")

        had = fetch.kept(found, folder)
        tick(had)
        whole = None
        try:
            whole = fetch.download(found, folder, tick)
            say(step="taking the file in")
            source = helper(sys.executable, "take", project.folder, whole, limit=1800, say=say)
            add_name(project, source, found["name"])
            taken.append(source["id"])
            found_again(project, _of_link(found["link"]))
            whole.unlink()
        except fetch.Stale as error:
            # Its address has to be checked by Hermes again, so the next call takes the link up.
            # One that goes stale at once would go round for ever.
            if fetch.kept(found, folder) > had or time.time() - found["at"] > 60:
                keep_waiting(project, add=[found["link"]])
            else:
                refused.append(f"{found['name']}: {error}")
                state["options"].setdefault("code", error.code)
                lose(project, found["link"], found["name"], error.code)
        except ProjectError as error:
            text = str(error)
            if whole:
                text = text.replace(whole.name, found["name"])
                if error.code == "bad_file":
                    whole.unlink()
            refused.append(text if found["name"] in text else f"{found['name']}: {text}")
            state["options"].setdefault("code", error.code)  # of the first one, for the screen
            lose(project, found["link"], found["name"], error.code)
        before += found["size"]
        links.pop(0)
    code = state["options"].get("code")  # none in a download begun by an older version
    return {"taken": taken, "refused": refused, **({"code": code} if code else {})}


def _render(project: Project, state: dict, say: _Reporter) -> dict:
    """The video, unless it is here already, and a copy of it that Telegram takes when asked."""
    from . import render

    reel = project.revision(state["rev"])
    file = result_path(project, state["kind"], reel)
    if file.exists() and _is_whole(project, reel):  # it was cut off at the copy
        done = {"file": str(file), "ready": [clip["id"] for clip in reel.data["clips"]]}
        done |= found(project, reel)
    else:
        done = _draw(project, reel, state["kind"], say)
        file = Path(done["file"])
    if state["options"].get("telegram") and _too_large(file) and not light(file).exists():
        say(percent=98, step="making a copy for Telegram")
        done["copied"] = render.lighten(file, light(file), TELEGRAM, project.folder / "work", say)
    return done


def _draw(project: Project, reel: Reel, kind: str, say: _Reporter) -> dict:
    from . import checks, render

    _find_faces(project, reel, say)
    color.find(project, reel, say)
    look = Look(project, reel.data.get("brand"))  # one for all: it may be changed meanwhile
    out = result_path(project, kind, reel, look)
    out.parent.mkdir(exist_ok=True)
    folder = project.folder / "work"
    folder.mkdir(exist_ok=True)
    job = render.job_of(project, reel, look)
    base = result_path(project, "base", reel, look)
    cover = result_path(project, "cover", reel, look)
    made = render.render(job, folder, out, kind, base, say, cover=cover)
    render.tidy(folder, made.pop("used"))
    texts, title = made.pop("texts"), made.pop("title")
    drawn = checks.drawn(project, reel, texts, title, look, job.get("silent", ()))
    fonts = sorted(job["stage"]["fonts"].get("more", []))  # one may have come meanwhile
    _write(base.with_suffix(".json"), {"drawn": drawn, "fonts": fonts})
    # The base before this one stays: the Studio shows what was and what has become of it.
    bases = [file for file in out.parent.glob(f"{project.id}-base-*.mp4") if file != base]
    for old in sorted(bases, key=lambda file: file.stat().st_mtime)[:-1]:
        with contextlib.suppress(OSError):  # it may be playing: the next render removes it
            old.unlink()
            old.with_suffix(".json").unlink(missing_ok=True)
    return {"file": str(out), "made": made, **found(project, reel, look)}


def _find_faces(project: Project, reel: Reel, say: _Reporter) -> None:
    """A file may have come after the speech was heard. Without the model the reel is made all the
    same, and the checks say that nobody has looked."""
    new = _unmeasured(project, reel)
    with contextlib.suppress(faces.NoFaceModel):
        faces.find(project, new, lambda share: say(percent=0, step="finding faces"))


def _prepare(project: Project, state: dict, say: _Reporter) -> dict:
    """Turn the speech of every new video into words."""
    from . import speech
    from .media import BadFile, probe

    options = state["options"]
    home = project.folder.parent.parent
    # Another worker may have to finish this. Asked anew, it would take files nobody has meant: when
    # the new ones have their words, a named language corrects the old ones, or refuses to.
    try:
        waiting = to_hear(project, options)
    except CannotHear:
        if "meant" not in options:
            raise
        waiting = []
    meant = options.setdefault("meant", [source["id"] for source in waiting])
    waiting = [source for source in waiting if source["id"] in meant]
    seconds = sum(source["frames"] for source in waiting) / FPS
    heard, refused = [], []
    for number, source in enumerate(waiting):

        def part(share: float, step: str = "listening", number: int = number) -> None:
            say(percent=int(100 * (number + share) / len(waiting)), step=step)

        part(0)
        note: dict = {"words": 0, "speech": [], "unheard": [], "unsure": [], "other": []}
        note["sha256"] = source["sha256"]
        words: list = []
        path = project.folder / source["file"]
        who = " / ".join(names(project).get(source["sha256"], [])) or source["id"]
        try:
            sound = speech.sound_of(path) if probe(path).sound else []
        except (speech.NoSound, BadFile) as error:  # the others are still wanted
            refused.append(str(error).replace(path.name, who))
            if "transcript" not in source:
                _write(_analysis_path(project, source["id"]), {**note, "unreadable": True})
            continue
        talk = speech.stretches(sound) if len(sound) else []
        if talk:
            # The note as it lies there: after a break it may be of a hearing that was not finished.
            own = _read(_analysis_path(project, source["id"])) if "transcript" in source else None
            own = own if own and own.get("sha256") == source["sha256"] else project.load().data
            lang = options.get("lang") or own.get("lang")
            model, lang = _model(options, lang, sound, home, say)
            checker = _checker(options, seconds, home) if model == tinyasr.NAME else None
            words, lang = speech.hear(sound, talk, model, lang, home, _hint(project), checker, part)
            note |= {
                "model": model,
                "checked_by": checker,
                "lang": lang,
                "words": len(words),
                "speech": talk,
                "unheard": speech.unowned(talk, words),
                "unsure": [
                    [f"w{i}", round(word.sure, 2)]
                    for i, word in enumerate(words, 1)
                    if word.sure < speech.DOUBT
                ],
                # What the second model has there: the first word, how many, its text.
                "other": [
                    [f"w{i}", word.run, word.other] for i, word in enumerate(words, 1) if word.other
                ],
            }
        if not words and "transcript" in source:
            refused.append(f"{who}: not a word was recognised this time, the words before it stay")
            continue
        known = analysis(project, source["id"])
        if words:
            cuts = speech.edges(words, talk, speech.loudness(sound), source["frames"])
            transcript = project.write_transcript(
                (word.text, word.start, word.end, *cut)
                for word, cut in zip(words, cuts, strict=True)
            )
            note["transcript"] = transcript
        # Before the reel has the words: without the doubtful ones they would look certain.
        _write(_analysis_path(project, source["id"]), note)
        if words:
            fields = {"src": source["id"], "transcript": transcript}
            try:
                edit_now(project, "agent", [{"op": "set_transcript", **fields}])
            except EditRefused as error:  # the file was cut while it was heard again
                if known:
                    _write(_analysis_path(project, source["id"]), known)
                refused.append(f"{who}: {error}")
                continue
            now = project.load()
            wrong = "transcript" in source and not _cut_from(now)
            if wrong:  # was it heard in the language of the reel by mistake, or are there two?
                heard_in = [analysis(project, name) or {} for name in now.sources]
                wrong = now.data.get("lang") not in [each.get("lang") for each in heard_in]
            if "lang" not in now.data or wrong:
                edit_now(project, "agent", [{"op": "set", "lang": lang}])
            heard.append(source["id"])
    done = {"heard": heard, "files": len(waiting), "faces": True}
    if refused:
        done["refused"] = refused
    try:
        new = faces.unseen(project)
        faces.find(project, new, lambda share: say(percent=int(100 * share), step="finding faces"))
    except faces.NoFaceModel:
        done["faces"] = False
    return done


def unheard(project: Project, again: bool = False) -> list[dict]:
    """The videos nobody has listened to yet; with `again` also those where somebody speaks and
    not a word was recognised, and those whose sound could not be read."""
    out = []
    for source in project.load().data["sources"]:
        if source["kind"] == "video" and "transcript" not in source:
            known = analysis(project, source["id"])
            # With words but without a transcript: it was cut off between the two, listen again.
            more = known and (known["speech"] or known.get("unreadable"))
            if known is None or known["words"] or (again and more):
                out.append(source)
    return out


def _cut_from(reel: Reel) -> set[str]:
    """The sources whose words are the addresses of clips and of cut pieces."""
    return {clip["src"] for clip in reel.order if "from" in clip}


def to_hear(project: Project, options: dict) -> list[dict]:
    """The videos a `prepare` with these options has to listen to.

    A language or a model that the person has named is for the files that have no words yet. When
    there are none, it corrects those heard in another way, as long as nothing is cut from them."""
    lang, model, only = (options.get(name) for name in ("lang", "model", "source"))
    reel = project.load()
    if only and only not in reel.sources:
        raise CannotHear(f"There is no source {only}.")

    def named(sources: list[dict]) -> list[dict]:
        return [source for source in sources if only in (None, "", source["id"])]

    waiting = named(unheard(project, again=bool(lang or model)))
    if waiting or not (lang or model):
        return waiting
    otherwise = []
    for source in named(reel.data["sources"]):
        known = analysis(project, source["id"]) or {}
        spoken = str(known.get("lang")).lower().partition("-")[0]
        other = lang and lang.lower().partition("-")[0] != spoken
        if "transcript" in source and (other or (model and model != known.get("model"))):
            otherwise.append(source["id"])
    free = [name for name in otherwise if name not in _cut_from(reel)]
    if otherwise and not free:
        raise CannotHear(
            f"{', '.join(otherwise)} cannot be heard anew: the reel is cut from its words, and "
            "another hearing has other words. Tell the person and let them choose: a new reel "
            "(reelsmaker_open with new=true and the same file, then prepare with this `lang`), or "
            "`undo` with `to` the revision before the first clip, which takes the whole cut back."
        )
    return [reel.sources[name] for name in free]


def _free_memory() -> int:
    """MB that a new program can have without pushing others out."""
    import psutil

    return psutil.virtual_memory().available >> 20


def _enough_memory(name: str, lang: str | None, have: list[str], options: dict) -> None:
    """A model that does not fit makes the machine swap: a browser tab died of it here. A smaller
    model hears worse, so it is offered and never taken unasked."""
    from . import speech

    free, takes = _free_memory(), speech.TAKES[name]
    if options.get("anyway") or free >= takes:
        return
    ways = ["close other programs, a browser first, and call again"]
    if name != tinyasr.NAME and lang in tinyasr.LANGUAGES:
        ways.append(f"model={tinyasr.NAME}: takes {speech.TAKES[tinyasr.NAME]} MB")
    for other in speech.WHISPER:
        if speech.TAKES[other] < takes and (other in have or not have):
            here = "it is here" if other in have else "it has to be downloaded"
            ways.append(f"model={other}: {here}, takes {speech.TAKES[other]} MB, hears worse")
    ways.append("anyway=true: slower, other programs may close")
    raise speech.LittleMemory(
        f"{free} MB of memory are free, and the speech model {name} takes {takes} MB. Tell the "
        f"person and let them choose: {'; '.join(ways)}."
    )


def _model(
    options: dict, lang: str | None, sound: Any, home: Path, say: _Reporter
) -> tuple[str, str | None]:
    """The model for this speech and its language: TinyASR for the two it knows, Whisper for the
    rest, or the one the person has named. Whisper finds out the language by itself (None), for
    TinyASR it is found out here, and "" means that it could not be."""
    from . import speech

    have = speech.installed(home)
    named = options.get("model")
    if named is not None and named not in speech.MODELS:
        raise speech.NoModel(f"There is no speech model {named}: use {', '.join(speech.MODELS)}.")
    lang = lang and lang.lower()
    if lang and lang.partition("-")[0] in tinyasr.LANGUAGES:  # "ru-RU"
        lang = lang.partition("-")[0]

    name, sounds = named or tinyasr.NAME, None
    if name == tinyasr.NAME and not lang:
        _bring(name, have, options, home, say)
        lang = sounds = speech.language_of(sound, home)
    if name == tinyasr.NAME and lang and lang not in tinyasr.LANGUAGES:
        if named:
            raise speech.NoModel(
                f"TinyASR hears Russian and English, and the language here is {lang}. If it is "
                "wrong, call again with lang; otherwise without model."
            )
        whisper = [each for each in have if each in speech.WHISPER]
        name = whisper[0] if whisper else next(iter(speech.WHISPER))
    # Whisper hears more of the speech than its first half a minute, so it is asked anew.
    _bring(name, have, options, home, say, sounds)
    _enough_memory(name, lang, speech.installed(home), options)
    return name, None if sounds and name in speech.WHISPER else lang


def _bring(
    name: str,
    have: list[str],
    options: dict,
    home: Path,
    say: _Reporter,
    sounds: str | None = None,
) -> None:
    """The model from the network, when it is not here and the person has agreed to that very one.
    `sounds` is the language it is needed for, when nobody but the machine has named it."""
    from . import speech

    if name in have:
        return
    if name in speech.WHISPER:
        size, place = f"{speech.WHISPER[name] / 1000:.1f} GB", "huggingface.co"
    else:
        size, place = f"{tinyasr.MEGABYTES} MB", "raw.githubusercontent.com"
    # One yes is for one model: that to 40 MB is no yes to the gigabytes after it.
    if not options.get("download") or name not in (tinyasr.NAME, options.get("model")):
        why, call = "", "" if name == tinyasr.NAME else f"model={name} and "
        if name == tinyasr.NAME:
            why = "It hears Russian and English. For another language call with lang. "
            why += f"Without a download: model={have[0]}, it is here. " if have else ""
        elif sounds:
            why = (
                f"The speech sounds like {sounds!r}, but a few seconds are often taken for "
                "another language. If you know that it is Russian or English, call again with "
                "lang=ru or lang=en: nothing more is needed. "
            )
        raise speech.NoModel(
            f"The speech model {name} is not on this machine. {why}It has to be downloaded once "
            f"from {place}, {size}. Ask the person; after a yes call again with {call}"
            "download=true."
        )
    say(step="downloading the speech model")
    whole = speech.MODELS[name] * 10**6
    speech.download(name, home, lambda have: say(percent=min(99, 100 * have // whole)))
    have.append(name)


def _hint(project: Project) -> str:
    """The names that may be said: of the brand, and those in the instruction. Only names, because
    TinyASR takes some thirty words of a hint, and rare ones of a long text would push them out."""
    reel = project.load().data
    brand = Look(project, reel.get("brand")).data["name"]
    return ", ".join(filter(None, [brand, *spelling.mentioned(reel["brief"]["text"])]))


def _checker(options: dict, seconds: float, home: Path) -> str | None:
    """A Whisper to hear after TinyASR: the best that is here and fits into memory now. The large
    one finds as many mistakes as the small one and calls a right word doubtful three times less.

    It takes about as long as the recordings last, so only short ones get it, and none when the
    person has named TinyASR; then TinyASR hears a second time itself."""
    from . import speech

    if seconds > speech.CHECKED or options.get("model"):
        return None
    free = _free_memory()
    here = [name for name in speech.installed(home) if name in speech.WHISPER]
    return next((name for name in here if speech.TAKES[name] <= free), None)


def _analysis_path(project: Project, source_id: str) -> Path:
    folder = project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    return folder / f"{source_id}.json"


def analysis(project: Project, source_id: str) -> dict | None:
    """What was learned about the speech of a source, besides the words themselves."""
    note = _read(_analysis_path(project, source_id))
    film = project.load().sources.get(source_id)
    # After a recovery the same name may belong to another film, and after a work that was cut off
    # the reel may still have the words of the hearing before.
    if not (note and film and note.get("sha256") == film["sha256"]):
        return None
    words = film.get("transcript")
    return note if words is None or note.get("transcript", words) == words else None


def wordless_talk(project: Project, reel: Reel, clip: dict) -> list[tuple[int, int]]:
    """Where somebody speaks in a clip that was not chosen by its words, in frames from its
    beginning; [] when it is too little to measure."""
    if "from" in clip:
        return []
    first, last = reel.span(clip)
    note = analysis(project, clip["src"]) or {}
    spans = [(round(a * FPS) - first, round(b * FPS) - first) for a, b in note.get("speech", [])]
    spans = [(max(0, a), min(last - first, b)) for a, b in spans]
    spans = [span for span in spans if span[1] > span[0]]
    enough = sum(b - a for a, b in spans) >= LOCAL_MIN * FPS
    return spans if enough else []


def heard_otherwise(project: Project, reel: Reel, source_id: str) -> list[dict]:
    """Where a second model has heard something else: {words, heard, other}, for a person or an
    agent to choose. What is written by hand or known as a name goes before it and is not told."""
    source = reel.sources[source_id]
    rows = (analysis(project, source_id) or {}).get("other", [])
    if not rows or "transcript" not in source:  # it is written a moment after them
        return []
    said = project.transcript(source["transcript"])
    own = {clip["id"] for clip in reel.order if clip["src"] == source_id}
    edits = [fix for fix in reel.data["captions"]["edits"] if fix["clip"] in own]
    settled = {word for fix in edits for word in fix["words"]}
    for name, run in names_in(project, reel.data, said.words):
        if name.sure:
            settled |= {word.id for word in run}
    out = []
    for first, count, text in rows:
        at = said.index[first]
        run = said.words[at : at + count]
        heard = letters.joined(word.text for word in run)
        other = with_names(project, reel.data, text)
        if other != heard and settled.isdisjoint(word.id for word in run):
            out.append({"words": [word.id for word in run], "heard": heard, "other": other})
    return out


def is_current(project: Project, state: dict) -> bool:
    """Whether the edit is still the one this result shows."""
    file = Path(state["file"])
    return file.exists() and file == result_path(project, state["kind"], project.load())
