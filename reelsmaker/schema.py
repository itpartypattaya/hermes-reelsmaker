"""The shape of reel.json, schema 1, and the checks its fields go through.

A check takes a value and the name of its place, and raises Invalid when the value does not fit.
Everything that comes into a project passes them once: a file from the disk, the arguments of an
edit and its outcome. Code after that trusts the data. Checks that need several fields at once
(does this word exist, does this clip) are in `project.Reel`.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any

from .letters import SIGN

SCHEMA = 1

# What a task of the instruction may point at besides the ids of clips, scenes and inserts.
REEL_FIELDS = ("lang", "brand", "layout", "max_frames", "captions", "cover", "music", "color")


class Invalid(ValueError):
    """Data that does not describe a reel. Callers turn it into a ProjectError."""


class Unknown(Invalid):
    """A field that is not known here: a typo in an edit, a newer plugin in a stored reel."""


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def whole(value: Any, where: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise Invalid(f"{where}: expected a whole number, got {value!r}")


def frame(value: Any, where: str) -> None:
    whole(value, where)
    if value < 0:
        raise Invalid(f"{where}: a frame cannot be negative")


def text(value: Any, where: str) -> None:
    if not isinstance(value, str):
        raise Invalid(f"{where}: expected text, got {value!r}")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise Invalid(f"{where}: the text holds half of a character") from None


def matching(pattern: str, what: str) -> Callable[[Any, str], None]:
    compiled = re.compile(pattern)

    def check(value: Any, where: str) -> None:
        if not isinstance(value, str) or not compiled.fullmatch(value):
            raise Invalid(f"{where}: expected {what}, got {value!r}")

    return check


ident = matching(r"[a-z]{1,8}[0-9]{1,9}", "an id like c7")
name = matching(r"[a-z0-9][a-z0-9_-]{0,63}", "a short lowercase name")
sha256 = matching(r"[0-9a-f]{64}", "a sha256 in hex")


def one_of(*allowed: Any) -> Callable[[Any, str], None]:
    def check(value: Any, where: str) -> None:
        if isinstance(value, bool) or value not in allowed:
            raise Invalid(f"{where}: expected one of {', '.join(map(str, allowed))}, got {value!r}")

    return check


def list_of(check_item: Callable[[Any, str], None]) -> Callable[[Any, str], None]:
    def check(value: Any, where: str) -> None:
        if not isinstance(value, list):
            raise Invalid(f"{where}: expected a list")
        for i, item in enumerate(value):
            check_item(item, f"{where}[{i}]")

    return check


def each(check: Callable[[Any, str], None]) -> Callable[[Any, str], None]:
    """{any name: what passes `check`}"""

    def check_all(value: Any, where: str) -> None:
        obj(value, where)
        for key, item in value.items():
            check(item, f"{where}.{key}")

    return check_all


def obj(value: Any, where: str) -> None:
    if not isinstance(value, dict):
        raise Invalid(f"{where}: expected an object")


def counters(value: Any, where: str) -> None:
    """The last number given out for each kind of id, {"c": 12, "g": 2}."""
    obj(value, where)
    for prefix, last in value.items():
        matching(r"[a-z]{1,8}", "letters of an id")(prefix, where)
        frame(last, f"{where}.{prefix}")


def shape(required: dict, optional: dict | None = None) -> Callable[[Any, str], None]:
    """An object with these fields and no others: an unknown field is a typo, not a wish."""
    optional = optional or {}

    def check(value: Any, where: str) -> None:
        obj(value, where)
        for name in value:
            if name not in required and name not in optional:
                raise Unknown(f"{where}: unknown field {name!r}")
        for name, check_field in required.items():
            if name not in value:
                raise Invalid(f"{where}: field {name!r} is missing")
            check_field(value[name], f"{where}.{name}")
        for name, check_field in optional.items():
            if name in value:
                check_field(value[name], f"{where}.{name}")

    return check


def inner_path(value: Any, where: str) -> None:
    """A path inside the project folder, written the same way on every system."""
    text(value, where)
    parts = value.split("/")
    if "\\" in value or ":" in value or any(part in ("", ".", "..") for part in parts):
        raise Invalid(f"{where}: expected a path inside the project like sources/s1.mp4")


def pair_of(check_item: Callable[[Any, str], None]) -> Callable[[Any, str], None]:
    def check(value: Any, where: str) -> None:
        list_of(check_item)(value, where)
        if len(value) != 2:
            raise Invalid(f"{where}: expected two values")

    return check


def zoom(value: Any, where: str) -> None:
    if not is_number(value) or value < 1:
        raise Invalid(f"{where}: expected a zoom of 1 or more, got {value!r}")


def closeness(value: Any, where: str) -> None:
    zoom(value, where)
    if value > 2:
        raise Invalid(f"{where}: closer than 2 the picture falls apart, got {value!r}")


def loudness(value: Any, where: str) -> None:
    number(value, where)
    if not -60 <= value <= 0:
        raise Invalid(f"{where}: the level goes from -60 to 0 dB, got {value!r}")


def number(value: Any, where: str) -> None:
    if not is_number(value):
        raise Invalid(f"{where}: expected a number, got {value!r}")


def flag(value: Any, where: str) -> None:
    if not isinstance(value, bool):
        raise Invalid(f"{where}: expected true or false, got {value!r}")


WORDS_PART = shape({"clip": ident, "from": ident, "to": ident})
FRAMES_PART = shape({"clip": ident, "frame": frame}, {"to_frame": frame})
POINT = shape({"clip": ident, "frame": frame})


def part(value: Any, where: str) -> None:
    obj(value, where)
    (WORDS_PART if "from" in value or "to" in value else FRAMES_PART)(value, where)


def clip_address(value: Any, where: str) -> None:
    """One part, or several in order when the phrase runs over a joint between clips."""
    if isinstance(value, list) and value:
        list_of(part)(value, where)
    else:
        part(value, where)


def address(value: Any, where: str) -> None:
    if value not in ("start", "end"):
        clip_address(value, where)


def tone(value: Any, where: str) -> None:
    whole(value, where)
    if not -100 <= value <= 100:
        raise Invalid(f"{where}: goes from -100 to 100, 0 is as filmed, got {value!r}")


# What each means is told in `color.py`. `auto`: chosen by what the film itself needs.
COLOR = {"auto": flag, "warmth": tone, "tint": tone}
COLOR |= {"saturation": tone, "brightness": tone, "contrast": tone}
LOOK = {
    # `over`: the frames of the source that the zoom was made for. A divided clip keeps them, so
    # its second half goes on from where the first one stopped.
    "camera": shape({}, {"zoom": pair_of(zoom), "focus": name, "over": pair_of(whole)}),
    "fit": one_of("cover", "contain"),
    "move": one_of("none", "push"),
    "sound": one_of("on", "off"),
    "color": shape({}, COLOR),
    "speed": one_of(1),
}
CLIP = {"id": ident, "src": ident, "in": frame, "out": frame, "trim": pair_of(whole)}
CLIP_OPTIONAL = {"from": ident, "to": ident, **LOOK}
TASK_CHECKS = one_of("code", "look", "person")
# `skipped`: the person does not need it any more.
TASK_STATES = one_of("todo", "done", "failed", "recheck", "skipped")
# `accent`: the word of its own text that stands out, see `accent_at`.
COVER = shape({}, {"at": POINT, "text": text, "small": text, "accent": text})
# `at`: the frame of the reel where the music comes in. `skip`: how much of the track goes by
# unheard before that, in frames.
MUSIC = shape({"file": inner_path}, {"level": number, "at": frame, "skip": frame})
LAYOUT = one_of("full", "framed")

REEL = shape(
    {
        "schema": one_of(SCHEMA),
        "id": matching(r"r-[0-9a-f]{4,32}", "a project id like r-7f3a"),
        "rev": frame,
        "ids": counters,
        "sources": list_of(
            shape(
                {
                    "id": ident,
                    "file": inner_path,
                    "sha256": sha256,
                    "kind": one_of("video", "photo", "music"),
                },
                {"frames": frame, "transcript": ident},
            )
        ),
        "clips": list_of(shape(CLIP, CLIP_OPTIONAL)),
        "dropped": list_of(shape({**CLIP, "after": name}, {**CLIP_OPTIONAL, "why": text})),
        "captions": shape(
            {
                "edits": list_of(
                    # `auto`: made by the lists of names and not by a hand, see spelling.py.
                    shape({"clip": ident, "words": list_of(ident), "text": text}, {"auto": flag})
                )
            },
            # `highlight`: the word that is said now is marked. A reel without the field was made
            # before there was one, and its words come one by one in one colour.
            # `names`: how they are written; without it, as in older reels, as they are heard.
            # `meant`: what the person has answered about a word that may be a name or not.
            {
                "style": name,
                "highlight": flag,
                "names": one_of("official", "russian", "heard"),
                "meant": each(flag),
            },
        ),
        "scenes": list_of(shape({"id": ident, "type": name, "at": address, "props": obj})),
        "inserts": list_of(
            shape(
                {"id": ident, "src": ident, "in": frame, "out": frame, "at": clip_address},
                {name: LOOK[name] for name in ("fit", "move", "sound", "color")},
            )
        ),
        "brief": shape(
            {
                "text": text,
                "tasks": list_of(
                    shape(
                        {
                            "id": ident,
                            "quote": text,
                            "check": TASK_CHECKS,
                            "state": TASK_STATES,
                            "by": list_of(name),
                        },
                        # `agreed`: the person has said that it is done, so no edit sends it back.
                        {"why": text, "agreed": flag},
                    )
                ),
            }
        ),
    },
    {
        "lang": name,
        "brand": name,
        "layout": LAYOUT,
        "max_frames": frame,
        "cover": COVER,
        "music": MUSIC,
        "color": LOOK["color"],
        # false: no word stands out in the hook and on the cover, whatever has been chosen there.
        "accent": flag,
    },
)


# --- scenes -----------------------------------------------------------------------------------


def lines(most: int) -> Callable[[Any, str], None]:
    """A text of a title: up to `most` lines, divided by the writer where they read best."""

    def check(value: Any, where: str) -> None:
        text(value, where)
        if not value.strip():
            raise Invalid(f"{where}: the text is empty")
        if len(value.strip().split("\n")) > most:
            raise Invalid(f"{where}: at most {most} lines")
        if len(value) > 60 * most:
            raise Invalid(f"{where}: too long to be read, {60 * most} letters at most")

    return check


def bare(word: str) -> str:
    """A word as it is compared: without the marks around it, and however it is written."""
    word = word.lower().translate({ord("ё"): "е", ord("’"): "'"})
    letters = [i for i, char in enumerate(word) if char.isalnum()]
    return word[letters[0] : letters[-1] + 1] if letters else ""


def accent_at(props: dict) -> int | list | None:
    """Which word of the text stands out, counted from 0; None when it is not there. In a line
    without spaces it is a part of a word: [the number of the word, the part as the text has it]."""
    accent = str(props.get("accent") or "")  # scenes of a file have not been checked
    wanted, words = bare(accent), str(props.get("text", "")).split()
    said = [bare(word) for word in words]
    if wanted and wanted in said:
        return said.index(wanted)
    if SIGN.search(wanted):
        # Not `bare`: it would take the last vowel or tone of a Thai word for a mark.
        part = [i for i, char in enumerate(accent) if char.isalnum() or SIGN.match(char)]
        same = re.compile(re.escape(accent[part[0] : part[-1] + 1]), re.IGNORECASE)
        for i, word in enumerate(words):
            if found := same.search(word):
                return [i, found[0]]
    return None


def accented(props: dict, where: str) -> None:
    if "accent" in props and accent_at(props) is None:
        raise Invalid(
            f"{where}.accent: “{props['accent']}” is not a word of the text, name one word of it"
        )


def cover_accent(data: dict) -> int | list | None:
    """The word of the cover that stands out: its own, or the one of the hook when the cover says
    it too."""
    if data.get("accent") is False:
        return None
    cover = data.get("cover", {})
    hooks = [scene["props"] for scene in data["scenes"] if scene["type"] == "hook"]
    for props in (cover, *hooks):
        found = accent_at({"text": cover.get("text", ""), "accent": props.get("accent")})
        if found is not None:
            return found
    return None


def _hook(value: Any, where: str) -> None:
    _HOOK(value, where)
    accented(value, where)


PLACE = one_of("top", "bottom")
_HOOK = shape({"text": lines(3)}, {"small": lines(1), "place": PLACE, "accent": text})
# Kinds of scenes and what each is made of. An edit is checked against it; a file is not, so that
# a project of another version opens, and the renderer names what it cannot draw.
SCENES = {
    # The promise at the beginning, large, instead of the captions.
    "hook": _hook,
    # A short note over a phrase; the captions go on.
    "title": shape({"text": lines(2)}, {"place": PLACE}),
    # The card after the last frame.
    "cta": shape({"text": lines(4)}, {"small": lines(2), "logo": flag}),
}


def scene(value: dict, where: str) -> None:
    kind, at = value["type"], value["at"]
    if kind not in SCENES:
        raise Invalid(f"{where}: there is no scene {kind!r}, use {', '.join(SCENES)}")
    if (kind == "cta") != (at == "end"):
        raise Invalid(
            f"{where}: a cta stands at 'end', after the last frame, and nothing else does"
        )
    SCENES[kind](value["props"], f"{where}.props")


def montage(data: dict) -> dict:
    """The edit itself: what an undo takes back and what tasks are checked against.

    Files, the instruction with its marks and the numbering of ids are not a part of it.
    """
    apart = ("schema", "id", "rev", "ids", "sources", "brief")
    return {name: value for name, value in data.items() if name not in apart}


def parts_of(at: Any) -> list[dict]:
    return at if isinstance(at, list) else [at]
