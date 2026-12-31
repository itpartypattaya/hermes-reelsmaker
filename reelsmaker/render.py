"""From a revision of the project to a video file.

    job = job_of(project, reel)            what to show, in frames and paths
    render(job, work, out, "draft")        the file

Chromium draws the graphics, ffmpeg does the picture, the camera and the sound. The reel is made in
pieces, a clip or ten seconds of it, each straight from the source in one run of ffmpeg, and joined
without another encoding. The name of a piece is the hash of all that went into it, so a second
run goes on where the first one stopped and an edit costs only the pieces it touched.
"""

from __future__ import annotations

import base64
import contextlib
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil

from . import environment, faces, framing, letters, media, noto, sound
from .brand import Look, family, home_of, layout_of, mark_of
from .chrome import PROFILE, Chrome, ChromeError, find_chromium
from .framing import HEIGHT, WIDTH
from .project import FPS, Project, ProjectError, Reel
from .schema import SCENES, Invalid, accent_at, bare, cover_accent
from .schema import scene as check_scene
from .sound import ALONE, LEVEL

PIECE = 10 * FPS
STAGE = Path(__file__).resolve().parent / "stage"
QUALITY = {
    "final": {"width": WIDTH, "preset": "medium", "crf": 18},
    "draft": {"width": WIDTH // 2, "preset": "veryfast", "crf": 26},
}
# For the player of the Studio: the picture without graphics, which it draws over it by itself.
# Light enough to travel from a server, with a key picture every second to jump to.
BASE = {"width": WIDTH // 2, "preset": "veryfast", "crf": 26, "most": "1200k", "key": FPS}
# Of a copy for Telegram, bits a second: the sound with its wrapping, below what a picture is made
# smaller, and below what no copy is made.
SOUND_RATE, FULL_RATE, LEAST_RATE = 200_000, 2_000_000, 300_000
# Where texts stand, in px from the top: between the interface of the apps above and below. The
# captions begin at CAPTIONS, or lower when a chin comes there, and end at LOW.
HIGH, LOW, CAPTIONS, CAPTIONS_LOWEST = 250, 1500, 1290, 1390
SAID = re.compile(r"[^\W_]|[%$€£₽№&+@#]")  # what a voice says of a text; the rest are marks
AWAY, UNDER_CHIN = 60, 30  # px between a face and a title, a chin and the captions
SQUARE = (420, 1500)  # the grid of a profile cuts a cover down to about this
BT709 = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
MARKS = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
MARKS += ["-color_range", "tv"]
FFMPEG = ["ffmpeg", "-hide_banner", "-y", "-v", "error", "-protocol_whitelist", "file,pipe"]


class RenderError(RuntimeError):
    pass


class NotYet(ProjectError):
    """The project asks for something this version cannot draw; leaving it out must be said."""

    code = "not_yet"


Say = Callable[..., None]


# --- what to show -----------------------------------------------------------------------------


def job_of(project: Project, reel: Reel, look: Look | None = None) -> dict:
    """The reel in frames and files, ready for `render`. Refuses what it cannot show."""
    data = reel.data
    if not data["clips"]:
        raise NotYet("The reel is empty: there is nothing to show yet.")
    look = look or Look(project, data.get("brand"))
    stage, layout = stage_of(project, reel, look), layout_of(project, reel, look)
    style = data["captions"].get("style", "plate")
    if style not in ("plate", "none"):
        raise NotYet(f"There is no caption style {style}: use plate or none.")
    for scene in data["scenes"]:
        if scene["type"] not in SCENES:
            raise NotYet(f"This version cannot draw a scene {scene['type']!r}. Remove it.")
        if why := _no_scene(scene):
            raise NotYet(f"The scene {scene['id']} cannot be drawn: {why}. Change or remove it.")
    info = {
        source_id: media.probe(project.folder / source["file"])
        for source_id, source in reel.sources.items()
        if source["kind"] == "video"
        and any(source_id == item["src"] for item in data["clips"] + data["inserts"])
    }

    def shown(item: dict, first: int, last: int) -> dict:
        source = reel.sources[item["src"]]
        video = info.get(item["src"])
        out = {
            "id": item["id"],
            "src": item["src"],
            "kind": source["kind"],
            "file": str(project.folder / source["file"]),
            "sha256": source["sha256"],
            "fit": item.get("fit", "cover"),
            "curve": video.curve if video else "",
            "matrix": video.matrix if video else "",
        }
        placed = framing.shot(project, reel, item, first, last, layout)
        return out | {k: placed[k] for k in ("window", "aim", "camera") if k in placed}

    clips = []
    for clip in data["clips"]:
        first, last = reel.span(clip)
        video = info.get(clip["src"])
        clips.append(
            {
                **shown(clip, first, last),
                "in": first,
                "out": last,
                "speech": "from" in clip,
                "sound": bool(video and video.sound and clip.get("sound") != "off"),
            }
        )
    inserts, silent = [], []
    for insert in data["inserts"]:
        place = reel.insert_frames(insert)
        if place is None:
            continue
        first, count = insert["in"], place[1] - place[0]
        video = info.get(insert["src"])
        row = {**shown(insert, first, first + count), "in": first, "at": place[0], "n": count}
        row["sound"] = bool(video and video.sound and insert.get("sound") == "on")
        if insert.get("sound") == "on" and not row["sound"]:
            silent.append(insert["id"])
        inserts.append(row)
    job = {"clips": clips, "inserts": inserts, "stage": stage, "silent": silent}
    job["fonts"] = {family(path): str(path) for path in look.fonts.values()}
    job["fonts"] |= {name: str(path) for name, path in more_fonts(project, reel, look).items()}
    job["field"] = look.colors["primary"]  # what lies under the card and around the window
    job["card"] = reel.length - reel.footage
    if "music" in data:
        music = data["music"]
        job["music"] = {"file": str(project.folder / music["file"]), "at": music.get("at", 0)}
        job["music"] |= {"level": music_level(reel), "skip": music.get("skip", 0)}
        if not Path(job["music"]["file"]).exists():
            raise ProjectError("The music is no longer in the project, send it again.")
        source = next((s for s in data["sources"] if s["file"] == music["file"]), {})
        if source.get("kind") == "video" and not media.probe(Path(job["music"]["file"])).sound:
            raise NotYet(f"The music is taken from {source['id']}, and that film has no sound.")
    if data.get("cover"):
        job["cover"] = _cover(project, reel, look, clips)
    return job


def music_level(reel: Reel) -> float:
    speech = any("from" in clip for clip in reel.data["clips"])
    return reel.data["music"].get("level", LEVEL if speech else ALONE)


def cover_moment(project: Project, reel: Reel) -> tuple[dict, int]:
    """The clip and the frame of its source for the cover: the one that was named, or the best look
    at whom the reel shows: a sure face, large, and between two words, where the mouth is at rest.
    Without faces a second in."""
    if reel.cover_frame() is not None:  # a frame that was cut off since is not shown
        at = reel.data["cover"]["at"]
        return reel.clips[at["clip"]], at["frame"]
    best, found = (False, 0.0), None
    for clip in reel.data["clips"]:
        said = reel.words_of(clip).words[slice(*reel.units(clip))] if "from" in clip else []
        for frame, good in framing.worth_a_cover(project, reel, clip):
            quiet = not any(word.shown[0] - 1 <= frame < word.shown[1] for word in said)
            if (quiet, good) > best:
                best, found = (quiet, good), (clip, frame)
    if found is None:
        clip = reel.data["clips"][0]
        first, last = reel.span(clip)
        found = clip, min(first + FPS, last - 1)
    return found


def _cover(project: Project, reel: Reel, look: Look, clips: list[dict]) -> dict:
    cover = reel.data["cover"]
    clip, frame = cover_moment(project, reel)
    placed = framing.still(project, reel, clip, frame)
    out: dict = {**clips[reel.on_reel[clip["id"]]], "in": frame, "out": frame + 1}
    out.pop("camera", None)
    out |= {"window": placed["window"], "aim": placed["aim"]}
    note = faces.known(project, reel.sources[clip["src"]])
    boxes = faces.looks_between(note, frame, frame + 1)[0] if note else []
    seen = [framing.on_screen((x, y, x + w, y + h), placed, frame) for x, y, w, h, _ in boxes]
    seen = [box for box in seen if box[2] > 0 and box[0] < framing.WHOLE[2]]  # who is cut off
    stage: dict = {"brand": _colours(look), "fonts": _fonts(project, reel, look), "scenes": []}
    if cover.get("text", "").strip():
        scene = {"id": "cover", "type": "cover", "from": 0, "to": 1, "text": cover["text"]}
        if cover.get("small"):
            scene["small"] = cover["small"]
        if (accent := cover_accent(reel.data)) is not None:
            scene["accent"] = accent
        scene["zones"] = _free(seen, *SQUARE)
        stage["scenes"].append(scene)
    return {"clip": out, "stage": stage, "faces": seen}


def _colours(look: Look) -> dict:
    colors = look.colors
    names = {"textOnPrimary": "text_on_primary", "textOnAccent": "text_on_accent"}
    plain = {name: colors[name] for name in ("primary", "accent", "light")}
    plain["mark"], plain["textOnMark"] = mark_of(colors)
    return plain | {name: colors[own] for name, own in names.items()}


def _fonts(project: Project, reel: Reel, look: Look) -> dict:
    """The names of the fonts; `more` draw what the others lack."""
    out: dict = {role: family(path) for role, path in look.fonts.items()}
    if more := more_fonts(project, reel, look):
        out["more"] = list(more)
    return out


def more_fonts(project: Project, reel: Reel, look: Look) -> dict[str, Path]:
    """{name on the page: file} of the Noto fonts that are here and that this reel needs."""
    home = home_of(project)
    here = noto.installed(home)
    if not here:
        return {}
    needed = noto.lacking(
        [(path, text) for path, _, _, text in texts_of(reel, look)], reel.data.get("lang")
    )
    return {noto.family(name): noto.path_of(home, name) for name in needed if name in here}


def texts_of(reel: Reel, look: Look) -> list[tuple[Path, str, int | None, str]]:
    """(its font, id, moment, text) of everything that will be written in the picture."""
    heading, body = look.fonts["heading"], look.fonts["body"]
    out: list[tuple[Path, str, int | None, str]] = []
    for scene in reel.data["scenes"]:
        place, props = reel.scene_frames(scene), scene["props"]
        if place is None or place[0] >= place[1] or _no_scene(scene):
            continue
        small = body if scene["type"] == "cta" else heading
        for font, name in ((heading, "text"), (small, "small")):
            if props.get(name):
                out.append((font, scene["id"], place[0], props[name]))
    cover = reel.data.get("cover", {})
    out += [(heading, "cover", None, cover[name]) for name in ("text", "small") if cover.get(name)]
    if _style(reel, look) == "plate":
        words = caption_words(reel)
        out += [(body, "captions", int(word["start"] * FPS), word["text"]) for word in words]
    return out


def _style(reel: Reel, look: Look) -> str:
    return reel.data["captions"].get("style") or look.data.get("style") or "plate"


def _free(boxes: list, top: float, bottom: float) -> list[list[int]]:
    """Room for a title, above the faces and then below them; all of it when there are none."""
    if not boxes:
        return [[round(top), round(bottom)]]
    above = [top, min(box[1] for box in boxes) - AWAY]
    below = [max(box[3] for box in boxes) + AWAY, bottom]
    zones = [zone for zone in (above, below) if zone[1] - zone[0] >= 120]
    return [[round(value) for value in zone] for zone in zones] or [[round(top), round(bottom)]]


def _side(side: str, boxes: list, top: float, bottom: float) -> list[int]:
    """The room at the top or at the bottom, because the person has said so: what is free of faces
    there, or that half of the picture. Then the checks say that the title lies on a face."""
    half = (top + bottom) // 2
    if side == "top":
        end = min((box[1] - AWAY for box in boxes), default=bottom)
        return [round(top), round(end if end - top >= 120 else half)]
    start = max((box[3] + AWAY for box in boxes), default=half)
    return [round(start if bottom - start >= 120 else half), round(bottom)]


def stage_of(project: Project, reel: Reel, look: Look | None = None) -> dict:
    """What the page draws. The renderer and the Studio both take it from here, so they agree."""
    look = look or Look(project, reel.data.get("brand"))
    layout = layout_of(project, reel, look)
    stage: dict = {"brand": _colours(look), "fonts": _fonts(project, reel, look)}
    seen = framing.Faces(project, reel, layout)
    logo = look.logo(look.colors["primary"])
    high = HIGH
    if layout == "framed":
        stage["frame"] = {"window": framing.WINDOW, "radius": framing.ROUND}
        if logo:
            stage["frame"]["logo"] = logo
            high = framing.WINDOW[1] + 20
    words = caption_words(reel) if _style(reel, look) == "plate" else []
    top = CAPTIONS
    if words:
        chins = [box[3] for _, box in seen.between(0, reel.footage)]
        if chins:  # one height for the whole reel; the few looks up of a jerked head do not count
            chin = sorted(chins)[round(0.95 * (len(chins) - 1))]
            top = round(min(CAPTIONS_LOWEST, max(CAPTIONS, chin + UNDER_CHIN)))
    scenes = []
    for scene in reel.data["scenes"]:
        place = reel.scene_frames(scene)
        if place is None or place[0] >= place[1] or _no_scene(scene):
            continue
        props = scene["props"]
        row = {"id": scene["id"], "type": scene["type"], "from": place[0], "to": place[1]}
        row |= {name: props[name] for name in ("text", "small") if props.get(name)}
        if scene["type"] == "cta":
            if logo and props.get("logo", True):
                row["logo"] = logo
        else:
            low = LOW if scene["type"] == "hook" or not words else top - 20
            boxes = [box for _, box in seen.between(*place)]
            side = props.get("place")
            row["zones"] = [_side(side, boxes, high, low)] if side else _free(boxes, high, low)
            accent = accent_at(props)
            if accent is not None and reel.data.get("accent") is not False:
                row["accent"] = accent
        scenes.append(row)
    if scenes:
        stage["scenes"] = scenes
    if words:
        spans = [
            [round(reel.starts[clip["id"]] / FPS, 4), round((reel.starts[clip["id"]] + n) / FPS, 4)]
            for clip in reel.data["clips"]
            for first, last in [reel.span(clip)]
            for n in [last - first]
        ]
        stage["captions"] = {"words": words, "spans": spans, "top": top}
        if reel.data["captions"].get("highlight"):
            stage["captions"]["highlight"] = True
    return stage


def _no_scene(scene: dict) -> str:
    """Why a scene cannot be drawn. A file is not checked for it: older ones have to open."""
    try:
        check_scene(scene, scene["id"])
        return ""
    except Invalid as error:
        return str(error)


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


# --- one piece of the picture -----------------------------------------------------------------


def to_sdr(curve: str) -> str:
    """HDR of a phone to the ordinary picture: 203 nits are white, the highlights are bent."""
    if not curve:
        return ""
    return (
        f"zscale=tin={curve}:pin=bt2020:min=bt2020nc:t=linear:npl=203,format=gbrpf32le,"
        "zscale=p=bt709,tonemap=mobius:param=0.5:peak=4.93:desat=0,"
        "zscale=t=bt709:m=bt709:r=tv,format=yuv420p,"
    )


def even(window: tuple) -> tuple[int, int, int, int]:
    """4:2:0 knows even places only: the picture goes a pixel under the frame, never short of it."""
    x, y, w, h = window
    left, top = x // 2 * 2, y // 2 * 2
    return left, top, math.ceil((x + w) / 2) * 2 - left, math.ceil((y + h) / 2) * 2 - top


def fitted(item: dict) -> str:
    fit, (_, _, wide, high) = item["fit"], even(item["window"])
    scale = "increase" if fit == "cover" else "decrease"
    fill = f"crop={wide}:{high}:(iw-ow)*{item['aim'][0]}:(ih-oh)*{item['aim'][1]}"
    if fit == "contain":
        fill = f"pad={wide}:{high}:(ow-iw)/2:(oh-ih)/2"
    return (
        f"scale={wide}:{high}:force_original_aspect_ratio={scale}:force_divisible_by=2:"
        "flags=bicubic+accurate_rnd+full_chroma_int:out_color_matrix=bt709:out_range=tv,"
        f"{fill},setsar=1,format=yuv420p,{BT709}"
    )


def moving(camera: dict | None, frame: int) -> str:
    """A smooth zoom, from this frame of the source on; the same curve as `framing.zoom_at`.
    `perspective` moves by fractions of a pixel, zoompan jumps by whole ones."""
    if not camera or camera["zoom"][0] == camera["zoom"][1] == 1:
        return ""
    (a, b), (fx, fy), (first, last) = camera["zoom"], camera["focus"], camera["over"]
    # `on` counts the pictures of this run from 1.
    p = f"min(1,max(0,on+{frame - first - 1})/{max(1, last - first - 1)})"
    z = f"({a}+({b - a})*({p})*({p})*(3-2*({p})))"
    x0, y0 = f"{fx}*(W-W/{z})", f"{fy}*(H-H/{z})"
    x1, y1 = f"{x0}+W/{z}", f"{y0}+H/{z}"
    return (
        f",perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':"
        f"x3='{x1}':y3='{y1}':interpolation=cubic:sense=source:eval=frame"
    )


def pieces_of(job: dict) -> list[dict]:
    out, start = [], 0
    for clip in job["clips"]:
        total = clip["out"] - clip["in"]
        for done in range(0, total, PIECE):
            count = min(PIECE, total - done)
            at = start + done
            inserts = []
            for insert in job["inserts"]:
                a, b = max(insert["at"], at), min(insert["at"] + insert["n"], at + count)
                if a < b:
                    skip = a - insert["at"]
                    inserts.append({**insert, "from": a - at, "to": b - at, "skip": skip})
            piece = {"clip": clip, "at": at, "n": count, "in": clip["in"] + done}
            out.append({**piece, "done": done, "total": total, "inserts": inserts})
        start += total
    if job.get("card"):
        card = {"id": "end", "kind": "card", "window": framing.WHOLE}
        piece = {"clip": card, "at": start, "n": job["card"], "in": 0, "inserts": []}
        out.append({**piece, "done": 0, "total": job["card"]})
    for piece in out:
        piece["field"] = job["field"]
    return out


def command(
    piece: dict,
    box: tuple | None,
    outputs: list[tuple[str, dict, Path]],
    stills: tuple[Path, ...] = (),
) -> list[str]:
    """One run of ffmpeg. An output is ("reel" or "base", its quality, its file); the base is the
    same picture before the graphics are laid over it. `stills` are pictures of the whole screen
    that lie over all of the piece, under the moving graphics: the frame around the window."""
    inputs: list[str] = []
    graph: list[str] = []

    def number() -> int:
        return inputs.count("-i")

    def picture(item: dict, first: int, count: int, camera: str) -> str:
        i = number()
        look = "" if item["kind"] == "card" else fitted(item)
        if item["kind"] == "card":
            colour = f"color=c={_field(piece)}:s={WIDTH}x{HEIGHT}:r={FPS}"
            inputs.extend(["-f", "lavfi", "-t", str((count + 1) / FPS), "-i", colour])
            return (
                f"[{i}:V:0]format=gbrp,scale=out_color_matrix=bt709:out_range=tv,"
                f"trim=end_frame={count},format=yuv444p,{BT709}"
            )
        if item["kind"] == "photo":
            inputs.extend(["-i", item["file"]])
            still = f"loop=loop={count - 1}:size=1,settb=1/{FPS},setpts=N,fps={FPS}"
            return f"[{i}:V:0]{look},{still}{camera}"
        # The clock of the source is kept: frame k of the grid is the picture nearest to k/30 s,
        # whatever the frame rate.
        seek = max(0.0, first / FPS - 0.5)
        inputs.extend(["-ss", f"{seek:.6f}", "-t", f"{count / FPS + 1.5:.3f}"])
        inputs.extend(["-copyts", "-start_at_zero", "-i", item["file"]])
        assume = f"setparams=colorspace={item['matrix']}," if item["matrix"] else ""
        return (
            f"[{i}:V:0]fps={FPS}:start_time={first / FPS:.9f}:round=near,trim=end_frame={count},"
            f"setpts=N/({FPS}*TB),{assume}{to_sdr(item['curve'])}{look}{camera}"
        )

    clip = piece["clip"]
    camera = moving(clip.get("camera"), piece["in"])
    left, top, wide, high = even(clip["window"])
    around = ""
    if (wide, high) != (WIDTH, HEIGHT):
        around = f",format=yuv444p,pad={WIDTH}:{HEIGHT}:{left}:{top}:color={_field(piece)}"
    graph.append(f"{picture(clip, piece['in'], piece['n'], camera)}{around},format=yuv444p[v]")
    for insert in piece["inserts"]:
        count = insert["to"] - insert["from"]
        camera = moving(insert.get("camera"), insert["in"] + insert["skip"])
        over = picture(insert, insert["in"] + insert["skip"], count, camera)
        graph.append(f"{over},format=yuv444p,setpts=PTS+{insert['from']}/({FPS}*TB)[i]")
        graph.append(
            f"[v][i]overlay={left}:{top}:format=yuv444:eof_action=pass:"
            f"enable='between(n,{insert['from']},{insert['to'] - 1})'[v]"
        )
    kinds = [kind for kind, _, _ in outputs]
    if kinds == ["reel", "base"]:
        graph.append("[v]split[v][base]")
    elif kinds == ["base"]:
        graph.append("[v]null[base]")
    # Blended in 4:4:4 and BT.709: in 4:2:0 the edge of a plate mixes with the transparent black
    # around it, and without the matrix the scaler takes BT.601.
    drawn = (
        "scale=in_range=pc:out_range=tv:out_color_matrix=bt709:"
        "flags=accurate_rnd+full_chroma_int,format=yuva444p"
    )
    for still in stills:
        i = number()
        inputs.extend(["-i", str(still)])
        graph.append(f"[{i}:v]{drawn}[s];[v][s]overlay=0:0:format=yuv444[v]")
    if box:
        i = number()
        inputs.extend(["-f", "image2pipe", "-framerate", str(FPS), "-c:v", "png", "-i", "pipe:0"])
        graph.append(f"[{i}:v]{drawn}[g];[v][g]overlay={box[0]}:{box[1]}:format=yuv444[v]")
    files: list[str] = []
    for kind, quality, out in outputs:
        small = f"scale={quality['width']}:-2:flags=bicubic," if quality["width"] != WIDTH else ""
        graph.append(
            f"[{'v' if kind == 'reel' else kind}]{small}format=yuv420p,{BT709}[{kind}_out]"
        )
        files += ["-map", f"[{kind}_out]", "-an", "-frames:v", str(piece["n"])]
        files += ["-c:v", "libx264", "-preset", quality["preset"], "-crf", str(quality["crf"])]
        if "most" in quality:
            files += ["-maxrate", quality["most"], "-bufsize", quality["most"]]
        if "key" in quality:
            files += ["-g", str(quality["key"]), "-keyint_min", str(quality["key"])]
        files += ["-pix_fmt", "yuv420p", *MARKS, "-video_track_timescale", "15360", str(out)]
    return [*FFMPEG, *inputs, "-filter_complex", ";".join(graph), *files]


def _field(piece: dict) -> str:
    return f"0x{piece['field'][1:]}"


def run(
    arguments: list[str], limit: float, what: str, say: Say = lambda **state: None
) -> subprocess.CompletedProcess:
    try:
        done = environment.watched([*FFMPEG, *arguments], say, limit)
    except subprocess.TimeoutExpired:
        raise RenderError(f"{what}: no result in {limit:.0f} s") from None
    if done.returncode:
        reason = done.stderr.decode("utf-8", "replace").strip()[-500:]
        raise RenderError(f"{what}: ffmpeg exit code {done.returncode}: {reason}")
    return done


def frames_in(path: Path, say: Say) -> int:
    """Counted by decoding: ffmpeg can lose frames and still end with code 0."""
    count = ["-i", str(path), "-map", "0:v:0", "-progress", "pipe:1", "-nostats", "-f", "null", "-"]
    return int(re.findall(rb"frame=\s*(\d+)", run(count, 900, "check", say).stdout)[-1])


def lighten(file: Path, out: Path, most: int, work: Path, say: Say) -> bool:
    """A copy of a finished video of at most `most` bytes; False when the video is too long for one
    that can still be looked at. The bitrate is what the size and the length leave, and two passes
    give it to the moments that need it. The sound is copied: its loudness has been measured."""
    total = frames_in(file, say)
    own = work / f"run-{os.getpid()}-{time.time_ns()}"
    own.mkdir(parents=True)
    try:
        for share in (0.94, 0.85, 0.7):  # the second and the third are for a miss
            rate = int(most * 8 * share * FPS / total) - SOUND_RATE
            if rate < LEAST_RATE:
                return False
            wide = "iw" if rate >= FULL_RATE else "min(iw,720)"
            picture = ["-map", "0:v", "-vf", f"scale='{wide}':-2", "-pix_fmt", "yuv420p"]
            picture += ["-c:v", "libx264", "-preset", "medium", "-b:v", str(rate), *MARKS]
            picture += ["-maxrate", str(2 * rate), "-bufsize", str(4 * rate)]
            picture += ["-passlogfile", str(own / "pass")]
            first = ["-i", str(file), *picture, "-pass", "1", "-f", "null", "-"]
            run(first, 3600, "copy for Telegram", say)
            part = own / "copy.mp4"
            second = ["-i", str(file), *picture, "-pass", "2", "-map", "0:a", "-c:a", "copy"]
            second += ["-movflags", "+faststart", str(part)]
            run(second, 3600, "copy for Telegram", say)
            if part.stat().st_size <= most:
                break
        else:
            return False
        got = frames_in(part, say)
        if got != total:
            raise RenderError(f"The copy for Telegram has {got} frames instead of {total}")
        os.replace(part, out)
        return True
    finally:
        shutil.rmtree(own, ignore_errors=True)


# --- the page with the graphics ---------------------------------------------------------------


class Stage:
    """The page that draws, opened when it is needed and again after any failure."""

    def __init__(self, exe: Path, props: dict, fonts: dict, folder: Path, extra: tuple = ()):
        self.exe, self.props, self.fonts = exe, props, fonts
        self.folder, self.extra = folder, extra
        self.chrome: Chrome | None = None

    def open(self) -> Chrome:
        if self.chrome is not None:
            return self.chrome
        chrome = Chrome(self.exe, self.folder, self.extra)
        try:
            clear = {"r": 0, "g": 0, "b": 0, "a": 0}
            size = {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": 1, "mobile": False}
            chrome.call("Emulation.setDeviceMetricsOverride", **size)
            chrome.call("Emulation.setDefaultBackgroundColorOverride", color=clear)
            chrome.js(
                """document.head.innerHTML = '<meta http-equiv="Content-Security-Policy" '
                + 'content="default-src \\'none\\'; style-src \\'unsafe-inline\\'; '
                + 'img-src data:">';
                document.body.style.margin = 0;
                document.body.appendChild(document.createElement('div')).id = 'stage'; 1"""
            )
            chrome.js((STAGE / "stage.js").read_text(encoding="utf-8") + ";1")
            for name, file in self.fonts.items():
                chrome.js("globalThis.FONT = [], 1")
                with open(file, "rb") as font:
                    while piece := font.read(3 << 20):
                        text = base64.b64encode(piece).decode()
                        chrome.js(f"FONT.push(ReelStage.bytesOf('{text}'))", 30)
                chrome.js(f"ReelStage.loadFont({json.dumps(name)}, FONT)", 30)
                chrome.js("FONT = null, 1")
            self.draw(chrome, self.props)
        except BaseException:
            chrome.close()
            raise
        self.chrome = chrome
        return chrome

    @staticmethod
    def draw(chrome: Chrome, props: dict) -> None:
        text = json.dumps(props)
        chrome.js(f"globalThis.S = ReelStage.createStage(stage, {text}); S.ready", 60)

    def close(self) -> None:
        if self.chrome:
            self.chrome.close()
            self.chrome = None


# --- the reel ---------------------------------------------------------------------------------


def engine_version(exe: Path) -> str:
    """What the finished pieces were made with: a change of any of it makes them stale."""
    parts = [Path(__file__), Path(__file__).with_name("chrome.py"), STAGE / "stage.js"]
    code = hashlib.sha256(b"".join(part.read_bytes() for part in parts)).hexdigest()
    browser = next((up.name for up in exe.parents if up.name.startswith("chromium-")), str(exe))
    version = subprocess.run(
        ["ffmpeg", "-version"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30
    )
    return f"{code} {browser} {version.stdout.splitlines()[0].decode()}"


def render(
    job: dict,
    work: Path,
    out: Path,
    quality: str = "final",
    base: Path | None = None,
    say: Say = lambda **state: None,
    exe: Path | None = None,
    cover: Path | None = None,
    hook: Callable | None = None,
    hung: float = 60,
) -> dict:
    """Make the file, with `base` the same reel without graphics, with `cover` its cover.

    `say` hears the progress and may raise to stop the work; `hook` is called before every picture
    with the piece, ffmpeg and the page (the failure tests break them).
    """
    began = time.monotonic()
    folder = work / "pieces"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.part.mp4"):  # Windows keeps a file while its ffmpeg is ending
        with contextlib.suppress(OSError):
            old.unlink()
    for old in [*work.glob("run-*"), *work.glob(f"{PROFILE}*")]:
        shutil.rmtree(old, ignore_errors=True)
    # What only this run needs. An ffmpeg that outlived a killed run still writes into the old one.
    own = work / f"run-{os.getpid()}-{time.time_ns()}"
    own.mkdir()
    exe = exe or find_chromium()
    plan = pieces_of(job)
    total = sum(piece["n"] for piece in plan)
    stage = Stage(exe, job["stage"], job["fonts"], own)
    # A font of the brand is named by its content on the page already, so by the pieces too.
    engine = f"{engine_version(exe)} {sorted(job['fonts'])}"
    maker = _Maker(stage, folder, own, QUALITY[quality], engine, say, hook, hung, total)
    maker.with_base = base is not None
    ready: list[dict[str, Path]] = []
    clips: list[str] = []  # whose every piece is made: the Studio shows them as they come
    say(ready=clips)
    try:
        for number, piece in enumerate(plan):
            for attempt in range(3):
                try:
                    ready.append(maker.make(piece))
                    break
                except (ChromeError, RenderError) as error:
                    stage.close()  # a fresh browser and a fresh ffmpeg, the finished pieces stay
                    maker.retries.append(f"piece {number}: {error}")
                    if attempt == 2:
                        raise RenderError(f"Piece {number} failed three times: {error}") from error
            if piece["done"] + piece["n"] == piece["total"] and piece["clip"]["kind"] != "card":
                clips = [*clips, piece["clip"]["id"]]
                say(ready=clips)
        title = None
        texts = _patient(stage, lambda page: page.js("S.texts()", 60))
        if cover and "cover" in job:
            words = _patient(stage, lambda page: _draw_cover(job, page, own, cover))
            title = {"texts": words, "faces": job["cover"]["faces"]}
    finally:
        stage.close()
    say(percent=90, step="sound")
    track = sound.make(job, own)
    say(percent=97, step="joining")
    # The base first: whoever sees the finished reel finds its base in place.
    targets = {"base": base, "reel": out} if base else {"reel": out}
    for kind in targets:
        # The length is given: a file's own one is rounded to milliseconds, the clock would slip.
        listing = own / f"{kind}.txt"
        lines = [
            f"file '../pieces/{made[kind].name}'\nduration {piece['n'] / FPS:.6f}\n"
            for made, piece in zip(ready, plan, strict=True)
        ]
        listing.write_text("".join(lines), encoding="utf-8")
        part = own / f"{kind}.mp4"
        join = ["-f", "concat", "-safe", "0", "-i", str(listing), "-i", str(track)]
        join += ["-map", "0:v", "-map", "1:a", "-c", "copy", "-movflags", "+faststart", str(part)]
        run(join, 600, "joining", say)
        got = frames_in(part, say)
        if got != total:
            raise RenderError(f"The {kind} has {got} frames instead of {total}")
    say()  # the last moment to stop: from here on the reel is there
    for kind, target in targets.items():
        os.replace(own / f"{kind}.mp4", target)
    shutil.rmtree(own, ignore_errors=True)
    return {
        "frames": total,
        "pieces": len(plan),
        "reused": maker.reused,
        "retries": maker.retries,
        "seconds": round(time.monotonic() - began, 1),
        "texts": texts,
        "title": title,
        "used": [path.name for made in ready for path in made.values()],
    }


def _patient(stage: Stage, act: Callable[[Chrome], Any]) -> Any:
    """Once more with a fresh browser when the first one breaks."""
    try:
        return act(stage.open())
    except (ChromeError, RenderError):
        stage.close()
        return act(stage.open())


def _draw_cover(job: dict, page: Chrome, own: Path, out: Path) -> list[dict]:
    """The cover is a picture of its own: a frame without captions, and its title. Returns the
    texts on it."""
    cover = job["cover"]
    piece = {"clip": cover["clip"], "at": 0, "n": 1, "in": cover["clip"]["in"], "inserts": []}
    piece["field"] = job["field"]
    stills: tuple[Path, ...] = ()
    texts: list[dict] = []
    if cover["stage"]["scenes"]:
        Stage.draw(page, cover["stage"])
        texts = page.js("S.texts()", 60)
        page.js("S.seek(0, 'front'), 1")
        stills = (own / "cover.png",)
        stills[0].write_bytes(page.shot((0, 0, WIDTH, HEIGHT)))
    film, part = own / "cover.mkv", own / "cover.jpg"
    # Through the same filters as the reel, so its colours are those of the reel.
    quality = {"width": WIDTH, "preset": "ultrafast", "crf": 1}
    run(command(piece, None, [("reel", quality, film)], stills)[len(FFMPEG) :], 300, "the cover")
    as_jpeg = "scale=out_color_matrix=bt601:out_range=pc,format=yuvj420p"
    run(["-i", str(film), "-frames:v", "1", "-vf", as_jpeg, "-q:v", "2", str(part)], 60, "cover")
    os.replace(part, out)
    return texts


class _Maker:
    """Makes the pieces of one reel, or finds them made."""

    def __init__(
        self,
        stage: Stage,
        folder: Path,
        own: Path,
        quality: dict,
        engine: str,
        say: Say,
        hook: Callable | None,
        hung: float,
        total: int,
    ):
        self.stage, self.folder, self.own = stage, folder, own
        self.quality, self.engine = quality, engine
        self.say, self.hook, self.hung, self.total = say, hook, hung, total
        self.reused = 0
        self.with_base = False
        self.retries: list[str] = []
        self.frame: dict[int, tuple[Path, ...]] = {}  # the still part of the page, by the browser

    def _stills(self, piece: dict, page: Chrome) -> tuple[Path, ...]:
        if piece["clip"]["window"] == framing.WHOLE:
            return ()
        if id(page) not in self.frame:
            page.js("S.seek(0, 'back'), 1")
            picture = page.shot((0, 0, WIDTH, HEIGHT))
            path = self.own / f"frame-{hashlib.sha256(picture).hexdigest()[:16]}.png"
            path.write_bytes(picture)
            self.frame = {id(page): (path,)}
        return self.frame[id(page)]

    def make(self, piece: dict) -> dict[str, Path]:
        self._progress(piece, 0)
        page = self.stage.open()
        graphics = page.js(f"S.plan({piece['at']}, {piece['at'] + piece['n']})", 60)
        box = None
        if graphics["box"]:  # whole even pixels, a little wider than the text
            x0, y0 = (max(0, int(value - 4) // 2 * 2) for value in graphics["box"][:2])
            x1, y1 = (
                min(most, math.ceil((value + 4) / 2) * 2)
                for value, most in zip(graphics["box"][2:], (WIDTH, HEIGHT), strict=True)
            )
            box = (x0, y0, x1 - x0, y1 - y0)
        drawn = [(run["at"] - piece["at"], run["n"], run["key"]) for run in graphics["runs"]]
        stills = self._stills(piece, page)
        graphics_name = [box, drawn, [still.name for still in stills]]
        made = {"reel": self.folder / f"{self._name(piece, self.quality, graphics_name)}.mp4"}
        if self.with_base:  # knows nothing of the graphics: a corrected caption leaves it as it is
            made["base"] = self.folder / f"{self._name(piece, BASE, 'base')}.mp4"
        if made["reel"].exists():
            self.reused += 1
        looks = {"reel": self.quality, "base": BASE}
        parts = [
            (kind, looks[kind], done.with_suffix(f".{os.getpid()}.part.mp4"))
            for kind, done in made.items()
            if not done.exists()
        ]
        if parts:
            if "reel" not in [kind for kind, _, _ in parts]:
                box, stills = None, ()
            self._encode(piece, graphics, box, page, parts, stills)
        for kind, _, part in parts:
            got = frames_in(part, self.say)
            if got != piece["n"]:
                raise RenderError(f"{got} frames instead of {piece['n']}")
            os.replace(part, made[kind])
        return made

    def _name(self, piece: dict, quality: dict, graphics: Any) -> str:
        # Not a word about the place in the reel: a cut near the beginning must leave the later
        # pieces as they are.
        def look(item: dict) -> dict:
            return {name: item[name] for name in item if name not in ("id", "src", "file", "at")}

        clip = {k: v for k, v in look(piece["clip"]).items() if k not in ("in", "out", "sound")}
        # The colour of the field is seen only around a window and under the card.
        bare = clip["window"] == framing.WHOLE and clip["kind"] != "card"
        facts = [
            [clip, piece["in"], piece["n"], "" if bare else piece["field"]],
            [{**look(insert), "sound": 0} for insert in piece["inserts"]],
            [graphics, quality, self.engine],
        ]
        return hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:24]

    def _progress(self, piece: dict, done: int) -> None:
        self.say(percent=int(90 * (piece["at"] + done) / self.total), step="picture")

    def _encode(
        self,
        piece: dict,
        graphics: dict,
        box: tuple | None,
        page: Chrome,
        parts: list,
        stills: tuple[Path, ...],
    ) -> None:
        log = self.own / "ffmpeg.log"
        with open(log, "wb") as errors:
            ffmpeg = subprocess.Popen(
                command(piece, box, parts, stills),
                stdin=subprocess.PIPE if box else subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=errors,
            )
            watch = Watch(ffmpeg, self.hung)
            try:
                if box:
                    for run_of in graphics["runs"]:
                        if self.hook:
                            self.hook(piece, ffmpeg, page)
                        self._progress(piece, run_of["at"] - piece["at"])
                        watch.idle = True  # it waits for our next picture
                        page.js(f"S.seek({run_of['at']}, 'front'), 1")
                        picture = page.shot(box)
                        # The colour type of PNG: anything but RGBA would make ffmpeg rebuild its
                        # filters in mid-stream and lose frames.
                        if picture[25] != 6:
                            raise RenderError("a capture without transparency")
                        watch.idle = False
                        try:
                            for _ in range(run_of["n"]):
                                ffmpeg.stdin.write(picture)
                        except OSError:
                            break  # ffmpeg has ended: its exit code and log say why
                    with contextlib.suppress(OSError):
                        ffmpeg.stdin.close()
                code = ffmpeg.wait(900)
            except subprocess.TimeoutExpired:
                raise RenderError("ffmpeg did not end in 900 s") from None
            finally:
                watch.stop()
                if ffmpeg.poll() is None:
                    ffmpeg.kill()
                    ffmpeg.wait()
                if ffmpeg.stdin:
                    with contextlib.suppress(OSError):
                        ffmpeg.stdin.close()
        if code:
            reason = log.read_text(encoding="utf-8", errors="replace").strip()[-300:]
            raise RenderError(f"ffmpeg exit code {code}: {reason or 'stopped from outside'}")


class Watch:
    """Ends a hung ffmpeg: a write into it would wait for ever.

    Hung is not slow. A slow one uses the processor, a hung one does not.
    """

    def __init__(self, process: subprocess.Popen, limit: float, most: float = 1800):
        self.process, self.limit, self.most = process, limit, most
        self.idle = False
        self._over = threading.Event()
        threading.Thread(target=self._look, daemon=True).start()

    def stop(self) -> None:
        self._over.set()

    def _look(self) -> None:
        used, since = -1.0, time.monotonic()
        end = since + self.most
        while not self._over.wait(1):
            try:
                now = sum(psutil.Process(self.process.pid).cpu_times()[:2])
            except psutil.Error:
                return
            if now > used or self.idle:
                used, since = now, time.monotonic()
            if time.monotonic() - since > self.limit or time.monotonic() > end:
                self.process.kill()
                return


def tidy(work: Path, used: list[str]) -> None:
    """Remove the pieces that neither this version of the reel nor the last day needs."""
    old = time.time() - 24 * 3600
    for piece in (work / "pieces").glob("*.mp4"):
        if piece.name not in used and piece.stat().st_mtime < old:
            with contextlib.suppress(OSError):
                piece.unlink()


__all__: list[Any] = [
    "NotYet",
    "RenderError",
    "caption_words",
    "job_of",
    "render",
    "stage_of",
    "tidy",
]
