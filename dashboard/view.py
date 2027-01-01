"""A project as the Studio shows it: one answer with everything on the screen, in frames.

The Studio keeps no description of the edit. It draws this answer and sends edits of `ops.py` back.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from ..reelsmaker import letters, ops
from ..reelsmaker.project import Project, Reel, Word
from ..reelsmaker.schema import parts_of
from .engine import BUSY, Engine

TITLE = 40  # letters of a name made from the first words
LONGEST = 20 * 60 * 30  # frames of a reel still compared picture by picture with its last version


def describe(project: Project, engine: Engine, seen: dict) -> dict:
    """`seen` keeps the part that only an edit changes, for the questions asked every second."""
    work = engine.status(project)
    reel = project.load()
    # What the recogniser doubted is written next to the project a moment after its words.
    heard = sum(path.stat().st_mtime_ns for path in (project.folder / "analysis").glob("*.json"))
    # Not the number alone: after a recovery it may stand for another edit.
    written = f"{(project.folder / 'reel.json').stat().st_mtime_ns}.{heard}"
    written += f".{engine.brand(project, reel)}"
    key = (str(project.folder), reel.rev, written)
    still = seen.get(key)
    if still is None:
        still = _still_part(project, reel, engine)
        if len(seen) > 100:  # the list of reels alone asks for thirty
            seen.clear()
        seen[key] = still
    out = {**still, "written": written}
    # A file gets its name a moment after it is in the project, and that makes no revision.
    names = engine.names(project, reel)
    out["sources"] = [{**row, "names": names.get(row["id"], [])} for row in still["sources"]]
    out["lost"] = engine.lost(project)
    made = _Made(project, reel, work, engine)
    out["video"] = _video(project, reel.rev, made.edit, made.bases, engine)
    if made.new_font:  # Nothing was edited: the Studio says so.
        out["video"] |= {"current": False, "font": True}
    out["final"] = _video(project, reel.rev, made.edit, made.finals, engine)
    out["work"] = _work(work)
    found = engine.found(project, reel, still["findings"])
    out["findings"] = found["findings"]
    cover = found.get("cover")
    out["cover"] = {"rev": reel.rev, "size": Path(cover).stat().st_size} if cover else None
    out["phase"] = made.phase
    return out


def chat(project: Project, sessions: Any) -> str:
    """The chat of Hermes Desktop where this reel was talked about last, "" when there is none."""
    try:
        known = (project.folder / "chat").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""
    try:
        # Hermes moves a long chat to a new number, and knows nothing of one that was deleted.
        return (sessions.lineage(known) or ("",))[-1]
    except (AttributeError, RuntimeError):  # Hermes 1.1.0 does not show its chats, or cannot now
        return known


def in_short(project: Project, engine: Engine) -> dict:
    """A reel as a row of the list. Nothing here goes through what is said in it: thirty reels are
    asked for at once, and the Studio waits for the answer."""
    work = engine.status(project)
    reel = project.load()
    for source in reel.sources:  # one that cannot be opened is not offered as a good one
        engine.heard(project, source)
    made = _Made(project, reel, work, engine)
    return {"title": title(reel), "phase": made.phase, "rev": reel.rev}


class _Made:
    """What has been made of this edit, and the state of the reel that follows from it."""

    def __init__(self, project: Project, reel: Reel, work: dict | None, engine: Engine):
        self.edit = project.origin(reel.rev)
        self.bases, self.finals = engine.videos(project, "base"), engine.videos(project, "final")
        # A final has another name with another font, a base has not.
        self.new_font = self.edit in self.bases and engine.font_has_come(project, reel)
        # Its own video is there a moment before the work ends: not yet an update of a draft.
        again = bool(self.bases)
        if work and work["state"] in BUSY and work.get("rev", reel.rev + 1) <= reel.rev:
            again = any(number != project.origin(work["rev"]) for number in self.bases)
        self.phase = self._phase(reel, work, again)

    def _phase(self, reel: Reel, work: dict | None, again: bool) -> str:
        state = work["state"] if work else ""
        if state in BUSY:
            if work["kind"] in ("setup", "font"):
                return "setup"
            if work["kind"] == "fetch":
                return "fetch"
            if work["kind"] == "prepare":
                return "transcribe"
            return "render" if work["kind"] == "final" or again else "work"
        broken = state in ("failed", "cut_off")
        if not reel.data["sources"]:  # the first thing that can go wrong is the setup or the link
            first = broken and work["kind"] in ("setup", "fetch")
            return "error" if first or _nothing_came(work) else "empty"
        if broken:
            return "error"
        if self.edit in self.finals:
            return "final"
        if not reel.data["clips"] or not self.bases:
            return "waiting"
        return "draft" if self.edit in self.bases and not self.new_font else "stale"


def _nothing_came(work: dict | None) -> bool:
    """A download that ends without its files has done its work: the links were bad, not the job."""
    return bool(work and work["kind"] == "fetch" and work.get("refused"))


def _work(work: dict | None) -> dict | None:
    if work is None:
        return None
    names = ("kind", "state", "step", "percent", "ready", "error", "code", "launch")
    out = {name: work[name] for name in names if name in work}
    if _nothing_came(work):
        out.setdefault("error", " ".join(work["refused"]))
    return out


def _video(project: Project, rev: int, edit: int, files: dict, engine: Engine) -> dict | None:
    if not files:
        return None
    shown = edit if edit in files else max(files)
    reel = project.revision(shown)
    current = shown == edit
    return {
        "file": shown,
        "rev": rev if current else shown,  # after an undo the old file shows the new revision
        "current": current,
        "size": files[shown].stat().st_size,
        "footage": reel.footage,
        "length": reel.length,
        "pieces": _pieces(project, reel, engine),
        "shades": {
            row["id"]: row["shade"]
            for row in _over(project, reel, "inserts", reel.layout(), engine)
        },
    }


def _pieces(project: Project, reel: Reel, engine: Engine) -> list[dict]:
    out = []
    for clip in reel.data["clips"]:
        first, last = reel.span(clip)
        piece = {"clip": clip["id"], "at": reel.starts[clip["id"]], "n": last - first}
        piece |= {"src": clip["src"], "kind": reel.sources[clip["src"]]["kind"], "first": first}
        piece["aim"] = engine.aim(project, reel, clip, first, last)
        piece["shade"] = engine.shade(project, reel, clip, first, last)
        out.append({**piece, "fit": clip.get("fit", "cover")})
    return out


# --- what only an edit changes ----------------------------------------------------------------


def _still_part(project: Project, reel: Reel, engine: Engine) -> dict:
    layout = reel.layout()
    changed = _last_change(project, reel, engine)
    return {
        "id": project.id,
        "rev": reel.rev,
        "title": title(reel),
        "length": reel.length,
        "footage": reel.footage,
        "clips": _clips(project, reel, engine),
        "cuts": _cuts(reel),
        "scenes": _over(project, reel, "scenes", layout, engine),
        "inserts": _over(project, reel, "inserts", layout, engine),
        "music": _music(reel, engine),
        "color": reel.data.get("color", {}),
        "captions": reel.data["captions"].get("style") != "none",
        "findings": engine.written(project, reel),
        "brief": _brief(reel, layout),
        "sources": _sources(project, reel, engine),
        "stage": engine.stage(project, reel),
        "last": changed,
        "history": _history(project, reel.rev),
        "can_undo": project.origin(reel.rev) > 1,
    }


def title(reel: Reel) -> str:
    """The project has no name of its own: the hook, the first words or the instruction."""
    for scene in reel.data["scenes"]:
        if scene["type"] == "hook" and (text := _text_of(scene)):
            return _short(text)
    for clip in reel.data["clips"]:
        if "from" in clip:
            return _short(reel.words_of(clip).text(*reel.units(clip)))
    return _short(reel.data["brief"]["text"])


def _short(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= TITLE:
        return text
    return text[: TITLE + 1].rsplit(" ", 1)[0][:TITLE].rstrip(" ,.:;–—-") + "…"


def _text_of(scene: dict) -> str:
    text = scene["props"].get("text") or scene["props"].get("title") or ""
    return text if isinstance(text, str) else ""


def _clips(project: Project, reel: Reel, engine: Engine) -> list[dict]:
    doubts = {source: engine.doubts(project, source) for source in reel.sources}
    others = {source: engine.otherwise(project, reel, source) for source in reel.sources}
    out = []
    for piece, clip in zip(_pieces(project, reel, engine), reel.data["clips"], strict=True):
        row = {**piece, "trim": clip["trim"], "color": clip.get("color", {})}
        # None: a photo stays for as long as one likes
        row["limit"] = reel.sources[clip["src"]].get("frames")
        maybe = engine.maybe(project, reel, clip)
        row["words"] = _words(reel, clip, piece["at"], doubts[clip["src"]], maybe)
        shown = {word["id"]: word for word in row["words"]}
        for other in others[clip["src"]]:
            if all(word in shown for word in other["words"]):  # not where the clip begins inside it
                for word in other["words"]:
                    shown[word]["other"] = other
        out.append(row)
    return out


def _words(
    reel: Reel, clip: dict, at: int, doubts: Iterable[str] = (), maybe: dict[str, str] | None = None
) -> list[dict]:
    """The words as the captions show them; a fix that covers several is one entry."""
    if "from" not in clip:
        return []
    lo, hi = reel.units(clip)
    words = reel.words_of(clip).words[lo:hi]
    first, last = reel.span(clip)
    edits = reel.data["captions"]["edits"]
    fixes = {fix["words"][0]: fix for fix in edits if fix["clip"] == clip["id"]}

    def when(frame: int) -> int:
        return at + min(max(frame, first), last) - first

    out, i, before = [], 0, ""
    while i < len(words):
        fix = fixes.get(words[i].id)
        run: list[Word] = words[i : i + (len(fix["words"]) if fix else 1)]
        i += len(run)
        row = {"id": run[0].id, "to": run[-1].id, "text": fix["text"] if fix else run[0].text}
        row |= {"start": when(run[0].shown[0]), "end": when(run[-1].shown[1])}
        if fix:
            row["fixed"] = True
            heard = letters.joined(word.text for word in run)
            row["words"] = fix["words"]  # the next fix is of them all
            if heard != fix["text"]:
                row["heard"] = heard
        if letters.together(before, row["text"]):  # nobody writes a space here
            row["glue"] = True
        before = row["text"] or before
        # The lists change how a name is written and know nothing of how well it was heard.
        if (not fix or fix.get("auto")) and any(word.id in doubts for word in run):
            row["doubt"] = True
        if not fix and (name := (maybe or {}).get(run[0].id)):
            row |= {"doubt": True, "maybe": name}
        out.append(row)
    return out


def _cuts(reel: Reel) -> list[dict]:
    """What can be put back, each at its place in the reel: cut pieces and shortened pauses."""
    out, at, before = [], 0, None
    for item in reel.order:
        first, last = reel.span(item)
        if item["id"] in reel.on_reel:
            if before and _pause_between(reel, before, item):
                n = first - reel.span(before)[1]
                out.append({"id": f"{before['id']}+", "clip": before["id"], "at": at, "n": n})
            at += last - first
            before = item
            continue
        row = {"id": item["id"], "at": at, "n": max(0, last - first), "src": item["src"]}
        row["why"] = item.get("why", "")
        if "from" in item:
            row["text"] = reel.words_of(item).text(*reel.units(item))
        out.append(row)
        before = None
    return out


def _pause_between(reel: Reel, a: dict, b: dict) -> bool:
    if a["src"] != b["src"] or "from" not in a or "from" not in b:
        return False
    return reel.units(a)[1] == reel.units(b)[0] and reel.span(b)[0] > reel.span(a)[1]


def _over(project: Project, reel: Reel, kind: str, layout: dict, engine: Engine) -> list[dict]:
    """Scenes or inserts that are in the reel, with the phrase each one holds on to."""
    items = {item["id"]: item for item in reel.data[kind]}
    out = []
    for place in layout[kind]:
        item = items[place["id"]]
        row: dict[str, Any] = {**place}
        if kind == "scenes":
            row |= {"type": item["type"], "text": _text_of(item)}
        else:
            row |= {"src": item["src"], "in": item["in"], "fit": item.get("fit", "cover")}
            row["kind"] = reel.sources[item["src"]]["kind"]
            last = item["in"] + place["end"] - place["start"]
            row["aim"] = engine.aim(project, reel, item, item["in"], last)
            # Its film may be shorter than the phrase: where the phrase itself ends.
            row["held"] = reel.frames(item["at"])[1]
            row["shade"] = engine.shade(project, reel, item, item["in"], last)
            row["color"] = item.get("color", {})
        if isinstance(item["at"], str):
            row["fixed"] = item["at"]
        else:
            row["at"] = parts_of(item["at"])
        out.append(row)
    return out


def _music(reel: Reel, engine: Engine) -> dict | None:
    music = reel.data.get("music")
    if music is None:
        return None
    out = {"level": engine.level(reel), "at": min(music.get("at", 0), reel.length)}
    for number, source in enumerate(reel.data["sources"], 1):
        if source["file"] == music["file"]:
            out["number"] = number  # the files have no names of their own in a project
    return out


def _brief(reel: Reel, layout: dict) -> dict:
    where = {
        item["id"]: item["start"]
        for name in ("clips", "scenes", "inserts")
        for item in layout[name]
    }
    tasks = []
    for task in reel.data["brief"]["tasks"]:
        row = {
            name: task[name]
            for name in ("id", "quote", "state", "check", "why", "agreed")
            if name in task
        }
        places = [where[name] for name in task["by"] if name in where]
        if places:
            row["at"] = min(places)
        tasks.append(row)
    # Before the agent has made its list of tasks there is nothing it could have missed.
    text, places = reel.data["brief"]["text"], reel.gap_places() if tasks else []
    # The whole instruction, [words, whether they are missing] in turn: the same words may stand in
    # it twice, and the screen counts letters in another way than Python.
    pieces, at = [], 0
    for start, end in places:
        pieces += [[text[at:start], False], [text[start:end], True]]
        at = end
    pieces.append([text[at:], False])
    gaps = [text[start:end] for start, end in places]
    return {"text": text, "tasks": tasks, "gaps": gaps, "pieces": pieces}


def _sources(project: Project, reel: Reel, engine: Engine) -> list[dict]:
    out = []
    for number, source in enumerate(reel.data["sources"], 1):
        path = project.folder / source["file"]
        row = {"number": number, "id": source["id"], "kind": source["kind"]}
        row["size"] = path.stat().st_size if path.exists() else None
        if "frames" in source:
            row["frames"] = source["frames"]
        if "transcript" in source:
            words = project.transcript(source["transcript"])
            row["said"] = _short(words.text(0, min(12, len(words.words))))
        elif source["kind"] == "video" and (heard := engine.heard(project, source["id"])):
            row["heard"] = heard
        out.append(row)
    return out


# --- before and after -------------------------------------------------------------------------


def _last_change(project: Project, reel: Reel, engine: Engine) -> dict | None:
    """The last revision that changed the edit, and the first moment where it shows."""
    rev = project.last_change(reel.rev)
    if rev == 1:
        return None
    entry = project.entry(rev)
    out = {"rev": rev, "by": entry["by"], "time": entry["time"]}
    out["changes"] = _changes(project, rev, entry)
    out["notes"] = entry["result"]["notes"]
    before = project.revision(rev - 1)
    if not before.data["clips"] or not reel.data["clips"]:
        return out
    if max(before.length, reel.length) > LONGEST:
        return out
    moment = _first_difference(before, reel, lambda each: _pieces(project, each, engine))
    if moment is not None:
        out["frame"] = moment
        out["before"] = {
            "pieces": _pieces(project, before, engine),
            "inserts": _over(project, before, "inserts", before.layout(), engine),
            "length": before.length,
            "stage": engine.stage(project, before),
        }
    return out


def _history(project: Project, rev: int, most: int = 12) -> list[dict]:
    """The latest versions of the edit, the newest first; paperwork makes none."""
    out = []
    while rev > 1 and len(out) < most:
        entry = project.entry(rev)
        if entry["same_as"] == rev or entry["request"][0]["op"] == "undo":
            row = {"rev": rev, "by": entry["by"], "time": entry["time"]}
            row["changes"] = _changes(project, rev, entry)
            out.append(row)
        rev -= 1
    return out


def _changes(project: Project, rev: int, entry: dict) -> list[dict]:
    made = zip(entry["request"], entry["result"]["changes"], strict=True)
    out = [_change(*each) for each in made if each[0]["op"] not in ops.PAPERWORK]
    if any(row.get("fields", {}).get("music") for row in out):
        with contextlib.suppress(ops.ProjectError):  # an old revision may be lost
            before = project.revision(rev - 1)
            for row in out:
                if music := row.get("fields", {}).get("music"):
                    row["fields"]["music"] = _new_in(music, before)
    return out


def _new_in(music: dict, before: Reel) -> dict:
    """The agent may send the whole track again only to make it quieter."""
    had = before.data.get("music") or {}
    had = {
        **had,
        "src": next(
            (s["id"] for s in before.data["sources"] if s["file"] == had.get("file")), None
        ),
    }
    return {name: value for name, value in music.items() if name not in had or had[name] != value}


def _change(args: dict, change: dict) -> dict:
    row = {"op": args["op"]}
    for name in ("clip", "piece", "scene", "insert", "trim", "to"):
        if name in args:
            row[name] = args[name]
    if args["op"] == "undo":
        return {"op": "undo", "to": change["to"]}
    if args["op"] == "set":
        names = ("music", "color", "layout", "style", "highlight", "accent", "names", "meant")
        row["fields"] = {k: v for k, v in args.items() if k in (*names, "brand", "cover")}
    elif "color" in args and args["op"] in ("look", "change_insert"):
        row["color"] = True
    if "“" in change["text"]:  # the words that were cut, returned or shown instead
        row["said"] = change["text"].split("“", 1)[1].rsplit("”", 1)[0]
    return row


def _first_difference(
    before: Reel, after: Reel, pieces: Callable[[Reel], list[dict]]
) -> int | None:
    old, new = _frames(before, pieces(before)), _frames(after, pieces(after))
    for frame, (a, b) in enumerate(zip(old, new, strict=False)):
        if a != b:
            # A few frames further a title that slides in can be read already.
            later = min(frame + 10, len(old) - 1, len(new) - 1)
            return later if old[later] != new[later] else frame
    return None


def _frames(reel: Reel, pieces: list[dict]) -> list[tuple]:
    """What is seen in every frame: the picture under the graphics, the scenes, the caption."""
    out: list[list] = []
    everywhere = [reel.data.get(name) for name in ("layout", "brand", "accent", "color")]
    everywhere += [reel.data["captions"].get(name) for name in ("style", "highlight")]
    for piece, clip in zip(pieces, reel.data["clips"], strict=True):
        look = repr([clip.get(name) for name in ("camera", "fit", "move", "color")] + everywhere)
        out += [[piece["src"], piece["first"] + i, look] for i in range(piece["n"])]
    out += [["", 0, repr(everywhere)] for _ in range(reel.length - reel.footage)]
    layout = reel.layout()
    items = {item["id"]: item for item in reel.data["scenes"] + reel.data["inserts"]}
    for place in layout["inserts"]:
        item = items[place["id"]]
        look = repr([item.get(name) for name in ("fit", "move", "color")] + everywhere)
        for i in range(place["start"], place["end"]):
            out[i][:3] = [item["src"], item["in"] + i - place["start"], look]
    for place in layout["scenes"]:
        for i in range(place["start"], place["end"]):
            out[i].append((items[place["id"]]["type"], repr(items[place["id"]]["props"])))
    for clip in reel.data["clips"]:
        for word in _words(reel, clip, reel.starts[clip["id"]]):
            for i in range(word["start"], word["end"]):
                out[i].append(word["text"])
    return [tuple(frame) for frame in out]
