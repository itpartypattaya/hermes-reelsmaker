"""What is written in the picture, in which font, and the words of the captions with their time.

Only the standard library here: the tools of the chat read it inside Hermes.
"""

from __future__ import annotations

import difflib
import re
from pathlib import Path

from . import letters, noto
from .brand import Look, home_of
from .project import FPS, Project, Reel
from .schema import Invalid, bare
from .schema import scene as check_scene

SAID = re.compile(r"[^\W_]|[%$€£₽№&+@#]")  # what a voice says of a text; the rest are marks


def no_scene(scene: dict) -> str:
    """Why a scene cannot be drawn. A file is not checked for it: older ones have to open."""
    try:
        check_scene(scene, scene["id"])
        return ""
    except Invalid as error:
        return str(error)


def more_fonts(project: Project, reel: Reel, look: Look) -> dict[str, Path]:
    """{name on the page: file} of the Noto fonts that are here and that this reel needs."""
    home = home_of(project)
    here = noto.installed(home)
    if not here:
        return {}
    needed = noto.lacking(
        [(path, text) for path, _, _, text in texts_of(reel, look)], reel.data.get("lang"), home
    )
    return {noto.family(name): noto.path_of(home, name) for name in needed if name in here}


def texts_of(reel: Reel, look: Look) -> list[tuple[Path, str, int | None, str]]:
    """(its font, id, moment, text) of everything that will be written in the picture."""
    heading, body = look.fonts["heading"], look.fonts["body"]
    out: list[tuple[Path, str, int | None, str]] = []
    for scene in reel.data["scenes"]:
        place, props = reel.scene_frames(scene), scene["props"]
        if place is None or place[0] >= place[1] or no_scene(scene):
            continue
        small = body if scene["type"] == "cta" else heading
        for font, name in ((heading, "text"), (small, "small")):
            if props.get(name):
                out.append((font, scene["id"], place[0], props[name]))
    cover = reel.data.get("cover", {})
    if cover.get("text", "").strip():  # without it no cover is drawn
        rows = [(heading, "cover", None, cover.get(name)) for name in ("text", "small")]
        out += [row for row in rows if row[3]]
    if style_of(reel, look) == "plate":
        words = caption_words(reel)
        out += [(body, "captions", int(word["start"] * FPS), word["text"]) for word in words]
    return out


def style_of(reel: Reel, look: Look) -> str:
    return reel.data["captions"].get("style") or look.data.get("style") or "plate"


def caption_words(reel: Reel) -> list[dict]:
    """The words on screen with their time in the reel, the person's corrections applied."""
    out = []
    for number, clip in enumerate(reel.data["clips"]):
        if "from" not in clip:
            continue
        words = reel.words_of(clip).words
        lo, hi = reel.units(clip)
        first, last = reel.span(clip)
        shift = reel.starts[clip["id"]] - first
        fixes = {
            fix["words"][0]: fix
            for fix in reel.data["captions"]["edits"]
            if fix["clip"] == clip["id"]
        }

        def at(frame: int, first: int = first, last: int = last, shift: int = shift) -> float:
            return (min(max(frame, first), last) + shift) / FPS

        i, before = lo, ""
        while i < hi:
            fix = fixes.get(words[i].id)
            count = len(fix["words"]) if fix else 1
            heard = [(w.text, at(w.shown[0]), at(w.shown[1])) for w in words[i : i + count]]
            i += count
            if heard[-1][2] <= heard[0][1]:  # a shift by hand has taken it all out of the clip
                continue
            written = letters.pieces(fix["text"]) if fix else []
            shown = _timed(heard, [text for text, _ in written]) if fix else heard
            for k, (text, start, end) in enumerate(shown):
                row = {"text": text, "start": round(start, 4), "end": round(end, 4), "seg": number}
                # Inside a correction a space stands where the person has put it.
                if written[k][1] if k else letters.together(before, text):
                    row["glue"] = True
                before = text
                if not SAID.search(text):
                    row["mute"] = True
                out.append(row)
    return out


def _timed(heard: list[tuple], written: list[str]) -> list[tuple]:
    """When each word of a correction is said. A word that was only spelled otherwise keeps its
    time; where their number has changed, the new ones share the time of the old by letters, and a
    word that was put in shares with its neighbour. Marks alone take no time."""
    if not written:
        return []
    said = [word for word in written if SAID.search(word)] or written
    match = difflib.SequenceMatcher(
        None, [bare(word) for word, _, _ in heard], [bare(word) for word in said], autojunk=False
    )
    groups: list[list[int]] = []  # [first, last) of the words heard and of the words written
    for kind, a, b, c, d in match.get_opcodes():
        if kind == "delete":
            continue
        if b - a == d - c:
            groups += [[a + k, a + k + 1, c + k, c + k + 1] for k in range(b - a)]
        elif kind == "replace":
            groups.append([a, b, c, d])
        elif groups:
            groups[-1][3] = d
    groups[0][2] = 0  # what was put in before the first word
    times = []
    for a, b, c, d in groups:
        start, end = heard[a][1], heard[b - 1][2]
        letters = [max(1, len(SAID.findall(word))) for word in said[c:d]]
        for k in range(d - c):
            before, share = sum(letters[:k]), letters[k]
            step = (end - start) / sum(letters)
            times.append((start + before * step, start + (before + share) * step))
    out, k = [], 0
    for word in written:
        if k < len(said) and word == said[k]:
            out.append((word, *times[k]))
            k += 1
        else:
            silent = times[k - 1][1] if k else times[0][0]
            out.append((word, silent, silent))
    return out
