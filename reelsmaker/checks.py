"""What a person would point a finger at, found before they see it.

`written` knows the project alone: numbers from nowhere, words said twice at a joint, too little
time to read. `drawn` also has what the page has really drawn, and looks where it stands: on a
face, under the buttons of an app, in letters the font does not have.

A finding is {"code", "text", "at", "ids", "what"}: words for the agent to pass on, the moment in
the reel in frames, what it is about and the words in question. It stops nothing: the person may
want exactly that.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import brand, color, faces, framing, noto
from .fonts import BadFont, missing
from .letters import SIGN, SIGNS, joined, size
from .project import ENTRANCE, EXIT, FPS, Project, Reel, reading_time
from .repeats import tokens
from .schema import SCENES
from .texts import more_fonts, texts_of

EDGE = 20  # px a text may come near to a face before it is said to touch it
SAFE = (40, 240, 980, 1510)  # what the interface of the apps leaves free: left, top, right, bottom
MOST, MOST_SIGNS = 8, 24  # words compared at a joint, or signs where nothing divides the words
NAMES = {"hook": "the hook", "title": "a title", "cta": "the final card", "cover": "the cover"}
NAMES["captions"] = "the captions"

SMALL = """zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen
fifteen sixteen seventeen eighteen nineteen""".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
ENGLISH = {word: n for n, word in enumerate(SMALL)}
ENGLISH |= {word: 10 * n for n, word in enumerate(TENS, 2)}
FIRST = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
STEMS = ("перв", "втор", "трет", "четверт", "пят", "шест", "седьм", "восьм", "девят", "десят")
ORDINAL = re.compile(rf"({'|'.join(STEMS)})(ый|ой|ий|ая|ое|ье|ья|ую|ью|ого|ьего|ей|ьей|ые|ьи|ых)")


def finding(code: str, text: str, at: int | None, ids: Iterable[str] = (), what: str = "") -> dict:
    return {"code": code, "text": text, "at": at, "ids": list(ids), "what": what}


def _clock(frame: int) -> str:
    return f"{frame // FPS // 60}:{frame // FPS % 60:02d}"


# --- the project alone ------------------------------------------------------------------------


def written(project: Project, reel: Reel, look: brand.Look | None = None) -> list[dict]:
    look = look or brand.Look(project, reel.data.get("brand"))
    out = []
    if look.trouble:
        out.append(finding("brand", look.trouble, None))
    out += _numbers(project, reel, look)
    out += _joints(reel)
    out += _time_to_read(reel)
    out += _forbidden(reel, look)
    out += _people(project, reel, brand.layout_of(project, reel, look))
    out += _light(project, reel)
    out += _music(reel)
    out += _other_writing(project, reel, look)
    return out


def _other_writing(project: Project, reel: Reel, look: brand.Look) -> list[dict]:
    """Chinese, Thai and others in a font without them, and a font to download that has them."""
    texts = texts_of(reel, look)
    out = []
    for name, signs in _to_offer(project, reel, texts).items():
        found = [
            (where, at)
            for path, where, at, text in texts
            if (here := "".join(c for c in text if c in signs)) and noto.lost_in(path, here)
        ]
        some = " ".join(signs[:5]) + (" and others" if len(signs) > 5 else "")
        text = (
            f"The font has no {some}: they are drawn with whatever font this machine has, or as "
            f"empty boxes. There is {noto.offered(name)}, once. Tell the person this and ask; only "
            f"after a yes call reelsmaker_make what=setup font={name}, then make the draft again. "
            "After a no leave it so."
        )
        at = min((at for _, at in found if at is not None), default=None)
        ids = dict.fromkeys(where for where, _ in found)
        out.append(finding("other_writing", text, at, ids, some.partition(" and")[0]))
    return out


def _to_offer(project: Project, reel: Reel, texts: list) -> dict[str, str]:
    """{Noto font that is not here: the characters that wait for it}."""
    home = brand.home_of(project)
    here = noto.installed(home)
    needed = noto.lacking([(path, text) for path, _, _, text in texts], reel.data.get("lang"), home)
    return {name: signs for name, signs in needed.items() if name not in here}


def _on_screen(reel: Reel) -> list[tuple[str, str, int | None, str]]:
    """(id, kind, moment, text) of all that somebody has written for this reel."""
    out = []
    for scene in reel.data["scenes"]:
        place = reel.scene_frames(scene)
        if place and scene["type"] in SCENES:
            texts = [str(scene["props"].get(name, "")) for name in ("small", "text")]
            out.append((scene["id"], scene["type"], place[0], " ".join(filter(None, texts))))
    cover = reel.data.get("cover", {})
    if cover.get("text"):
        out.append(("cover", "cover", None, f"{cover.get('small', '')} {cover['text']}".strip()))
    for fix in reel.data["captions"]["edits"]:
        if fix.get("auto"):  # another spelling of what was said: the 2 of B2B is no number
            continue
        words = {"clip": fix["clip"], "from": fix["words"][0], "to": fix["words"][-1]}
        if place := reel.frames(words):
            out.append((fix["clip"], "captions", place[0], fix["text"]))
    return [(name, kind, at, " ".join(text.split())) for name, kind, at, text in out]


def numbers(text: str) -> set[str]:
    """Numbers as digits, whether written so or said in words, in Russian or in English."""
    text = text.lower().replace("ё", "е")
    found = {re.sub(r"[^\d.:]", "", word.replace(",", ".")) for word in tokens(text)}
    for word in re.findall(r"[^\W\d_]+", text):
        if said := ORDINAL.fullmatch(word):
            found.add(str(STEMS.index(said[1]) + 1))
        elif word in FIRST:
            found.add(str(FIRST.index(word) + 1))
    total, part = 0, None  # "two thousand five hundred and six"
    for word in [*re.findall(r"[^\W\d_]+|[^\w\s-]", text), "."]:
        if word in ENGLISH:
            part = (part or 0) + ENGLISH[word]
        elif word == "hundred":
            part = (part or 1) * 100
        elif word == "thousand":
            total, part = (part or 1) * 1000, 0
        elif part is not None and word != "and":
            found.add(str(total + part))
            total, part = 0, None
    return found - {""}


def _numbers(project: Project, reel: Reel, look: brand.Look) -> list[dict]:
    """A number on the screen comes from the speech, the instruction or the brand."""
    known = [reel.data["brief"]["text"], *look.data.get("contacts", [])]
    known += look.data.get("cta", {}).values()
    for source in reel.data["sources"]:
        if "transcript" in source:
            words = project.transcript(source["transcript"]).words
            known.append(joined(word.text for word in words))
    if slug := reel.data.get("brand"):
        known.append(brand.rules(look.place.parent.parent, slug) if not look.trouble else "")
    sure = numbers(" ".join(known))
    out = []
    for name, kind, at, text in _on_screen(reel):
        strange = sorted(numbers(text) - sure)
        if "1" in strange and "1" not in text:
            strange.remove("1")  # "one of us" counts nothing
        if strange:
            said = (
                f"{NAMES[kind].capitalize()} “{text}” has {', '.join(strange)}: neither the speech "
                "nor the instruction says so. Ask the person or take it out."
            )
            out.append(finding("number", said, at, [name], ", ".join(strange)))
    return out


def _joints(reel: Reel) -> list[dict]:
    """The same words before a joint and right after it: a second take that was not cut."""
    out = []
    clips = reel.data["clips"]
    for a, b in zip(clips, clips[1:], strict=False):
        if "from" not in a or "from" not in b:
            continue
        # Said so by the speaker, only the pause between them is shorter: "very, very".
        least = 2 if a["src"] == b["src"] and reel.units(a)[1] == reel.units(b)[0] else 1

        def bare(clip: dict) -> list[str]:
            words = tokens(reel.words_of(clip).text(*reel.units(clip)))
            return [word for word in words if SIGN.match(word) or any(c.isalnum() for c in word)]

        left, right = bare(a), bare(b)
        most = MOST_SIGNS if any(SIGN.match(word) for word in right[:MOST]) else MOST
        left, right = left[-most:], right[:most]
        for count in range(min(len(left), len(right)), least - 1, -1):
            said = joined(right[:count])
            # Three Chinese signs, six Thai letters: fewer of them meet by chance.
            enough = size(said) >= 6 if SIGN.search(said) else len(said) > 3
            if left[-count:] == right[:count] and enough:
                at = reel.starts[b["id"]]
                text = f"At {_clock(at)}, where two pieces meet, “{said}” is said twice."
                out.append(finding("twice", text, at, [a["id"], b["id"]], said))
                break
    return out


def _time_to_read(reel: Reel) -> list[dict]:
    out = []
    for scene in reel.data["scenes"]:
        place = reel.scene_frames(scene)
        if place is None or scene["type"] not in SCENES:
            continue
        still = place[1] - place[0] - ENTRANCE - (EXIT if scene["type"] != "cta" else 0)
        need = reading_time(scene["props"])
        if still < need:
            name = NAMES[scene["type"]]
            text = (
                f"{name.capitalize()} at {_clock(place[0])} stands for {max(0, still) / FPS:.1f} s "
                f"and takes {need / FPS:.1f} s to read: fewer words"
                + ("." if scene["at"] in ("start", "end") else ", or a longer phrase under it.")
            )
            out.append(finding("too_short", text, place[0], [scene["id"]]))
    return out


def _forbidden(reel: Reel, look: brand.Look) -> list[dict]:
    def bare(text: str) -> str:
        words = re.findall(rf"[{SIGNS}]|(?:(?![{SIGNS}])[^\W_])+", text.lower())
        return f" {' '.join(words)} "

    out = []
    for name, _, at, text in _on_screen(reel):
        for word in look.data.get("forbidden_words", []):
            if bare(word).strip() and bare(word) in bare(text):
                said = f"“{word}” is on the screen, and the brand does not say it."
                out.append(finding("forbidden", said, at, [name], word))
    return out


def _people(project: Project, reel: Reel, layout: str) -> list[dict]:
    """Cameras that follow a face and have found none, or several; people who did not fit in."""
    out: list[dict] = []
    beside: list[tuple[int, str]] = []
    for clip in reel.data["clips"]:
        camera = clip.get("camera", {})
        focus = camera.get("focus", "face")
        if focus in framing.SIDES and faces.known(project, reel.sources[clip["src"]]):
            shown = framing.shot(project, reel, clip, *reel.span(clip), layout)
            if shown["who"] != 1 and not shown["only"]:
                at = reel.starts[clip["id"]]
                text = f"The person on the {focus} is hardly seen at {_clock(at)}: "
                text += "the picture does not go to them."
                out.append(finding("no_face", text, at, [clip["id"]]))
        if focus != "face" or faces.known(project, reel.sources[clip["src"]]) is None:
            continue  # chosen by hand; or nobody has looked: said once for the reel, see `drawn`
        shown = framing.shot(project, reel, clip, *reel.span(clip), layout)
        at, who = reel.starts[clip["id"]], shown["who"]
        if shown["only"]:
            beside.append((at, clip["id"]))
        elif "zoom" not in camera or shown.get("near"):
            continue
        elif who is None:
            text = f"No face was found at {_clock(at)}: the camera moves to the middle there."
            out.append(finding("no_face", text, at, [clip["id"]]))
        elif who > 1:
            text = (
                f"{who} people at {_clock(at)}: the camera keeps all of them in the picture and "
                "comes less close."
            )
            out.append(finding("people", text, at, [clip["id"]], str(who)))
    if beside:
        text = (
            f"From {_clock(beside[0][0])} the people do not fit into the picture together, the one "
            "who is larger is shown. Give each clip the one who speaks: a camera with focus left "
            "or right."
        )
        out.append(finding("one_of_two", text, beside[0][0], [name for _, name in beside]))
    return out


TINTS = {name: f"has a strong {name} tint" for name in ("yellow", "green", "pink")}
SEEN = {"dark": "is dark", **TINTS}


def _light(project: Project, reel: Reel) -> list[dict]:
    """Films and photos that anybody would call dark or yellow, and nobody has touched the colour
    of; and those whose light could not be measured for the correction that was asked for."""
    out = []
    odd: dict[str, list[tuple[int, str]]] = {}
    blind: list[tuple[int, str]] = []
    auto: list[tuple[int, str, bool]] = []
    places = [(clip, reel.starts[clip["id"]], *reel.span(clip)) for clip in reel.data["clips"]]
    for insert in reel.data["inserts"]:
        if place := reel.insert_frames(insert):
            first = insert["in"]
            places.append((insert, place[0], first, first + place[1] - place[0]))
    for item, at, first, last in places:
        source, want = reel.sources[item["src"]], color.wanted(reel, item)
        if want.get("auto") and color.failed(project, source):
            blind.append((at, item["id"]))
        light = color.light(project, source, first, last)
        if want.get("auto") and light:
            auto.append((at, item["id"], bool(color.correction(light))))
        for what in color.told(light) if light and not want else ():
            odd.setdefault(what, []).append((at, item["id"]))
    for what, found in odd.items():
        at = min(at for at, _ in found)
        more = f" and in {len(found) - 1} more places" if len(found) > 1 else ""
        text = (
            f"The picture at {_clock(at)}{more} {SEEN[what]}. It may be meant so, an evening or a "
            'lamp. Offer once to correct it: {"op":"set","color":{"auto":true}}, or `color` in '
            "`look` for a clip and in `change_insert` for an insert. It is gentle: "
            "more by numbers. After a no leave it so."
        )
        out.append(finding(what, text, at, [name for _, name in found]))
    if blind:
        at = min(at for at, _ in blind)
        text = (
            f"The colour at {_clock(at)} was not corrected: the light of that film could not be "
            "measured. Numbers set by hand work there."
        )
        out.append(finding("no_light", text, at, [name for _, name in blind]))
    if auto and not any(changed for _, _, changed in auto):
        text = (
            "The auto colour has found nothing to correct, so it changes nothing. It leaves blue "
            "light alone: say so, and offer `warmth` or another number."
        )
        out.append(finding("auto_nothing", text, auto[0][0], [name for _, name, _ in auto]))
    return out


def _music(reel: Reel) -> list[dict]:
    music = reel.data.get("music")
    if music is None:
        return []
    at, skip = music.get("at", 0), music.get("skip", 0)
    if at >= reel.length:
        return [finding("music_late", "The music begins after the end of the reel.", None)]
    long = next((s["frames"] for s in reel.data["sources"] if s["file"] == music["file"]), 0)
    if long and at + long - skip < reel.length:
        end = at + long - skip
        text = f"The music is shorter than the reel: at {_clock(end)} it begins anew."
        return [finding("music_again", text, end)]
    return []


# --- what was drawn ---------------------------------------------------------------------------


def drawn(
    project: Project,
    reel: Reel,
    texts: list[dict],
    cover: dict | None = None,
    look: brand.Look | None = None,
    silent: Iterable[str] = (),
) -> list[dict]:
    """`texts` are those of the page: kind, box, from and to, colours, size. `cover` holds its own
    `texts` and the boxes of the faces in its picture. `silent`: what has no sound in its film."""
    look = look or brand.Look(project, reel.data.get("brand"))
    seen = framing.Faces(project, reel, brand.layout_of(project, reel, look))
    texts = [text for text in texts if text["box"]]
    out = []
    broken = [name for name in seen.unmeasured if faces.failed(project, reel.sources[name])]
    if broken:
        shown = next(place for place, name in _shown(reel) if name in broken)
        text = (
            f"Faces could not be looked for in the film shown at {_clock(shown)}: it cannot be "
            "read to its end. The titles and the camera stand where a face usually leaves room: "
            "look at the draft yourself, and ask for the file once more."
        )
        out.append(finding("no_face", text, shown, broken))
    if unseen := [name for name in seen.unmeasured if name not in broken]:
        text = (
            "Faces were not looked for: the titles and the camera stand where a face usually "
            "leaves room. Look at the draft yourself. The face model, 0.2 MB, comes with "
            "reelsmaker_make what=setup after the person's yes."
        )
        out.append(finding("no_face_model", text, None, unseen))
    for name in silent:
        insert = next((i for i in reel.data["inserts"] if i["id"] == name), None)
        at = (reel.insert_frames(insert) or [0])[0] if insert else reel.starts[name]
        text = f"The sound of the film shown at {_clock(at)} was asked for, and it has none."
        out.append(finding("no_sound", text, at, [name]))
    out += _on_faces(texts, seen)
    if cover:
        for text in cover["texts"]:
            if text["box"] and any(_meet(text["box"], face) for face in cover["faces"]):
                said = "The title of the cover lies on the face: another frame or fewer words."
                out.append(finding("on_face", said, None, ["cover"]))
        texts = [*texts, *(text for text in cover["texts"] if text["box"])]
    out += _under_buttons(texts)
    out += _pale(texts)
    out += _letters(project, reel, texts, look)
    return out


def _shown(reel: Reel) -> list[tuple[int, str]]:
    """(frame of the reel, source) of all that is shown, in order."""
    places = [(reel.starts[clip["id"]], clip["src"]) for clip in reel.data["clips"]]
    for insert in reel.data["inserts"]:
        if place := reel.insert_frames(insert):
            places.append((place[0], insert["src"]))
    return sorted(places)


def _meet(text: list[float], face: Any) -> bool:
    return (
        text[0] < face[2] + EDGE
        and text[2] > face[0] - EDGE
        and text[1] < face[3] + EDGE
        and text[3] > face[1] - EDGE
    )


def _on_faces(texts: list[dict], seen: framing.Faces) -> list[dict]:
    out, captions = [], []
    for text in texts:
        looks = seen.between(text["from"], text["to"])
        hits = [frame for frame, face in looks if _meet(text["box"], face)]
        # One look of many is a head that was jerked, or a mistake of the measurement.
        if not hits or (len(hits) == 1 and text["to"] - text["from"] > 3 * faces.STEP):
            continue
        if text["kind"] == "captions":
            captions.append(hits[0])
            continue
        said = (
            f"{NAMES[text['kind']].capitalize()} “{text['text']}” lies on a face at "
            f"{_clock(hits[0])}: put it elsewhere (place), shorten it, or take the camera back."
        )
        out.append(finding("on_face", said, hits[0], [text["id"]], text["text"]))
    if captions:
        said = f"The captions lie on a face at {_clock(captions[0])}"
        if len(captions) > 1:
            said += f" and in {len(captions) - 1} more places"
        out.append(finding("on_face", f"{said}: take the camera back there.", captions[0],
                           ["captions"]))  # fmt: skip
    return out


def _under_buttons(texts: list[dict]) -> list[dict]:
    out = []
    for text in texts:
        left, top, right, bottom = text["box"]
        if text["kind"] in ("captions", "cta", "cover"):
            free = left >= SAFE[0] - 20 and right <= SAFE[2] + 60
        else:
            free = left >= SAFE[0] and right <= SAFE[2] and top >= SAFE[1] and bottom <= SAFE[3]
        if not free or bottom > SAFE[3]:
            name = NAMES[text["kind"]]
            said = f"{name.capitalize()} “{text['text']}” goes under the buttons of the app."
            out.append(finding("under_buttons", said, text["from"], [text["id"]], text["text"]))
    return out


def _pale(texts: list[dict]) -> list[dict]:
    out, told = [], set()
    for text in texts:
        pair = (text["color"], text["under"])
        need = 3.0 if text["size"] >= 56 else 4.5  # large letters need less
        if pair in told or brand.contrast(*pair) >= need:
            continue
        told.add(pair)
        said = (
            f"{NAMES[text['kind']].capitalize()}: {pair[0]} on {pair[1]} is hard to read, the "
            f"contrast is {brand.contrast(*pair):.1f}. Other colours of the brand are needed."
        )
        out.append(finding("pale", said, text["from"], [text["id"]]))
    return out


def _letters(project: Project, reel: Reel, texts: list[dict], look: brand.Look) -> list[dict]:
    """What no font of ours has drawn. What a font to download would draw is told by `written`."""
    more = more_fonts(project, reel, look).values()
    all_of_it = texts_of(reel, look)
    told = "".join(_to_offer(project, reel, all_of_it).values())
    lacks: dict[Path, dict] = {}
    rows = []
    for text in texts:
        if text["kind"] == "cta":  # its two lines are in two fonts
            rows += [(path, line, text) for path, name, _, line in all_of_it if name == text["id"]]
        else:
            role = "body" if text["kind"] == "captions" else "heading"
            rows.append((look.fonts[role], text["text"], text))
    for path, line, text in rows:
        try:
            gone = missing(path, line)
            for other in more:
                gone = missing(other, gone)
        except BadFont:
            continue  # it was checked when it came in; the page has drawn with it
        if gone := "".join(c for c in gone if c not in told):
            one = lacks.setdefault(path, {"at": text["from"], "letters": "", "ids": []})
            one["letters"] += "".join(c for c in gone if c not in one["letters"])
            one["ids"].append(text["id"])
    return [
        finding(
            "no_letter",
            f"The font has no {' '.join(one['letters'])}: they are drawn with another font of the "
            "machine, or as empty boxes.",
            one["at"],
            dict.fromkeys(one["ids"]),
            one["letters"],
        )
        for one in lacks.values()
    ]
