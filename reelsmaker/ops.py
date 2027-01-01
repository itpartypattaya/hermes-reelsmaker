"""Edits of a reel. The chat, the Studio and the command line all come through `edit`.

    edit(project, base_rev=12, by="agent", edits=[
        {"op": "cut", "clip": "c7", "from": "w120", "to": "w125", "why": "retake"},
        {"op": "add_scene", "type": "hook", "at": {"clip": "c1", "from": "w1", "to": "w4"},
         "props": {"text": "Three mistakes"}},
    ])

A batch is applied whole or not at all and makes one revision. The answer says what changed, what
the person has to hear in words (`notes`) and which tasks of the instruction need another look.

Nothing that stood on a cut place is deleted. A cut piece keeps its id and moves to `dropped`;
scenes, inserts and caption fixes keep pointing at it, so they leave the reel together with their
phrase and return together with it.
"""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable, Iterable
from typing import Any

from . import brand, letters, schema, spelling
from .project import FPS, Conflict, Project, ProjectError, Reel, Word
from .schema import LOOK, REEL_FIELDS, Invalid, montage, parts_of
from .spelling import Found

# Edits that leave the edit itself alone; an undo passes them by.
PAPERWORK = (
    "add_source",
    "set_transcript",
    "add_brief",
    "add_task",
    "change_task",
    "remove_task",
)
# In place of the id of a clip: the one that this very batch has added last.
NEW = "new"
# What counts as a pause and how much of it stays, in frames: 0.4 s and 0.2 s keep natural speech.
PAUSE = 12
BREATH = 6
_POINTED_AT = ("clips", "dropped", "scenes", "inserts")


class EditRefused(ProjectError):
    """The edit cannot be made as asked; the project is as it was."""

    code = "refused"


def edit(project: Project, base_rev: int, by: str, edits: list[dict]) -> dict:
    """Apply a batch of edits to revision `base_rev` and return what to tell the person."""
    try:
        request = json.loads(json.dumps(edits, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError) as error:
        raise EditRefused(f"The edits are not valid data: {error}.") from error
    if not isinstance(request, list) or not request:
        raise EditRefused("Expected a list with at least one edit.")
    for number, args in enumerate(request, 1):
        try:
            schema.obj(args, "edit")
            schema.one_of(*OPS, "undo")(args.get("op"), "op")
            check = _UNDO if args["op"] == "undo" else OPS[args["op"]][1]
            check({**args, "clip": "c0"} if args.get("clip") == NEW else args, args["op"])
        except Invalid as error:
            raise EditRefused(f"Edit {number}: {error}. Nothing was changed.") from error
    if any(args["op"] == "undo" for args in request):
        if len(request) > 1:
            raise EditRefused("An undo goes alone, not in a batch. Nothing was changed.")
        to = request[0].get("to")
        return project.commit(base_rev, by, request, lambda reel: _undo(project, reel, to))
    return project.commit(base_rev, by, request, lambda reel: _apply(project, reel, request))


def edit_now(project: Project, by: str, edits: list[dict]) -> dict:
    """Edits that hold whatever the others have changed meanwhile: a new file, its words, a
    message of the person. Repeated on the new revision instead of being refused."""
    for attempt in range(20):
        try:
            return edit(project, project.load().rev, by, edits)
        except Conflict:
            if attempt == 19:
                raise
    raise AssertionError


def _apply(project: Project, first: Reel, edits: list[dict]) -> tuple[dict, dict, None]:
    reel, changes, notes = first, [], []
    recheck: dict[str, None] = {}
    new: list[str] = []  # the clip added last in this batch and all that was divided off it
    for number, args in enumerate(edits, 1):
        draft = _Draft(reel, project)
        try:
            if args.get("clip") == NEW:
                if not new:
                    raise Invalid(f"no clip was added before {NEW!r} in this batch")
                args = _of_new(reel, new, args)
            changes.append({"op": args["op"], **OPS[args["op"]][0](draft, args)})
            after = Reel(draft.stored(), project.transcript)
            if args["op"] == "add_clip":
                new = [changes[-1]["clip"]]
            elif args["op"] == "tighten" and not {"clip", "among"} & set(args):
                parent = None  # the pieces of a clip stand right behind it
                for clip in after.order:
                    if clip["id"] in reel.clips:
                        parent = clip["id"]
                    elif parent in new:
                        new.append(clip["id"])
            elif args.get("clip") in new or "among" in args:
                new = [*new, *(name for name in after.clips if name not in reel.clips)]
            new = [name for name in new if name in after.clips]  # a join has made one of two
        except Invalid as error:
            raise EditRefused(
                f"Edit {number} ({args['op']}): {error}. Nothing was changed."
            ) from error
        notes += draft.notes + _what_moved(reel, after, draft.explicit)
        recheck.update(dict.fromkeys(_mark_for_recheck(reel, after)))
        reel = after
    # A later edit of the same batch may have checked the task already.
    states = {task["id"]: task["state"] for task in reel.data["brief"]["tasks"]}
    pending = [name for name in recheck if states.get(name) == "recheck"]
    return reel.data, _report(first, reel, changes, notes, pending), None


def _of_new(reel: Reel, new: list[str], args: dict) -> dict:
    """The edit with the pieces it means in place of "new". The clip may be in pieces already, and
    the one who wrote the batch knows only its words: they tell which piece is meant."""
    ends = args.get("words") or [args[name] for name in ("from", "to") if name in args]
    if args["op"] == "tighten" and not ends:
        return {**_without(args, "clip"), "among": new}
    pieces = [reel.clips[name] for name in new]
    if not ends or "from" not in pieces[0]:
        playing = [name for name in reel.on_reel if name in new]
        if len(playing) > 1 and args["op"] in ("look", "move"):
            return {**_without(args, "clip"), "among": playing}
        if len(playing) > 1 and args["op"] == "trim":
            raise Invalid(
                f"the new clip is in {len(playing)} pieces by now: put this edit before the edit "
                f"that divided it, or name one of {', '.join(playing)}"
            )
        return {**args, "clip": (playing or new)[0]}
    index = reel.words_of(pieces[0]).index  # they are all of one file
    first, last = (index.get(word, -1) for word in (ends[0], ends[-1]))
    there = [
        piece["id"]
        for piece in pieces
        if reel.units(piece)[0] <= last and first < reel.units(piece)[1]
    ]
    playing = [name for name in there if name in reel.on_reel]
    held = {i for piece in pieces for i in range(*reel.units(piece))}
    if args["op"] == "cut" and {first, last} <= held and playing and len(there) > 1:
        return {**_without(args, "clip"), "among": playing}
    return {**args, "clip": (playing or there or new)[0]}


def _undo(project: Project, reel: Reel, to: int | None) -> tuple[dict, dict, int]:
    """A new revision with an earlier edit. Undo after undo goes further back, not forth.

    Files, the instruction and the marks on its tasks stay as they are now; the tasks that the
    undo touches go back for a check, as after any other change of the edit.
    """
    if to is None:
        undone = _origin(project, reel.rev)
        if undone == 1:
            raise EditRefused("There is nothing left to undo.")
        to = undone - 1
        entry = project.entry(undone)
        what = [
            change["text"] for change in entry["result"]["changes"] if change["op"] not in PAPERWORK
        ]
        text = f"Undid revision {undone}, made by {entry['by']}: {'; '.join(what)}"
    else:
        text = f"The edit is again as it was in revision {to}"
    earlier = project.revision(to)
    for clip in earlier.order:
        now, then = (each.sources[clip["src"]].get("transcript") for each in (reel, earlier))
        if "from" in clip and now != then:
            raise EditRefused(
                f"Revision {to} is cut from words of {clip['src']} that are no longer there: the "
                "file was heard anew since. Nothing was changed."
            )
    data = copy.deepcopy(earlier.data)
    for name in ("ids", "sources", "brief"):
        data[name] = copy.deepcopy(reel.data[name])
    names = {item["id"] for kind in _POINTED_AT for item in data[kind]}.union(REEL_FIELDS)
    for task in data["brief"]["tasks"]:
        task["by"] = [name for name in task["by"] if name in names]
    back = Reel(data, project.transcript)
    recheck = _mark_for_recheck(reel, back)
    changes = [{"op": "undo", "to": to, "text": text}]
    return back.data, _report(reel, back, changes, _what_moved(reel, back, set()), recheck), to


def _origin(project: Project, rev: int) -> int:
    """The revision that made the edit what it is in `rev`."""
    while (same_as := project.entry(rev)["same_as"]) != rev:
        rev = same_as
    return rev


def _report(before: Reel, after: Reel, changes: list, notes: list, recheck: list[str]) -> dict:
    if before.footage and not after.footage:
        notes = [*notes, _note("empty", [], "The reel is empty now")]
    return {
        "changes": changes,
        "notes": notes,
        "recheck": recheck,
        "length": {"before": before.length, "after": after.length},
    }


def _note(code: str, ids: list[str], text: str) -> dict:
    return {"code": code, "ids": ids, "text": text}


# --- working copy -----------------------------------------------------------------------------


class _Draft:
    """A copy of the revision that one edit works on.

    `order` holds clips and cut pieces in one line, as `Reel.order` does; `off` names the cut ones.
    `reel` stays the state before the edit.
    """

    def __init__(self, reel: Reel, project: Project):
        self.reel = reel
        self.project = project
        self.data = copy.deepcopy(reel.data)
        self.order = copy.deepcopy(reel.order)
        self.off = {piece["id"] for piece in reel.data["dropped"]}
        self.notes: list[dict] = []
        self.explicit: set[str] = set()  # elements the edit itself names: no need to explain them

    def stored(self) -> dict:
        clips, dropped, before = [], [], "start"
        for item in self.order:
            item = {name: value for name, value in item.items() if name != "after"}
            if item["id"] in self.off:
                dropped.append({**item, "after": before})
            else:
                clips.append(item)
            before = item["id"]
        self.data["clips"], self.data["dropped"] = clips, dropped
        return self.data

    # -- looking things up

    def position(self, clip_id: str) -> int:
        for i, item in enumerate(self.order):
            if item["id"] == clip_id:
                return i
        raise Invalid(f"there is no clip {clip_id}")

    def playing(self, clip_id: str) -> dict:
        clip = self.order[self.position(clip_id)]
        if clip_id in self.off:
            raise Invalid(f"clip {clip_id} is cut out, restore it first")
        return clip

    def element(self, kind: str, element_id: str) -> dict:
        items = self.data["brief"]["tasks"] if kind == "tasks" else self.data[kind]
        for item in items:
            if item["id"] == element_id:
                return item
        raise Invalid(f"there is no {element_id} among {kind}")

    def new_id(self, prefix: str) -> str:
        """A number never given before, even to something that is gone: old messages, marks and
        revisions may still speak of that."""
        number = self.data["ids"].get(prefix, 0) + 1
        self.data["ids"][prefix] = number
        return f"{prefix}{number}"

    def words(self, clip: dict) -> list:
        return self.reel.words_of(clip).words

    def said(self, clip: dict, lo: int, hi: int) -> str:
        """The words of a range, shortened for a message."""
        text = self.reel.words_of(clip).text(lo, hi)
        return text if len(text) <= 80 else f"{text[:38].rstrip()} … {text[-38:].lstrip()}"

    def in_reel_at_once(self, at: Any) -> None:
        """A new address has to be playable as given, otherwise part of it would vanish unsaid."""
        for part in parts_of(at):
            self.reel.check_part(part, "at")
        if self.reel.visible(at) != parts_of(at) or self.reel.frames(at) is None:
            raise Invalid("at: the address must play in the reel, in one go and in this order")

    # -- dividing and joining

    def range_in(self, clip: dict, args: dict) -> tuple[int, int]:
        """The range an edit names inside a clip; the whole clip when it names none."""
        lo, hi = self.reel.units(clip)
        named = [name for name in ("from", "to", "frame", "to_frame") if name in args]
        if not named:
            return lo, hi
        if named not in (["from", "to"], ["frame", "to_frame"]):
            raise Invalid("name the range by 'from' and 'to', or by 'frame' and 'to_frame'")
        part = {"clip": clip["id"], **{name: args[name] for name in named}}
        self.reel.check_part(part, "range")
        first, last = self.reel.range_of(part)
        if first < lo or last > hi:
            raise Invalid(f"clip {clip['id']} shows frames {lo}..{hi}")
        if self.reel.sources[clip["src"]]["kind"] == "photo" and (first, last) != (lo, hi):
            raise Invalid("a photo has no parts to cut; change how long it stays with 'trim'")
        return first, last

    def split(self, clip: dict, lo: int, hi: int) -> tuple[dict | None, dict, dict | None]:
        """Divide a clip around [lo, hi) and move every address to the part that has its phrase.

        The frames between the last kept word and the first cut one go with the cut piece, so
        the parts still touch each other and can be joined back without a trace.
        """
        old = clip["id"]
        start, end = self.reel.units(clip)
        shown_from, shown_to = self.reel.span(clip)
        words = self.words(clip) if "from" in clip else None
        first_cut, first_kept = lo, hi
        if (lo > start or hi < end) and "zoom" in clip.get("camera", {}):
            # The zoom belongs to the whole of it: the parts go on with it and do not start anew.
            clip["camera"] = {"over": [shown_from, shown_to], **clip["camera"]}
        if words:
            first_cut = words[lo - 1].last if lo > start else clip["in"]
            first_kept = words[hi].first if hi < end else clip["out"]
            if start < lo and hi < end and first_cut > first_kept:
                # The recogniser made the kept neighbours overlap in time: meet in the middle.
                first_cut = first_kept = (first_cut + first_kept) // 2
        left = middle = right = None
        middle = {**clip, "trim": [0, 0]}
        if lo > start:
            left = {**clip, "out": first_cut}
            left["trim"] = [clip["trim"][0], min(0, shown_to - first_cut)]
            middle["in"] = first_cut
        else:
            middle["trim"][0] = clip["trim"][0]
        if hi < end:
            right = {**clip, "in": first_kept}
            right["trim"] = [max(0, shown_from - first_kept), clip["trim"][1]]
            middle["out"] = first_kept
        else:
            middle["trim"][1] = clip["trim"][1]
        if words:
            middle["from"], middle["to"] = words[lo].id, words[hi - 1].id
            if left:
                left["to"] = words[lo - 1].id
            if right:
                right["from"] = words[hi].id

        parts = [part for part in (left, middle, right) if part]
        place = self.position(old)
        if left or right:
            middle["id"] = self.new_id("c")
        self.order[place : place + 1] = parts
        if left and right:
            right["id"] = self.new_id("c")
        if old in self.off:
            self.off.update(part["id"] for part in parts)

        unit_edges = [start, *([lo] if left else []), *([hi] if right else []), end]
        frame_edges = [
            -math.inf,
            *([first_cut] if left else []),
            *([first_kept] if right else []),
            math.inf,
        ]
        self._share_addresses(old, parts, unit_edges, frame_edges, words)
        return left, middle, right

    def divide(self, clip: dict, at: int) -> tuple[dict, dict]:
        """Divide a clip of speech before the word at position `at`; the left part keeps its id."""
        left, right, _ = self.split(clip, at, self.reel.units(clip)[1])
        return left, right

    def _share_addresses(
        self, old: str, parts: list[dict], unit_edges: list, frame_edges: list, words: list | None
    ) -> None:
        def share(lo: float, hi: float, edges: list) -> list[tuple[str, Any, Any]]:
            shares = []
            for i, part in enumerate(parts):
                first, last = max(lo, edges[i]), min(hi, edges[i + 1])
                if first < last:
                    shares.append((part["id"], first, last))
            return shares

        def share_part(part: dict) -> list[dict]:
            if part["clip"] != old:
                return [part]
            lo, hi = self.reel.range_of(part)
            if "from" in part:
                return [
                    {"clip": to, "from": words[first].id, "to": words[last - 1].id}
                    for to, first, last in share(lo, hi, unit_edges)
                ]
            shares = share(lo, math.inf if hi is None else hi, frame_edges)
            if hi is None:
                return [{"clip": to, "frame": first} for to, first, _ in shares]
            return [{"clip": to, "frame": first, "to_frame": last} for to, first, last in shares]

        for element in self.data["scenes"] + self.data["inserts"]:
            if not isinstance(element["at"], str):
                shared = [new for part in parts_of(element["at"]) for new in share_part(part)]
                element["at"] = shared if len(shared) > 1 else shared[0]
        cover = self.data.get("cover", {}).get("at")
        if cover and cover["clip"] == old:
            cover["clip"] = share(cover["frame"], cover["frame"] + 1, frame_edges)[0][0]

        fixes = []
        for fix in self.data["captions"]["edits"]:
            if fix["clip"] == old:
                index = self.reel.words_of(self.reel.clips[old]).index
                shares = share(index[fix["words"][0]], index[fix["words"][-1]] + 1, unit_edges)
                if len(shares) > 1:
                    self.notes.append(
                        _note(
                            "caption_lost",
                            [old],
                            f"The caption fix “{fix['text']}” covered words on both sides of the "
                            "cut and was removed; the captions show the words as recognised",
                        )
                    )
                    continue
                fix["clip"] = shares[0][0]
            fixes.append(fix)
        self.data["captions"]["edits"] = fixes

    def continues(self, before: dict, after: dict) -> bool:
        """Whether `after` is the very next piece of the same footage."""
        if before["src"] != after["src"] or before["out"] != after["in"]:
            return False
        if ("from" in before) != ("from" in after):
            return False
        return "from" not in before or self.next_words(before, after)

    def next_words(self, before: dict, after: dict) -> bool:
        """Whether `after` starts with the word right behind the last one of `before`."""
        return (
            before["src"] == after["src"]
            and "from" in before
            and "from" in after
            and self.reel.units(before)[1] == self.reel.units(after)[0]
        )

    def join(self, clip_id: str) -> str:
        """Join a restored piece to the neighbours it was cut from; return the id it has now."""
        place = self.position(clip_id)
        kept = clip_id
        if place > 0 and self._can_join(place - 1):
            kept = self.order[place - 1]["id"]
            self.glue(place - 1, kept)
            place -= 1
        if place + 1 < len(self.order) and self._can_join(place):
            if kept == clip_id:
                kept = self.order[place + 1]["id"]
            self.glue(place, kept)
        return kept

    def _can_join(self, place: int) -> bool:
        left, right = self.order[place : place + 2]
        return (
            left["id"] not in self.off
            and right["id"] not in self.off
            and self.continues(left, right)
            # A shift by hand at the joint was made after the cut: joining would undo it unsaid.
            and not (left["trim"][1] or right["trim"][0])
            and _same_look(left, right)
        )

    def glue(self, place: int, kept: str) -> None:
        """Make one clip of two neighbours, with everything of the source between them."""
        left, right = self.order[place : place + 2]
        whole = {
            **left,
            "id": kept,
            "out": right["out"],
            "trim": [left["trim"][0], right["trim"][1]],
        }
        if "to" in left:
            whole["to"] = right["to"]
        if "over" in whole.get("camera", {}):
            if whole["camera"]["over"] == list(self.reel.span(whole)):
                whole["camera"] = _without(whole["camera"], "over")
        self.order[place : place + 2] = [whole]
        gone = {left["id"], right["id"]} - {kept}

        def rename(name: str) -> str:
            return kept if name in gone else name

        for element in self.data["scenes"] + self.data["inserts"]:
            if isinstance(element["at"], str):
                continue
            joined: list[dict] = []
            for part in parts_of(element["at"]):
                part = {**part, "clip": rename(part["clip"])}
                if joined and joined[-1]["clip"] == part["clip"]:
                    # Both parts belong to one phrase, so what returned between them does too.
                    end = "to" if "from" in part else "to_frame"
                    joined[-1].pop(end, None)
                    if end in part:
                        joined[-1][end] = part[end]
                else:
                    joined.append(part)
            element["at"] = joined if len(joined) > 1 else joined[0]
        cover = self.data.get("cover", {}).get("at")
        if cover:
            cover["clip"] = rename(cover["clip"])
        for fix in self.data["captions"]["edits"]:
            fix["clip"] = rename(fix["clip"])
        for task in self.data["brief"]["tasks"]:
            task["by"] = list(dict.fromkeys(rename(name) for name in task["by"]))

    def slot(self, after: str) -> int:
        """Where a clip put after another one goes: behind what was cut from the end of that one."""
        if after == "start":
            return 0
        if after == "end":
            return len(self.order)
        self.playing(after)
        place = self.position(after) + 1
        while place < len(self.order) and self._was_cut_from(place - 1, place, place):
            place += 1
        return place

    def _was_cut_from(self, left: int, right: int, piece: int) -> bool:
        return self.order[piece]["id"] in self.off and self.continues(
            self.order[left], self.order[right]
        )

    def twins(self, clip: dict, lo: int, hi: int) -> list[str]:
        """Other clips in the reel that say some of the same words of the same source."""
        return [
            other["id"]
            for other in self.order
            if other["id"] not in self.off | {clip["id"]}
            and other["src"] == clip["src"]
            and "from" in other
            and self.reel.units(other)[0] < hi
            and lo < self.reel.units(other)[1]
        ]


# --- clips ------------------------------------------------------------------------------------


def _add_source(draft: _Draft, args: dict) -> dict:
    source = {"id": draft.new_id("s"), **_without(args, "op")}
    draft.data["sources"].append(source)
    return {"source": source["id"], "text": f"Added {source['kind']} {source['id']}"}


def _set_transcript(draft: _Draft, args: dict) -> dict:
    source = draft.element("sources", args["src"])
    if any(clip["src"] == args["src"] and "from" in clip for clip in draft.order):
        raise Invalid(f"clips are cut from the words of {args['src']}, others cannot replace them")
    source["transcript"] = args["transcript"]
    return {"source": args["src"], "text": f"Source {args['src']} has words now"}


def _add_clip(draft: _Draft, args: dict) -> dict:
    source = draft.element("sources", args["src"])
    clip = {"id": draft.new_id("c"), "trim": [0, 0], **_without(args, "op", "after")}
    if "from" in args:
        if "to" not in args or "in" in args or "out" in args:
            raise Invalid("a clip of speech is named by 'from' and 'to', its frames are computed")
        if "transcript" not in source:
            raise Invalid(f"source {args['src']} has no transcript to take words from")
        transcript = draft.reel.words_of(clip)
        for end in ("from", "to"):
            if args[end] not in transcript.index:
                raise Invalid(f"there is no word {args[end]} in source {args['src']}")
        # Recognisers let the last word run past the end of the file.
        clip["in"] = transcript.words[transcript.index[args["from"]]].first
        clip["out"] = min(transcript.words[transcript.index[args["to"]]].last, source["frames"])
    elif "out" not in args:
        raise Invalid("name the words 'from' and 'to', or the frames 'in' and 'out'")
    clip.setdefault("in", 0)
    draft.order.insert(draft.slot(args["after"]), clip)
    _write_names(draft, [clip])
    return {"clip": clip["id"], "text": f"Added clip {clip['id']} from {args['src']}"}


def _cut(draft: _Draft, args: dict) -> dict:
    if "among" in args:  # one phrase in several pieces: from its first word to its last one
        cuts = []
        for name in args["among"]:
            clip = draft.playing(name)
            (lo, hi), index = draft.reel.units(clip), draft.reel.words_of(clip).index
            ends = {end: clip[end] for end in ("from", "to")}
            ends |= {end: args[end] for end in ends if lo <= index[args[end]] < hi}
            cuts.append(_cut(draft, {**_without(args, "among"), "clip": name, **ends}))
        return {
            "pieces": [cut["piece"] for cut in cuts],
            "left": [name for cut in cuts for name in cut["left"]],
            "text": "; ".join(cut["text"] for cut in cuts),
        }
    clip = draft.playing(args["clip"])
    lo, hi = draft.range_in(clip, args)
    if "from" in clip:
        text = f"Cut “{draft.said(clip, lo, hi)}”"
        twins = draft.twins(clip, lo, hi)
        if twins:
            note = f"The same words are still said in {', '.join(twins)}"
            draft.notes.append(_note("also_in", twins, note))
    else:
        text = f"Cut frames {lo}..{hi} of clip {clip['id']}"
    left, piece, right = draft.split(clip, lo, hi)
    draft.off.add(piece["id"])
    if "why" in args:
        piece["why"] = args["why"]
    rest = [part["id"] for part in (left, right) if part]
    return {"piece": piece["id"], "left": rest, "text": text}


def _restore(draft: _Draft, args: dict) -> dict:
    piece = draft.order[draft.position(args["piece"])]
    if piece["id"] not in draft.off:
        raise Invalid(f"{piece['id']} is in the reel already")
    lo, hi = draft.range_in(piece, args)
    said = f"“{draft.said(piece, lo, hi)}”" if "from" in piece else f"clip {piece['id']}"
    _, piece, _ = draft.split(piece, lo, hi)
    draft.off.discard(piece["id"])
    piece.pop("why", None)
    return {"clip": draft.join(piece["id"]), "text": f"Restored {said}"}


def _tighten(draft: _Draft, args: dict) -> dict:
    """Shorten the pauses inside a clip, or in the whole reel when no clip is named.

    At each pause the clip is divided and the silence left out. A pause is not a cut piece,
    nothing was said in it: `join` puts it back.
    """
    over, keep = args.get("over", PAUSE), args.get("keep", BREATH)
    if keep >= over:
        raise Invalid("'keep' must be less than 'over'")
    if "clip" in args:
        clips = [draft.playing(args["clip"])]
        if "from" not in clips[0]:
            raise Invalid(f"clip {args['clip']} has no words, so no pauses between them")
    elif "from" in args or "to" in args:
        raise Invalid("name the clip that has these words")
    else:
        clips = [clip for clip in draft.order if clip["id"] not in draft.off and "from" in clip]
        if "among" in args:
            clips = [clip for clip in clips if clip["id"] in args["among"]]
    made, removed = [], 0
    for clip in clips:
        lo, hi = draft.range_in(clip, args)
        words = draft.words(clip)
        shown = draft.reel.span(clip)
        # From the end: what is left of the clip keeps its id and its first words.
        for i in range(hi - 1, lo, -1):
            pause = words[i].first - words[i - 1].last
            if pause <= over:
                continue
            if not (shown[0] < words[i - 1].last and words[i].first < shown[1]):
                continue  # a shift by hand has left only one side of this pause in the reel
            left, right = draft.divide(draft.order[draft.position(clip["id"])], i)
            left["out"] = words[i - 1].last + (keep + 1) // 2
            right["in"] = words[i].first - keep // 2
            cover = draft.data.get("cover", {}).get("at")
            if cover and cover["clip"] == right["id"] and cover["frame"] < left["out"]:
                cover["clip"] = left["id"]  # it stands on the breath after the last word
            made.append(right["id"])
            removed += pause - keep
    where = f"clip {args['clip']}" if "clip" in args else "the reel"
    text = f"No pause in {where} is longer than {over / FPS:.1f} s"
    if removed:
        text = f"Shortened {len(made)} pauses in {where} by {removed / FPS:.1f} s"
    return {"clips": made, "text": text}


def _join_next(draft: _Draft, args: dict) -> dict:
    """Give a clip the pause and the words after it back in one piece with the next clip."""
    clip = draft.playing(args["clip"])
    place = draft.position(clip["id"])
    after = draft.order[place + 1] if place + 1 < len(draft.order) else None
    if after is None or after["id"] in draft.off:
        raise Invalid(f"no clip stands right after {clip['id']}, restore what was cut there first")
    if not draft.next_words(clip, after):
        raise Invalid(f"clip {after['id']} does not go on with the words of {clip['id']}")
    if not _same_look(clip, after):
        raise Invalid(f"clips {clip['id']} and {after['id']} look different")
    draft.glue(place, clip["id"])
    return {"clip": clip["id"], "text": f"Joined clip {after['id']} to {clip['id']}"}


def _move(draft: _Draft, args: dict) -> dict:
    if "among" in args:  # one after another, so that they stay in their order
        names, after = args["among"], args["after"]
        for name in names:
            _move(draft, {"op": "move", "clip": name, "after": after})
            after = name
        where = _place(args["after"])
        return {"clips": names, "text": f"Moved clips {', '.join(names)} {where}"}
    draft.playing(args["clip"])
    if args["after"] == args["clip"]:
        raise Invalid("a clip cannot go after itself")
    # What was cut from the edges of the clip travels with it, to be restorable in its new place.
    first = last = draft.position(args["clip"])
    while first > 0 and draft._was_cut_from(first - 1, first, first - 1):
        first -= 1
    while last + 1 < len(draft.order) and draft._was_cut_from(last, last + 1, last + 1):
        last += 1
    block = draft.order[first : last + 1]
    del draft.order[first : last + 1]
    place = draft.slot(args["after"])
    draft.order[place:place] = block
    return {"clip": args["clip"], "text": f"Moved clip {args['clip']} {_place(args['after'])}"}


def _place(after: str) -> str:
    return {"start": "to the start", "end": "to the end"}.get(after, f"after {after}")


def _look(draft: _Draft, args: dict) -> dict:
    """Change how a clip looks and sounds: its fit, its movement, its camera, its sound. null takes
    a field back to the ordinary."""
    if "among" in args:
        names, each = args["among"], _without(args, "among")
        if (each.get("camera") or {}).get("zoom"):  # one zoom over all of them, as in `split`
            shown = [draft.reel.span(draft.playing(name)) for name in names]
            over = [min(first for first, _ in shown), max(last for _, last in shown)]
            each["camera"] = {"over": over, **each["camera"]}
        said = [_look(draft, {**each, "clip": name})["text"] for name in names]
        return {"clips": names, "text": f"Clips {', '.join(names)}:{said[0].partition(':')[2]}"}
    clip = draft.playing(args["clip"])
    fields = _without(args, "op", "clip")
    if not fields:
        raise Invalid(f"name what to change: {', '.join(_LOOK_OF_CLIP)}")
    _can_sound(draft, {**clip, **fields}, f"clip {clip['id']}")
    _recolour(clip, fields)
    for name, value in fields.items():
        clip.pop(name, None)
        if value is not None:
            clip[name] = value
    said = ", ".join(f"{name} {_look_in_words(name, value)}" for name, value in fields.items())
    return {"clip": clip["id"], "text": f"Clip {clip['id']}: {said}"}


def _recolour(item: dict, fields: dict) -> None:
    """A colour comes field by field, over what was set before: "still warmer" names one of them."""
    if fields.get("color") is not None:
        fields["color"] = _merged(item.get("color", {}), fields["color"]) or None


def _can_sound(draft: _Draft, item: dict, what: str) -> None:
    if item.get("sound") == "on" and draft.reel.sources[item["src"]]["kind"] == "photo":
        raise Invalid(f"{what} is a photo, it has no sound")


def _look_in_words(name: str, value: Any) -> str:
    if value is None:
        return "as usual"
    if name == "color":
        return ", ".join(
            f"{tone} {'on' if number is True else 'off' if number is False else f'{number:+g}'}"
            for tone, number in value.items()
        )
    if name != "camera":
        return str(value)
    (a, b), focus = value["zoom"], value.get("focus", "face")
    way = f"stays at {a:g}" if a == b else f"goes from {a:g} to {b:g}"
    who = {"left": "person on the left", "right": "person on the right"}.get(focus, focus)
    return f"{way}, on the {who}"


def _same_look(a: dict, b: dict) -> bool:
    return all(a.get(name) == b.get(name) for name in LOOK)


def _trim(draft: _Draft, args: dict) -> dict:
    clip = draft.playing(args["clip"])
    before = draft.reel.span(clip)
    clip["trim"] = args["trim"]
    after = draft.reel.span(clip)
    if "from" in clip:
        _explain_trim(draft, clip, before, after)
    return {
        "clip": clip["id"],
        "text": f"Clip {clip['id']} now starts {_shift(after[0] - before[0])} "
        f"and ends {_shift(after[1] - before[1])}",
    }


def _shift(frames: int) -> str:
    if not frames:
        return "where it did"
    return f"{abs(frames)} frames {'later' if frames > 0 else 'earlier'}"


def _explain_trim(draft: _Draft, clip: dict, before: tuple, after: tuple) -> None:
    """Say which words the shift newly clips and which cut words it lets in."""
    words = draft.words(clip)
    lo, hi = draft.reel.units(clip)

    def heard(word: Any, span: tuple) -> int:
        start, end = word.shown
        return max(0, min(end, span[1]) - max(start, span[0]))

    clipped = [word.text for word in words[lo:hi] if heard(word, after) < heard(word, before)]
    let_in = [
        word.text for word in words[:lo] + words[hi:] if heard(word, after) > heard(word, before)
    ]
    if clipped:
        text = f"The shift cuts into the words “{' '.join(clipped)}”"
        draft.notes.append(_note("word_clipped", [clip["id"]], text))
    if let_in:
        text = f"The shift lets in words that are not in this clip: “{letters.joined(let_in)}”"
        draft.notes.append(_note("word_let_in", [clip["id"]], text))


# --- captions, scenes, inserts ----------------------------------------------------------------


def names_in(project: Project, data: dict, words: list[Word]) -> list[tuple[Found, list[Word]]]:
    """The names of the lists and of the person among these words, as this reel writes them."""
    found = _names(project, data, [word.text for word in words])
    return [(name, words[name.lo : name.hi]) for name in found]


def with_names(project: Project, data: dict, text: str) -> str:
    """The text with its names as this reel writes them."""
    words = text.split()
    for name in reversed(_names(project, data, words)):
        if name.sure:
            words[name.lo : name.hi] = [name.text]
    return " ".join(words)


def _names(project: Project, data: dict, words: list[str]) -> list[Found]:
    look = brand.Look(project, data.get("brand"))
    return spelling.found(
        words,
        data.get("lang"),
        data["captions"].get("names", "heard"),
        look.data.get("words"),
        look.data["name"],
        data["brief"]["text"],
        data["captions"].get("meant"),
    )


def _write_names(draft: _Draft, clips: list[dict], before: Iterable[dict] = ()) -> None:
    """Caption fixes for the names that mean nothing else. What a hand has fixed stays, and what
    was so `before` is not told again."""
    fixes = draft.data["captions"]["edits"]
    taken = {(fix["clip"], word) for fix in fixes for word in fix["words"]}
    told: dict[str, list[str]] = {}
    for clip in clips:
        if "from" not in clip:
            continue
        transcript = draft.reel.words_of(clip)
        lo, hi = transcript.index[clip["from"]], transcript.index[clip["to"]] + 1
        for name, run in names_in(draft.project, draft.data, transcript.words[lo:hi]):
            words = [word.id for word in run]
            if not name.sure or taken & {(clip["id"], word) for word in words}:
                continue
            fixes.append({"clip": clip["id"], "words": words, "text": name.text, "auto": True})
            if fixes[-1] in before:
                continue
            said = letters.joined(word.text for word in run)
            told.setdefault(f"“{said}” → “{name.text}”", []).append(f"{clip['id']} {words[0]}")
    if told:
        text = "; ".join(f"{change} ({', '.join(places)})" for change, places in told.items())
        ids = [clip["id"] for clip in clips]
        draft.notes.append(_note("names", ids, f"Names in the captions are written so: {text}"))


def _caption(draft: _Draft, args: dict) -> dict:
    """Show other text for these words. An empty text hides them, null returns the recognised."""
    clip = draft.playing(args["clip"])
    words, fixes, back = args["words"], [], []
    for fix in draft.data["captions"]["edits"]:
        if fix["clip"] == clip["id"] and set(fix["words"]) & set(words):
            back += [word for word in fix["words"] if word not in words]
            if fix.get("auto") and args["text"] is None:
                # Kept as heard by the will of the person: the lists leave it alone from now on.
                run = draft.reel.words_of(clip)
                said = letters.joined(run.words[run.index[word]].text for word in fix["words"])
                fixes.append({"clip": clip["id"], "words": fix["words"], "text": said})
                back = [word for word in back if word not in fix["words"]]
        else:
            fixes.append(fix)
    if args["text"] is not None:
        fixes.append({"clip": clip["id"], "words": words, "text": args["text"]})
    draft.data["captions"]["edits"] = fixes
    if back:
        text = f"An earlier fix also covered {', '.join(back)}; they show as recognised again"
        draft.notes.append(_note("caption_lost", [clip["id"]], text))
    if "from" in clip and words:
        index = draft.reel.words_of(clip).index
        at = [index[word] for word in words if word in index]
        twins = draft.twins(clip, min(at), max(at) + 1) if at else []
        if twins:
            text = f"The same words are also in {', '.join(twins)}; their captions did not change"
            draft.notes.append(_note("also_in", twins, text))
    shown = "as recognised" if args["text"] is None else f"“{args['text']}”"
    return {"clip": clip["id"], "text": f"Captions of {', '.join(words)}: {shown}"}


def _add_scene(draft: _Draft, args: dict) -> dict:
    if not isinstance(args["at"], str):
        draft.in_reel_at_once(args["at"])
    scene = {"id": draft.new_id("g"), "type": args["type"], "at": args["at"]}
    scene["props"] = args.get("props", {})
    schema.scene(scene, args["type"])
    draft.data["scenes"].append(scene)
    return {"scene": scene["id"], "text": f"Added {_title(scene)}"}


def _change_scene(draft: _Draft, args: dict) -> dict:
    scene = draft.element("scenes", args["scene"])
    draft.explicit.add(scene["id"])
    if "at" in args and not isinstance(args["at"], str):
        draft.in_reel_at_once(args["at"])
    if "props" in args:
        scene["props"] = _merged(scene["props"], args["props"])
        lost = _drop_accent(scene["props"], args["props"])
        if lost and draft.data.get("accent") is not False:
            text = f"“{lost}” is no longer in the text of {scene['id']}, no word stands out there"
            draft.notes.append(_note("accent_lost", [scene["id"]], f"{text} now; choose another"))
    scene.update(_without(args, "op", "scene", "props"))
    schema.scene(scene, scene["type"])
    return {"scene": scene["id"], "text": f"Changed {_title(scene)}"}


def _drop_accent(props: dict, named: dict) -> str:
    """Take out the accent whose word has left the text, unless this very edit names it: that is a
    mistake, and the check says so. Returns the word."""
    if named.get("accent") is None and "accent" in props and schema.accent_at(props) is None:
        return props.pop("accent")
    return ""


def _add_insert(draft: _Draft, args: dict) -> dict:
    draft.in_reel_at_once(args["at"])
    insert = {"id": draft.new_id("i"), **_without(args, "op")}
    if insert["src"] in draft.reel.sources:
        _can_sound(draft, insert, f"source {insert['src']}")
    draft.data["inserts"].append(insert)
    return {"insert": insert["id"], "text": f"Added {_title(insert)}"}


def _change_insert(draft: _Draft, args: dict) -> dict:
    insert = draft.element("inserts", args["insert"])
    draft.explicit.add(insert["id"])
    if "at" in args:
        draft.in_reel_at_once(args["at"])
    fields = _without(args, "op", "insert")
    _recolour(insert, fields)
    insert.update(fields)
    if insert.get("color", 0) is None:
        del insert["color"]
    if insert["src"] in draft.reel.sources:
        _can_sound(draft, insert, f"insert {insert['id']}")
    return {"insert": insert["id"], "text": f"Changed {_title(insert)}"}


def _remove(kind: str, name: str) -> Callable[[_Draft, dict], dict]:
    def remove(draft: _Draft, args: dict) -> dict:
        element = draft.element(kind, args[name])
        draft.data[kind].remove(element)
        for task in draft.data["brief"]["tasks"]:
            task["by"] = [other for other in task["by"] if other != element["id"]]
        return {name: element["id"], "text": f"Removed {_title(element)}"}

    return remove


def _title(element: dict) -> str:
    """How a message names a scene or an insert."""
    if "props" not in element:
        return f"insert {element['id']} ({element['src']})"
    label = element["props"].get("title") or element["props"].get("text")
    named = f" “{label}”" if isinstance(label, str) else ""
    return f"scene {element['type']}{named} ({element['id']})"


# --- fields of the reel, the instruction ------------------------------------------------------


def _set(draft: _Draft, args: dict) -> dict:
    """Set fields of the reel; null hands a field back to the brand."""
    fields = _without(args, "op")
    if not fields:
        raise Invalid("name at least one field to set")
    for name in ("names", "meant"):
        fields.pop(name, None)
    if "style" in fields:
        draft.data["captions"] = _merged(draft.data["captions"], {"style": fields.pop("style")})
    if "highlight" in fields:  # null is the ordinary, and that is on
        draft.data["captions"]["highlight"] = fields.pop("highlight") is not False
    for name in ("cover", "music"):
        if isinstance(fields.get(name), dict):
            if name == "music" and "src" in fields[name]:
                fields[name] = _track(draft, fields[name])
            fields[name] = _merged(draft.data.get(name, {}), fields[name])
            check = {"cover": _COVER, "music": schema.MUSIC}[name]
            check(fields[name], name)
            if name == "cover":
                _drop_accent(fields[name], args[name])
                schema.accented(fields[name], name)
                if (args[name] or {}).get("small") and not fields[name].get("text"):
                    raise Invalid("the small line of a cover stands under its title: give `text`")
    if "color" in fields:
        _recolour(draft.data, fields)
        # Nothing lies under it, so a zero says no more than its absence.
        fields["color"] = {k: v for k, v in (fields["color"] or {}).items() if v} or None
        _tell_own_colours(draft, args["color"] or {})
    draft.data.update(_merged(draft.data, fields))
    for name, value in fields.items():
        if value is None:
            draft.data.pop(name, None)
    captions = draft.data["captions"]
    if "names" in args:
        captions["names"] = args["names"] or "official"
    if "meant" in args:
        if args["meant"] == {}:
            raise Invalid("meant: no name is given; null takes all the answers back")
        if strange := sorted(set(args["meant"] or {}) - spelling.known()):
            raise Invalid(f"meant: {', '.join(strange)}: use a `name` of `names_to_ask` as it is")
        said = _merged(captions.get("meant", {}), args["meant"]) if args["meant"] else {}
        captions |= {"meant": said}
        if not said:
            del captions["meant"]
    if {"names", "meant", "brand", "lang"} & set(args):  # all of them have a say
        before = [fix for fix in captions["edits"] if fix.get("auto")]
        captions["edits"] = [fix for fix in captions["edits"] if not fix.get("auto")]
        _write_names(draft, draft.order, before)
    if (args.get("cover") or {}).get("at"):
        at = args["cover"]["at"]
        clip = draft.playing(at["clip"])
        first, last = draft.reel.span(clip)
        if not first <= at["frame"] < last:
            raise Invalid(f"cover: clip {clip['id']} shows frames {first}..{last}")
    return {
        "fields": sorted(_without(args, "op")),
        "text": f"Set {', '.join(_without(args, 'op'))}",
    }


def _tell_own_colours(draft: _Draft, asked: dict) -> None:
    own = [
        item["id"]
        for item in draft.data["inserts"] + [c for c in draft.order if c["id"] not in draft.off]
        if set(asked) & set(item.get("color", {}))
    ]
    if own:
        text = f"Colour set for {', '.join(own)} alone stays there as it was, above the reel's"
        draft.notes.append(_note("own_color", own, text))


def _track(draft: _Draft, music: dict) -> dict:
    """The music named by its source, as the files are named everywhere else. Another track starts
    from its own beginning; how loud it is and where it comes in belongs to the reel."""
    source = draft.element("sources", music["src"])
    if source["kind"] == "photo":
        raise Invalid(f"music: {music['src']} is a photo, it has no sound")
    fields = {**_without(music, "src"), "file": source["file"]}
    if source["file"] != draft.data.get("music", {}).get("file"):
        fields.setdefault("skip", None)
    skip = fields.get("skip")
    if skip is not None and skip >= source["frames"]:
        raise Invalid(f"music: the track has only {source['frames']} frames to skip")
    return fields


def _add_brief(draft: _Draft, args: dict) -> dict:
    """Append a message of the person to the instruction, word for word. One that is there already
    is not added again: nothing in it could be quoted then."""
    if not args["text"].strip():
        raise Invalid("the instruction is empty")
    brief = draft.data["brief"]
    kept, new = (
        [" ".join(part.split()) for part in text.split("\n\n") if part.strip()]
        for text in (brief["text"], args["text"])
    )
    if any(kept[i : i + len(new)] == new for i in range(len(kept))):
        return {"text": "The instruction has these words already"}
    brief["text"] = f"{brief['text']}\n\n{args['text']}" if brief["text"] else args["text"]
    return {"text": "Saved the instruction"}


def _check_quote(draft: _Draft, quote: str) -> None:
    text = draft.data["brief"]["text"]
    first = text.find(quote)
    if not quote.strip() or first < 0:
        raise Invalid("the quote must be copied from the instruction exactly")
    if text.find(quote, first + 1) >= 0:
        raise Invalid("the quote occurs in the instruction more than once, take a longer one")


def _only_known(draft: _Draft, args: dict) -> tuple[dict, str]:
    """The edit without the names in `by` that do not exist, and what to say about them. A source,
    say, is no part of the reel, and one such name would refuse the marks of all the points. The
    music is: it has no name but that of its file, and a mark that points at nothing would be
    checked again after every edit."""
    if "by" not in args:
        return args, ""
    known = {*REEL_FIELDS, *(clip["id"] for clip in draft.order)}
    known.update(item["id"] for item in draft.data["scenes"] + draft.data["inserts"])
    playing = draft.data.get("music", {}).get("file")
    seen = {clip["src"] for clip in draft.order if clip["id"] not in draft.off}
    for insert in draft.data["inserts"]:
        if any(part["clip"] not in draft.off for part in parts_of(insert["at"])):
            seen.add(insert["src"])
    songs = {s["id"] for s in draft.data["sources"] if s["file"] == playing} - seen
    by = list(dict.fromkeys("music" if name in songs else name for name in args["by"]))
    lost = [name for name in by if name not in known]
    args = {**args, "by": [name for name in by if name in known]}
    if not lost:
        return args, ""
    return args, f"; left out of `by`, no such part of the reel: {', '.join(lost)}"


def _add_task(draft: _Draft, args: dict) -> dict:
    _check_quote(draft, args["quote"])
    args, lost = _only_known(draft, args)
    task = {"id": draft.new_id("b"), "state": "todo", "by": [], **_without(args, "op")}
    draft.data["brief"]["tasks"].append(task)
    return {"task": task["id"], "text": f"Added task {task['id']}: “{task['quote']}”{lost}"}


def _change_task(draft: _Draft, args: dict) -> dict:
    task = draft.element("tasks", args["task"])
    if "quote" in args:
        _check_quote(draft, args["quote"])
        if args["quote"] != task["quote"] and (task.pop("agreed", 0) or task["state"] == "skipped"):
            task["state"] = "todo"  # the person has closed another point than this
    if args.get("state", "failed") != "failed":
        task.pop("why", None)
    if args.get("state", "done") != "done":  # marked as done once more it keeps the yes
        task.pop("agreed", None)
    args, lost = _only_known(draft, args)
    task.update(_without(args, "op", "task"))
    return {"task": task["id"], "text": f"Task {task['id']}: {task['state']}{lost}"}


def _remove_task(draft: _Draft, args: dict) -> dict:
    task = draft.element("tasks", args["task"])
    draft.data["brief"]["tasks"].remove(task)
    return {"task": task["id"], "text": f"Removed task {task['id']}: “{task['quote']}”"}


def _without(args: dict, *names: str) -> dict:
    return {name: value for name, value in args.items() if name not in names}


def _merged(old: dict, new: dict) -> dict:
    """New fields over the old ones; null removes a field."""
    return {name: value for name, value in {**old, **new}.items() if value is not None}


# --- what the person and the model have to know -----------------------------------------------


def _amount(reel: Reel, at: Any) -> int:
    """How much of an address plays: words of speech, frames of silent clips."""
    total = 0
    for part in reel.visible(at):
        lo, hi = reel.range_of(part)
        total += (reel.units(reel.clips[part["clip"]])[1] if hi is None else hi) - lo
    return total


def _what_moved(before: Reel, after: Reel, explicit: set[str]) -> list[dict]:
    """Scenes and inserts that left, returned or changed length as a side effect."""
    notes = []
    for kind in ("scenes", "inserts"):
        earlier = {element["id"]: element for element in before.data[kind]}
        for element in after.data[kind]:
            name = element["id"]
            old = earlier.get(name)
            if old is None or name in explicit or isinstance(element["at"], str):
                continue
            if isinstance(old["at"], str):
                continue
            title = _title(element)
            title = title[0].upper() + title[1:]
            was, now = before.frames(old["at"]), after.frames(element["at"])
            if was and not now:
                text = (
                    f"{title} left the reel together with its place. It returns when the place "
                    "is restored or the edit is undone"
                )
                notes.append(_note("left", [name], text))
            elif now and not was:
                notes.append(_note("returned", [name], f"{title} is in the reel again"))
            elif was and now:
                change = _amount(after, element["at"]) - _amount(before, old["at"])
                if change < 0:
                    text = f"{title} got shorter together with its phrase"
                    notes.append(_note("shorter", [name], text))
                elif change > 0:
                    text = f"{title} got longer together with its phrase"
                    notes.append(_note("longer", [name], text))
    if "cover" in after.data and "at" in before.data.get("cover", {}):
        if before.cover_frame() is not None and after.cover_frame() is None:
            text = "The frame of the cover left the reel, choose another one"
            notes.append(_note("left", ["cover"], text))
        elif before.cover_frame() is None and after.cover_frame() is not None:
            notes.append(
                _note("returned", ["cover"], "The frame of the cover is in the reel again")
            )
    wanted = after.data.get("cover", {}).get("text") and after.data.get("accent") is not False
    if wanted and schema.cover_accent(before.data) is not None:
        if schema.cover_accent(after.data) is None:
            text = "No word stands out on the cover now: the one that did is no longer in the text"
            notes.append(_note("accent_lost", ["cover"], text))
    return notes


def _mark_for_recheck(before: Reel, after: Reel) -> list[str]:
    """Send checked tasks back for a check when the edit could have broken them.

    A check by code costs nothing, so any change of the edit repeats it: "no longer than 40 s"
    depends on everything. A look by the model or the person repeats only when something the task
    points at changed, got other neighbours or left; without pointers it depends on everything too.
    What the person has agreed to themselves stays so.
    """
    if montage(before.data) == montage(after.data):
        return []
    old, new = _signatures(before), _signatures(after)
    changed = {name for name in {*old, *new} if old.get(name) != new.get(name)}
    pointers = {task["id"]: task["by"] for task in before.data["brief"]["tasks"]}
    marked = []
    for task in after.data["brief"]["tasks"]:
        by = {*pointers.get(task["id"], []), *task["by"]}
        if (
            task["state"] in ("done", "failed")
            and not task.get("agreed")
            and (task["check"] == "code" or not by or by & changed)
        ):
            task["state"] = "recheck"
            marked.append(task["id"])
    return marked


def _signatures(reel: Reel) -> dict[str, Any]:
    """For everything a task may point at: what a viewer sees of it, except its time."""
    data = reel.data
    everywhere = [data.get(name) for name in ("lang", "brand", "layout", "accent", "color")]
    everywhere += [data["captions"].get(name) for name in ("style", "highlight")]
    signatures: dict[str, Any] = {name: data.get(name) for name in REEL_FIELDS}
    accent = schema.cover_accent(data)  # may come from the hook
    signatures["cover"] = [data.get("cover"), reel.cover_frame() is None, accent]
    own = [item.get("color") for item in data["clips"] + data["inserts"]]
    signatures["color"] = [data.get("color"), own]  # a clip may take away what the reel was given
    ids = [clip["id"] for clip in data["clips"]]
    over: dict[str, list] = {name: [] for name in ids}
    for element in data["scenes"] + data["inserts"]:
        if isinstance(element["at"], str):
            on = ids[:1] if element["at"] == "start" else ids[-1:]
            amount = 0
        else:
            on = [part["clip"] for part in reel.visible(element["at"])]
            amount = _amount(reel, element["at"])
        signatures[element["id"]] = [everywhere, element, on, amount]
        for clip_id in on:
            over[clip_id].append(element)
    for i, clip in enumerate(data["clips"]):
        fixes = [fix for fix in data["captions"]["edits"] if fix["clip"] == clip["id"]]
        around = [ids[i - 1] if i else None, ids[i + 1] if i + 1 < len(ids) else None]
        signatures[clip["id"]] = [everywhere, clip, around, over[clip["id"]], fixes]
    return signatures


# --- the list of edits ------------------------------------------------------------------------


def _or_null(check: Callable[[Any, str], None]) -> Callable[[Any, str], None]:
    def check_or_null(value: Any, where: str) -> None:
        if value is not None:
            check(value, where)

    return check_or_null


def _args(required: dict | None = None, optional: dict | None = None) -> Callable:
    return schema.shape({"op": schema.text, **(required or {})}, optional)


_RANGE = {"from": schema.ident, "to": schema.ident, "frame": schema.frame, "to_frame": schema.frame}
_CAMERA = schema.shape(
    {"zoom": schema.pair_of(schema.closeness)},
    {"focus": schema.one_of("face", "center", "left", "right")},
)
_LOOK_OF_INSERT = {name: LOOK[name] for name in ("fit", "move", "sound", "color")}
_LOOK_OF_CLIP = {**_LOOK_OF_INSERT, "camera": _CAMERA}
# Checked as the titles are, and like them not in a file: an older one has to open.
_COVER_FIELDS = {"at": schema.POINT, "text": schema.lines(4), "small": schema.lines(1)}
_COVER_FIELDS["accent"] = schema.text
_COVER = schema.shape({}, _COVER_FIELDS)
_MUSIC = schema.shape(
    {},
    {
        "src": schema.ident,
        "file": schema.inner_path,
        "level": schema.loudness,
        "at": schema.frame,
        "skip": schema.frame,
    },
)
_RECOLOUR = _or_null(schema.shape({}, {k: _or_null(v) for k, v in schema.COLOR.items()}))
_ANSWERS = schema.each(_or_null(schema.flag))
_STATE = schema.one_of("todo", "done", "failed", "skipped")
_TASK = {
    "state": _STATE,
    "by": schema.list_of(schema.name),
    "why": schema.text,
    "agreed": schema.flag,
}

OPS: dict[str, tuple[Callable[[_Draft, dict], dict], Callable]] = {
    "add_source": (
        _add_source,
        _args(
            {
                "file": schema.inner_path,
                "sha256": schema.sha256,
                "kind": schema.one_of("video", "photo", "music"),
            },
            {"frames": schema.frame, "transcript": schema.ident},
        ),
    ),
    "set_transcript": (_set_transcript, _args({"src": schema.ident, "transcript": schema.ident})),
    "add_clip": (
        _add_clip,
        _args(
            {"src": schema.ident, "after": schema.name},
            {
                "from": schema.ident,
                "to": schema.ident,
                "in": schema.frame,
                "out": schema.frame,
                **_LOOK_OF_CLIP,
            },
        ),
    ),
    "look": (
        _look,
        _args(
            {"clip": schema.ident},
            {
                **{name: _or_null(check) for name, check in _LOOK_OF_CLIP.items()},
                "color": _RECOLOUR,
            },
        ),
    ),
    "cut": (_cut, _args({"clip": schema.ident}, {**_RANGE, "why": schema.text})),
    "restore": (_restore, _args({"piece": schema.ident}, _RANGE)),
    "move": (_move, _args({"clip": schema.ident, "after": schema.name})),
    "tighten": (
        _tighten,
        _args(
            {},
            {
                "clip": schema.ident,
                "from": schema.ident,
                "to": schema.ident,
                "over": schema.frame,
                "keep": schema.frame,
            },
        ),
    ),
    "join": (_join_next, _args({"clip": schema.ident})),
    "trim": (_trim, _args({"clip": schema.ident, "trim": schema.pair_of(schema.whole)})),
    "caption": (
        _caption,
        _args(
            {
                "clip": schema.ident,
                "words": schema.list_of(schema.ident),
                "text": _or_null(schema.text),
            }
        ),
    ),
    "add_scene": (
        _add_scene,
        _args({"type": schema.name, "at": schema.address}, {"props": schema.obj}),
    ),
    "change_scene": (
        _change_scene,
        _args(
            {"scene": schema.ident},
            {"type": schema.name, "at": schema.address, "props": schema.obj},
        ),
    ),
    "remove_scene": (_remove("scenes", "scene"), _args({"scene": schema.ident})),
    "add_insert": (
        _add_insert,
        _args(
            {
                "src": schema.ident,
                "in": schema.frame,
                "out": schema.frame,
                "at": schema.clip_address,
            },
            _LOOK_OF_INSERT,
        ),
    ),
    "change_insert": (
        _change_insert,
        _args(
            {"insert": schema.ident},
            {
                "src": schema.ident,
                "in": schema.frame,
                "out": schema.frame,
                "at": schema.clip_address,
                **_LOOK_OF_INSERT,
                "color": _RECOLOUR,
            },
        ),
    ),
    "remove_insert": (_remove("inserts", "insert"), _args({"insert": schema.ident})),
    "set": (
        _set,
        _args(
            {},
            {
                "lang": _or_null(schema.name),
                "brand": _or_null(schema.name),
                "layout": _or_null(schema.LAYOUT),
                "max_frames": _or_null(schema.frame),
                "style": _or_null(schema.name),
                "highlight": _or_null(schema.flag),
                "accent": _or_null(schema.flag),
                "names": _or_null(schema.one_of(*spelling.MODES)),
                "meant": _or_null(_ANSWERS),
                "cover": _or_null(
                    schema.shape({}, {k: _or_null(v) for k, v in _COVER_FIELDS.items()})
                ),
                "music": _or_null(_MUSIC),
                "color": _RECOLOUR,
            },
        ),
    ),
    "add_brief": (_add_brief, _args({"text": schema.text})),
    "add_task": (_add_task, _args({"quote": schema.text, "check": schema.TASK_CHECKS}, _TASK)),
    "change_task": (
        _change_task,
        _args({"task": schema.ident}, {"quote": schema.text, "check": schema.TASK_CHECKS, **_TASK}),
    ),
    "remove_task": (_remove_task, _args({"task": schema.ident})),
}
_UNDO = _args({}, {"to": schema.whole})
