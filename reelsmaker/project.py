"""The reel project: one file that describes the edit, its revisions and its addresses.

A project is a folder:

    reel.json               the edit, the only description of it
    history/000012.json     every revision in full, with its author; never rewritten
    transcripts/t1.json     words with their time; never rewritten
    project.lock            held from re-reading reel.json to the end of the write

Time is a grid of 30 frames per second. Ranges of frames are half-open, [start, end).
Ranges of words include both ends: {"from": "w3", "to": "w5"} is three words.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import secrets
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

from . import letters, schema
from .schema import REEL_FIELDS, SCHEMA, Invalid, montage, parts_of

FPS = 30
# A scene at "end" is a card of its own: it follows the last clip and makes the reel longer.
FINAL_CARD = 2 * FPS
# A title moves in, stands, moves out (`stage.ts` draws it so), and has to be read while it stands:
# 0.3 s a word and never less than 1.2 s.
ENTRANCE, EXIT = 20, 9
PER_WORD, READ_LEAST = 9, 36
START_LEAST, START_MOST = 75, 150  # a title at the start of the reel
AUTHORS = ("agent", "person")
LOCK_TIMEOUT = 10.0


class ProjectError(Exception):
    """Something the caller can explain to the person. `code` is stable, the text is not."""

    code = "error"


class NotFound(ProjectError):
    code = "not_found"


class BrokenProject(ProjectError):
    """reel.json or a revision cannot be read. `Project.recover` goes back to the last good one."""

    code = "broken"


class UnknownSchema(ProjectError):
    code = "unknown_schema"


class BrokenTranscript(ProjectError):
    code = "broken_transcript"


class Busy(ProjectError):
    code = "busy"


class Conflict(ProjectError):
    """The project has moved on since the revision the edit was made for."""

    code = "conflict"

    def __init__(self, message: str, base_rev: int, rev: int):
        super().__init__(message)
        self.base_rev = base_rev
        self.rev = rev


# --- transcripts ------------------------------------------------------------------------------


class Word(NamedTuple):
    """`start` and `end` are when the recogniser heard the word: good for captions, off by up to
    half a second for a cut. `first` and `last` are where the sound lets a clip begin with this
    word and end with it; between two words of running speech they are the same frame."""

    id: str
    text: str
    start: int
    end: int
    first: int
    last: int

    @property
    def shown(self) -> tuple[int, int]:
        """When it is on screen: as heard, but never outside of where it can sound. Otherwise a
        word that was heard half a second early would be cut away from its own clip."""
        start, end = max(self.start, self.first), min(self.end, self.last)
        return (start, end) if start < end else (self.first, self.last)


class Transcript:
    def __init__(self, words: list[Word]):
        self.words = words
        self.index = {word.id: i for i, word in enumerate(words)}

    def text(self, lo: int, hi: int) -> str:
        return letters.joined(word.text for word in self.words[lo:hi])


def reading_time(props: dict) -> int:
    """Frames that the text of a scene has to stand still to be read."""
    text = f"{props.get('small', '')} {props.get('text', '')}"
    return max(READ_LEAST, PER_WORD * letters.count(text))


def read_transcript(path: Path) -> Transcript:
    try:
        return _parse_words(_decode(path.read_bytes())["words"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise BrokenTranscript(f"Transcript {path.stem} cannot be read: {error}") from error


def _parse_words(items: list[dict]) -> Transcript:
    """The one place that knows how the time of words is stored: seconds in the file, frames here.

    Both ends are rounded, so words that touch in seconds touch in frames too. A word always gets
    at least one frame: recognisers do return words of zero length.
    """
    words, previous, free = [], 0.0, 0
    for item in items:
        start, end = item["start"], item["end"]
        schema.text(item["text"], item["id"])
        if not (schema.is_number(start) and schema.is_number(end) and previous <= start <= end):
            raise Invalid(f"{item['id']}: bad time {start}..{end}")
        previous = start
        begin = _to_frame(start)
        finish = max(_to_frame(end), begin + 1)
        first, last = item.get("cut", (begin, finish))
        if "cut" in item:
            schema.frame(first, item["id"])
            schema.frame(last, item["id"])
            if not free <= first < last:
                raise Invalid(f"{item['id']}: bad edges {first}..{last}")
            free = last
        words.append(Word(item["id"], item["text"], begin, finish, first, last))
    transcript = Transcript(words)
    if not words or len(transcript.index) != len(words):
        raise Invalid("no words, or two words with the same id")
    return transcript


def _to_frame(seconds: float) -> int:
    return math.floor(seconds * FPS + 0.5)


_WITH_IDS = ("sources", "clips", "dropped", "scenes", "inserts")


# --- one revision -----------------------------------------------------------------------------


class Reel:
    """A checked revision of the edit, and the way from its addresses to frames of the reel."""

    def __init__(self, data: dict, transcript: Callable[[str], Transcript]):
        schema.obj(data, "reel")
        if isinstance(data.get("schema"), int) and data["schema"] > SCHEMA:
            raise UnknownSchema(
                f"The project was made by a newer version of the plugin (schema {data['schema']})."
            )
        schema.REEL(data, "reel")
        self.data = data
        self.rev: int = data["rev"]
        self.sources = {source["id"]: source for source in data["sources"]}
        self.on_reel = {clip["id"]: i for i, clip in enumerate(data["clips"])}
        self.clips = {clip["id"]: clip for clip in data["clips"] + data["dropped"]}
        self._transcripts = {
            source["id"]: transcript(source["transcript"])
            for source in data["sources"]
            if "transcript" in source
        }
        self._check_ids()
        for source in data["sources"]:
            self._check_source(source)
        for clip in data["clips"] + data["dropped"]:
            self._check_clip(clip)
        self.order = self._full_order()
        self._check_addresses()
        self._check_brief()

        self.starts: dict[str, int] = {}
        self.footage = 0
        for clip in data["clips"]:
            self.starts[clip["id"]] = self.footage
            first, last = self.span(clip)
            self.footage += last - first
        has_card = any(scene["at"] == "end" for scene in data["scenes"])
        self.length = self.footage + (FINAL_CARD if has_card else 0)

    # -- checks that need more than one field

    def _check_ids(self) -> None:
        seen = set()
        named = [(name, item) for name in _WITH_IDS for item in self.data[name]]
        named += [("brief.tasks", task) for task in self.data["brief"]["tasks"]]
        for name, item in named:
            if item["id"] in seen:
                raise Invalid(f"{name}: id {item['id']} is used twice")
            seen.add(item["id"])
            prefix = item["id"].rstrip("0123456789")
            if int(item["id"][len(prefix) :]) > self.data["ids"].get(prefix, 0):
                raise Invalid(f"{name}: id {item['id']} was never given out")

    def _check_source(self, source: dict) -> None:
        if source["kind"] == "photo" and ("frames" in source or "transcript" in source):
            raise Invalid(f"source {source['id']}: a photo has no length and no words")
        if source["kind"] != "photo" and not source.get("frames"):
            raise Invalid(f"source {source['id']}: a {source['kind']} needs its length in frames")

    def _check_clip(self, clip: dict) -> None:
        where = f"clip {clip['id']}"
        source = self._source(clip["src"], where)
        if ("from" in clip) != ("to" in clip):
            raise Invalid(f"{where}: needs both 'from' and 'to', or neither")
        if "from" in clip:
            words = self._transcripts.get(clip["src"])
            if words is None:
                raise Invalid(f"{where}: source {clip['src']} has no transcript to take words from")
            for end in ("from", "to"):
                if clip[end] not in words.index:
                    raise Invalid(f"{where}: there is no word {clip[end]} in source {clip['src']}")
            if words.index[clip["from"]] > words.index[clip["to"]]:
                raise Invalid(f"{where}: word {clip['from']} comes after {clip['to']}")
        if source["kind"] == "photo" and clip["in"] != 0:
            raise Invalid(f"{where}: a photo is counted from frame 0")
        if clip["id"] not in self.on_reel:
            return
        first, last = self.span(clip)
        if first >= last:
            raise Invalid(f"{where}: nothing would be left of it")
        if source["kind"] == "video" and (first < 0 or last > source["frames"]):
            raise Invalid(
                f"{where}: frames {first}..{last} are outside source {source['id']}, "
                f"which has {source['frames']}"
            )

    def _source(self, source_id: str, where: str) -> dict:
        if source_id not in self.sources:
            raise Invalid(f"{where}: there is no source {source_id}")
        if self.sources[source_id]["kind"] == "music":
            raise Invalid(f"{where}: source {source_id} is music, it has no picture")
        return self.sources[source_id]

    def _full_order(self) -> list[dict]:
        """Clips and cut pieces in one line, as they stood before anything was cut."""
        following: dict[str, dict] = {}
        for piece in self.data["dropped"]:
            if piece["after"] in following:
                raise Invalid(f"dropped: two pieces claim the place after {piece['after']}")
            following[piece["after"]] = piece

        def tail(place: str) -> Iterator[dict]:
            while place in following:
                piece = following.pop(place)
                yield piece
                place = piece["id"]

        order = list(tail("start"))
        for clip in self.data["clips"]:
            order.append(clip)
            order.extend(tail(clip["id"]))
        if following:
            raise Invalid(f"dropped: no place for the pieces after {', '.join(following)}")
        return order

    def _check_addresses(self) -> None:
        for scene in self.data["scenes"]:
            if isinstance(scene["at"], str):
                continue
            for part in parts_of(scene["at"]):
                self.check_part(part, f"scene {scene['id']}")
        for insert in self.data["inserts"]:
            where = f"insert {insert['id']}"
            source = self._source(insert["src"], where)
            if insert["in"] >= insert["out"]:
                raise Invalid(f"{where}: 'in' must be before 'out'")
            if source["kind"] == "photo" and insert["in"] != 0:
                raise Invalid(f"{where}: a photo is counted from frame 0")
            if source["kind"] == "video" and insert["out"] > source["frames"]:
                raise Invalid(f"{where}: source {source['id']} has only {source['frames']} frames")
            for part in parts_of(insert["at"]):
                self.check_part(part, where)
        cover = self.data.get("cover", {})
        if "at" in cover and cover["at"]["clip"] not in self.clips:
            raise Invalid(f"cover: there is no clip {cover['at']['clip']}")
        taken = set()
        for fix in self.data["captions"]["edits"]:
            if not fix["words"]:
                raise Invalid("captions: an edit needs at least one word")
            run = {"clip": fix["clip"], "from": fix["words"][0], "to": fix["words"][-1]}
            self.check_part(run, "captions")
            lo, hi = self.range_of(run)
            words = self.words_of(self.clips[fix["clip"]]).words[lo:hi]
            if [word.id for word in words] != fix["words"]:
                raise Invalid("captions: the words of an edit must stand side by side")
            for word in fix["words"]:
                if (fix["clip"], word) in taken:
                    raise Invalid(f"captions: word {word} of clip {fix['clip']} is edited twice")
                taken.add((fix["clip"], word))

    def check_part(self, part: dict, where: str) -> None:
        clip = self.clips.get(part["clip"])
        if clip is None:
            raise Invalid(f"{where}: there is no clip {part['clip']}")
        if "from" in clip and "from" not in part:
            raise Invalid(f"{where}: clip {clip['id']} is speech, its address is words")
        if "from" not in clip and "from" in part:
            raise Invalid(f"{where}: clip {clip['id']} has no words, its address is a frame")
        if "from" not in part:
            if part.get("to_frame", part["frame"] + 1) <= part["frame"]:
                raise Invalid(f"{where}: 'to_frame' must be after 'frame'")
            return
        index = self.words_of(clip).index
        first, last = index[clip["from"]], index[clip["to"]]
        for end in ("from", "to"):
            if not first <= index.get(part[end], -1) <= last:
                raise Invalid(f"{where}: word {part[end]} is not in clip {clip['id']}")
        if index[part["from"]] > index[part["to"]]:
            raise Invalid(f"{where}: word {part['from']} comes after {part['to']}")

    def _check_brief(self) -> None:
        brief = self.data["brief"]
        known = {*REEL_FIELDS, *self.clips}
        known.update(item["id"] for item in self.data["scenes"] + self.data["inserts"])
        for task in brief["tasks"]:
            where = f"task {task['id']}"
            if not task["quote"].strip() or task["quote"] not in brief["text"]:
                raise Invalid(f"{where}: the quote must be copied from the instruction exactly")
            if task["state"] == "failed" and not task.get("why", "").strip():
                raise Invalid(f"{where}: a failed task needs a reason in 'why'")
            for name in task["by"]:
                if name not in known:
                    raise Invalid(f"{where}: there is no {name}")

    # -- addresses

    def words_of(self, clip: dict) -> Transcript:
        return self._transcripts[clip["src"]]

    def span(self, clip: dict) -> tuple[int, int]:
        """Frames of the source that the clip shows, the manual shift included."""
        return clip["in"] + clip["trim"][0], clip["out"] + clip["trim"][1]

    def units(self, clip: dict) -> tuple[int, int]:
        """What the clip is addressed by, half-open: positions of words, or frames of the source."""
        if "from" in clip:
            index = self.words_of(clip).index
            return index[clip["from"]], index[clip["to"]] + 1
        return self.span(clip)

    def range_of(self, part: dict) -> tuple[int, int | None]:
        """The same units for a part of an address. No end means: till the end of the clip."""
        if "from" in part:
            index = self.words_of(self.clips[part["clip"]]).index
            return index[part["from"]], index[part["to"]] + 1
        return part["frame"], part.get("to_frame")

    def visible(self, at: list | dict) -> list[dict]:
        """The parts of an address that play in one go.

        Cut pieces are skipped. The run stops where the next part is no longer right behind the
        previous one: something else plays there now, and a scene never covers a foreign phrase.
        """
        run: list[dict] = []
        for part in parts_of(at):
            if part["clip"] not in self.on_reel:
                continue
            if run:
                before = run[-1]
                end = self.range_of(before)[1]
                touching = (
                    self.on_reel[part["clip"]] == self.on_reel[before["clip"]] + 1
                    and (end is None or end >= self.units(self.clips[before["clip"]])[1])
                    and self.range_of(part)[0] <= self.units(self.clips[part["clip"]])[0]
                )
                if not touching:
                    break
            run.append(part)
        return run

    def frames(self, at: Any) -> tuple[int, int] | None:
        """Frames of the finished reel for an address; None when it is not in the reel.

        "end" is the final card, the two seconds after the last clip. "start" is a point, (0, 0);
        how long a scene stays there depends on its words, see `scene_frames`.
        """
        if at == "start":
            return 0, 0
        if at == "end":
            return self.footage, self.footage + FINAL_CARD
        run = self.visible(at)
        if not run:
            return None
        first, last = self.clips[run[0]["clip"]], self.clips[run[-1]["clip"]]
        lo, hi = self.range_of(run[0])[0], self.range_of(run[-1])[1]
        if "from" in run[0]:
            lo = self.words_of(first).words[lo].shown[0]
        if "from" in run[-1]:
            hi = self.words_of(last).words[hi - 1].shown[1]
        elif hi is None:
            hi = self.span(last)[1]
        start, end = self._in_reel(first, lo), self._in_reel(last, hi)
        return (start, end) if start < end else None

    def scene_frames(self, scene: dict) -> tuple[int, int] | None:
        """A scene lives as long as its phrase; at the start as long as it takes to read it."""
        if scene["at"] == "start":
            hold = reading_time(scene["props"]) + ENTRANCE + EXIT
            return 0, min(max(hold, START_LEAST), START_MOST, self.footage)
        return self.frames(scene["at"])

    def insert_frames(self, insert: dict) -> tuple[int, int] | None:
        """An insert follows its phrase but never outlasts the piece of source it was given."""
        place = self.frames(insert["at"])
        if place is None:
            return None
        return place[0], min(place[1], place[0] + insert["out"] - insert["in"])

    def cover_frame(self) -> int | None:
        at = self.data.get("cover", {}).get("at")
        if at is None or at["clip"] not in self.on_reel:
            return None
        clip = self.clips[at["clip"]]
        first, last = self.span(clip)
        return self._in_reel(clip, at["frame"]) if first <= at["frame"] < last else None

    def _in_reel(self, clip: dict, source_frame: int) -> int:
        first, last = self.span(clip)
        return self.starts[clip["id"]] + min(max(source_frame, first), last) - first

    def layout(self) -> dict:
        """The whole reel in frames. `off` lists scenes and inserts that are not in the reel now."""
        clips = []
        for clip in self.data["clips"]:
            start, (first, last) = self.starts[clip["id"]], self.span(clip)
            clips.append({"id": clip["id"], "start": start, "end": start + last - first})
        off: list[str] = []

        def placed(
            items: list[dict], place: Callable[[dict], tuple[int, int] | None]
        ) -> list[dict]:
            found = []
            for item in items:
                frames = place(item)
                if frames is None:
                    off.append(item["id"])
                else:
                    found.append({"id": item["id"], "start": frames[0], "end": frames[1]})
            return found

        return {
            "rev": self.rev,
            "length": self.length,
            "clips": clips,
            "scenes": placed(self.data["scenes"], self.scene_frames),
            "inserts": placed(self.data["inserts"], self.insert_frames),
            "cover": self.cover_frame(),
            "off": off,
        }

    # -- the instruction

    def brief_gaps(self) -> list[str]:
        """Pieces of the instruction that no task quotes. Bare punctuation does not count, nor does
        the number of a point of a list at an end of a piece."""
        return [self.data["brief"]["text"][start:end] for start, end in self.gap_places()]

    def gap_places(self) -> list[tuple[int, int]]:
        """Where these pieces stand in the instruction.

        The text only ever grows at the end, so the first match is the place that was quoted.
        """
        text = self.data["brief"]["text"]
        covered = [False] * len(text)
        for task in self.data["brief"]["tasks"]:
            start = text.index(task["quote"])
            covered[start : start + len(task["quote"])] = [True] * len(task["quote"])
        points = _points(text)
        gaps, start = [], 0
        for i in range(len(text) + 1):
            if i == len(text) or covered[i]:
                a, b = _without_points(text, start, i, points)
                if _says(text[a:b]):
                    gaps.append((a, b))
                start = i + 1
        return gaps


# "2.", "2)", "b)" or a keycap, where a point of a list may begin, with something behind it: a
# space, or a word at once as in "2.Pauses", but not the rest of "2.5" or of "2.mp4".
_POINT = re.compile(
    r"(?<!\S)(?:(\d{1,2})(?:\.(?=\s|[A-Z][a-z]|[^\W\d_a-zA-Z])|\))|([a-zA-Zа-яА-Я])\)|(\d)\ufe0f?\u20e3)"
    r"(?=[^\S\n]*\S)"
)


def _points(text: str) -> list[tuple[int, int]]:
    """Where the numbers of the points of a list stand. "Not longer than 40." ends with a number
    too, so one counts only next to its neighbour, 1 before 2, or as the first one of a line.
    In doubt it is no point: a number too many is seen by the person, a lost one by nobody."""
    found = []
    for match in _POINT.finditer(text):
        before = text[: match.start()].rstrip(" \t")
        begins = not _says(before.rpartition("\n")[2])  # "- 1." and a pin before it too
        letter = match[2] and match[2].lower()
        number = ord(letter) if letter else int(match[1] or match[3])
        line = text.count("\n", 0, match.start())
        last, firm = before[-1:], True
        if not begins and match[0].endswith("."):
            # "Scenes: 1. People: 2." and "How many? 3." are answers as likely as points.
            firm = last not in ":?"
            if last not in '.;!…»”")?:' or last == ":" and number > 1:
                continue
        elif not begins and match[0].endswith(")"):
            if before.rfind("(") > before.rfind(")"):  # it closes "(shot 2)"
                continue
            # "Do 1) the title 2) the pauses", but not "as in point 2) and in point 3)"
            counted = [each[1] for each in found if each[5] == line]
            if last.isalnum() and (letter or number > 1 and number - 1 not in counted):
                continue
        first = begins and (letter in ("a", "а") if letter else number == 1)
        found.append((match.span(), number, firm, first, begins, line))
    out = []
    for i, (span, number, firm, first, begins, line) in enumerate(found):
        beside = [each for each in found[:i] if each[1] == number - 1]
        beside += [each for each in found[i + 1 :] if each[1] == number + 1]
        # In the middle of a line only a list of that very line goes on.
        if first or any((firm or each[2]) and (begins or each[5] == line) for each in beside):
            out.append(span)
    return out


def _says(text: str) -> bool:
    return any(char.isalnum() for char in text)


def _without_points(
    text: str, start: int, end: int, points: list[tuple[int, int]]
) -> tuple[int, int]:
    """The place from `start` to `end` without the points and the spaces at its ends."""
    inside = [(a, b) for a, b in points if a < end and b > start]
    for a, b in inside:
        if not _says(text[start:a]):
            start = min(b, end)
    for a, b in reversed(inside):
        if a >= start and not _says(text[b:end]):
            end = a
    piece = text[start:end]
    end = start + len(piece.rstrip())
    return min(end, start + len(piece) - len(piece.lstrip())), end


# --- the folder -------------------------------------------------------------------------------


class Project:
    """A project folder. Reading needs no lock; every write goes through `commit`."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.id = self.folder.name
        self._transcripts: dict[str, Transcript] = {}

    @classmethod
    def create(cls, root: Path, by: str, **fields: Any) -> Project:
        """A new empty project in the folder of projects. `fields` are lang, brand, layout."""
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        while True:
            project_id = f"r-{secrets.token_hex(2)}"
            if not (root / project_id).exists():
                break
        data = {
            "schema": SCHEMA,
            "id": project_id,
            "rev": 1,
            "ids": {},
            **fields,
            "sources": [],
            "clips": [],
            "dropped": [],
            "captions": {"edits": [], "highlight": True, "names": "official"},
            "scenes": [],
            "inserts": [],
            "brief": {"text": "", "tasks": []},
        }
        # Built aside and moved into place whole: a half-made project never appears in the list.
        draft = cls(root / f".new-{project_id}")
        try:
            Reel(data, draft.transcript)
        except Invalid as error:
            raise ProjectError(str(error)) from error
        (draft.folder / "history").mkdir(parents=True)
        (draft.folder / "transcripts").mkdir()
        draft._write_revision(data, by, request=None, result=None, same_as=1)
        _patiently(lambda: os.rename(draft.folder, root / project_id))
        return cls(root / project_id)

    @classmethod
    def open(cls, root: Path, project_id: str) -> Project:
        if not re.fullmatch(r"r-[0-9a-f]{4,32}", project_id):
            raise NotFound(f"{project_id!r} is not a project id.")
        folder = Path(root) / project_id
        if not folder.is_dir():
            raise NotFound(f"There is no project {project_id}.")
        return cls(folder)

    # -- reading

    def load(self) -> Reel:
        """The current revision."""
        try:
            return self._reel(_decode(_patiently((self.folder / "reel.json").read_bytes)))
        except (OSError, ValueError) as error:
            raise BrokenProject(
                f"Project {self.id} cannot be read: {error}. "
                "Its revisions are kept: reelsmaker_open brings the last good one back."
            ) from error

    def revision(self, rev: int) -> Reel:
        """A revision that no later edit can change: what a render works from."""
        if rev > self.load().rev:
            raise NotFound(f"Project {self.id} has no revision {rev}.")
        return self._reel(self.entry(rev)["reel"])

    def origin(self, rev: int) -> int:
        """The revision whose edit `rev` shows: files are named by it."""
        while (same := self.entry(rev)["same_as"]) != rev:
            rev = same
        return rev

    def last_change(self, rev: int) -> int:
        """The revision that brought the edit of `rev`; after it there was only paperwork. 1 when
        nothing has been changed."""
        edit = self.origin(rev)
        while rev > 1 and self.origin(rev - 1) == edit:
            rev -= 1
        return rev

    def entry(self, rev: int) -> dict:
        """The record of a revision: rev, by, time, request, result, same_as and the whole reel.

        `same_as` is the number itself when the revision changed the edit; otherwise an earlier
        revision with the same edit: the one before for paperwork, the restored one for an undo.
        """
        path = self._history_path(rev)
        if not path.exists():
            raise NotFound(f"Project {self.id} has no revision {rev}.")
        try:
            entry = _decode(_patiently(path.read_bytes))
            if entry["rev"] != rev or entry["reel"]["rev"] != rev:
                raise Invalid("the number does not match")
            return entry
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise BrokenProject(f"Revision {rev} of {self.id} cannot be read: {error}") from error

    def transcript(self, transcript_id: str) -> Transcript:
        if transcript_id not in self._transcripts:
            path = self.folder / "transcripts" / f"{transcript_id}.json"
            self._transcripts[transcript_id] = read_transcript(path)
        return self._transcripts[transcript_id]

    def _reel(self, data: Any) -> Reel:
        try:
            reel = Reel(data, self.transcript)
        except schema.Unknown as error:  # and never rolled back to an older revision
            raise UnknownSchema(
                f"Project {self.id} was written by a newer version of the plugin ({error}). It is "
                "whole: ask the person to restart Hermes, which still runs the old one."
            ) from error
        if data["id"] != self.id:
            raise Invalid(f"the file belongs to project {data['id']}")
        return reel

    def _history_path(self, rev: int) -> Path:
        return self.folder / "history" / f"{rev:06d}.json"

    # -- writing

    def write_transcript(self, words: Iterable[tuple]) -> str:
        """Store (text, start, end) in seconds as a new transcript and return its id.

        A word may carry two more values, the frames `first` and `last` between which the sound
        lets it be cut out (see `Word`). They come from `speech.edges`.

        A transcript is never rewritten: the numbers of its words are addresses.
        """
        items = [
            {"id": f"w{i}", "text": text, "start": start, "end": end}
            | ({"cut": list(cut)} if cut else {})
            for i, (text, start, end, *cut) in enumerate(words, 1)
        ]
        try:
            _parse_words(items)
        except Invalid as error:
            raise BrokenTranscript(f"The transcript was not saved: {error}") from error
        with self._lock():
            folder = self.folder / "transcripts"
            number = 1 + max((int(path.stem[1:]) for path in folder.glob("t*.json")), default=0)
            _write(folder / f"t{number}.json", {"words": items})
        return f"t{number}"

    def commit(
        self,
        base_rev: int,
        by: str,
        request: Any,
        change: Callable[[Reel], tuple[dict, dict, int | None]],
    ) -> dict:
        """Turn revision `base_rev` into the next one, or refuse and leave everything as it is.

        `change` gets the current reel and returns the new data, a result to report and, for an
        undo, the number of the revision whose edit comes back. `request` is stored with the
        revision: when the same command arrives again because its answer was lost, the answer is
        given once more and the edit is not applied twice. `taken_back` in it says that somebody
        has undone the edit since.
        """
        if by not in AUTHORS:
            raise ProjectError(f"The author must be one of {', '.join(AUTHORS)}.")
        with self._lock():
            reel = self.load()
            if reel.rev != base_rev:
                return self._answer_again(base_rev, by, request, reel.rev)
            data, result, same_as = change(reel)
            data = {**data, "rev": reel.rev}
            if data == reel.data:
                return {**result, "rev": reel.rev, "repeated": False, "unchanged": True}
            data["rev"] = reel.rev + 1
            result = {**result, "rev": data["rev"]}
            if same_as is None:
                same = montage(data) == montage(reel.data)
                same_as = reel.rev if same else data["rev"]
            self._write_revision(data, by, request, result, same_as)
            return {**result, "repeated": False, "unchanged": False}

    def _answer_again(self, base_rev: int, by: str, request: Any, rev: int) -> dict:
        since = [self.entry(number) for number in range(max(base_rev, 0) + 1, rev + 1)]
        if since and base_rev >= 1 and (since[0]["by"], since[0]["request"]) == (by, request):
            gone = self._taken_back(since)
            again = {**since[0]["result"], "repeated": True, "unchanged": False}
            return {**again, **({"taken_back": gone} if gone else {})}
        authors = ", ".join(f"{entry['rev']} by {entry['by']}" for entry in since)
        raise Conflict(
            f"Nothing was changed: the edit was made for revision {base_rev}, the project is at "
            f"{rev}{f' (since then: {authors})' if authors else ''}. Read the project again and "
            "repeat the edit if it still makes sense.",
            base_rev,
            rev,
        )

    @staticmethod
    def _taken_back(since: list[dict]) -> dict | None:
        """Whether the edit of the first of these revisions is not in the last one any more: the
        undo that took it back, {rev, by}."""
        first = since[0]["rev"]
        if since[0]["same_as"] != first:  # no undo takes the instruction back
            return None
        has, gone = {first: True}, None
        for entry in since[1:]:
            rev, same = entry["rev"], entry["same_as"]
            has[rev] = has.get(rev - 1 if same == rev else same, False)
            if has[rev - 1] and not has[rev]:
                gone = {"rev": rev, "by": entry["by"]}
        return None if has[since[-1]["rev"]] else gone

    def _write_revision(
        self, data: dict, by: str, request: Any, result: dict | None, same_as: int
    ) -> None:
        # The revision goes first. Until reel.json is replaced it does not count, and the next
        # edit writes over it; once reel.json is replaced its snapshot is certain to exist.
        _write(
            self._history_path(data["rev"]),
            {
                "rev": data["rev"],
                "by": by,
                "time": datetime.now(UTC).isoformat(timespec="seconds"),
                "same_as": same_as,
                "request": request,
                "result": result,
                "reel": data,
            },
        )
        _write(self.folder / "reel.json", data)

    def recover(self) -> Reel:
        """Bring back the newest readable revision when reel.json is damaged.

        The damaged file is kept next to it as reel.broken.json. A healthy project is not touched.
        """
        with self._lock():
            with contextlib.suppress(BrokenProject):
                return self.load()
            current = self.folder / "reel.json"
            for path in sorted((self.folder / "history").glob("*.json"), reverse=True):
                try:
                    reel = self._reel(self.entry(int(path.stem))["reel"])
                except (BrokenProject, ValueError):
                    continue
                if current.exists():
                    _patiently(lambda: os.replace(current, self.folder / "reel.broken.json"))
                _write(current, reel.data)
                return reel
        raise BrokenProject(f"Project {self.id} has no readable revision left.")

    @contextlib.contextmanager
    def _lock(self) -> Iterator[None]:
        """One writer at a time, across processes. The system frees the lock if its owner dies."""
        with open(self.folder / "project.lock", "a+b") as file:
            deadline = time.monotonic() + LOCK_TIMEOUT
            while not _try_lock(file.fileno()):
                if time.monotonic() > deadline:
                    raise Busy(f"Project {self.id} is being changed by someone else, try again.")
                time.sleep(0.02)
            try:
                yield
            finally:
                _unlock(file.fileno())


if os.name == "nt":
    import msvcrt

    def _try_lock(handle: int) -> bool:
        os.lseek(handle, 0, os.SEEK_SET)
        try:
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def _unlock(handle: int) -> None:
        os.lseek(handle, 0, os.SEEK_SET)
        msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(handle: int) -> bool:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False

    def _unlock(handle: int) -> None:
        fcntl.flock(handle, fcntl.LOCK_UN)


def _patiently(action: Callable[[], Any]) -> Any:
    """Windows refuses to replace a file that someone is reading, and to read one that is being
    replaced. Both last for milliseconds, so wait them out. Elsewhere the refusal is real."""
    deadline = time.monotonic() + 3.0
    while True:
        try:
            return action()
        except PermissionError:
            if os.name != "nt" or time.monotonic() > deadline:
                raise
            time.sleep(0.01)


def _write(path: Path, value: Any) -> None:
    """Replace the file in one step: after a crash it holds either the old content or the new."""
    content = json.dumps(value, ensure_ascii=False, indent=1, allow_nan=False).encode("utf-8")
    draft = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(draft, "wb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    _patiently(lambda: os.replace(draft, path))
    if os.name != "nt":
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def _decode(content: bytes) -> Any:
    def refuse(name: str) -> None:
        raise ValueError(f"{name} is not a number")

    return json.loads(content.decode("utf-8"), parse_constant=refuse)
