"""The colour of the films and photos: what was asked for, what the light needs, the filter.

A setting is {"auto", "warmth", "tint", "saturation", "brightness", "contrast"}: numbers from -100
to 100, 0 is as filmed. The one of a clip or an insert stands above the one of the reel, field by
field. `auto` picks warmth, tint and brightness by what was measured in the film, and what was set
by hand is added to that.

`filters` is the only place where numbers become a picture. The draft, the final, the cover and the
stills of the Studio all go through it.

Only the standard library, but for `measure`, which runs in the worker.
"""

from __future__ import annotations

import collections
import functools
import json
import math
import statistics
import subprocess
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, NamedTuple

from .project import FPS, Project, Reel, _patiently, _write

TONES = ("warmth", "tint", "saturation", "brightness", "contrast")
# A warmth or a tint of 100, as powers of two: how far red and blue move against green.
WARM = (0.25, -0.40)
PINK = (0.25, 0.25)
LUMA = (0.2126, 0.7152, 0.0722)  # BT.709

# What the auto correction may do at most, and what is too little to be seen. A phone has set the
# white by itself already: a wrong correction does more harm than a missing one, and for more the
# person has words and knobs.
MOST = {"warmth": 25, "tint": 12, "brightness": 40, "contrast": 20, "saturation": 25}
LEAST = {"warmth": 6, "tint": 6, "brightness": 8, "contrast": 6, "saturation": 6}
FAINT = 15  # a tint of the light below this is left alone, and so is all that is bluer than this
TELL = {"tint": 45, "level": 0.25}  # what a person would notice by themselves

SIDE = 48  # px, the picture that is measured
RARE, LONG = 5, 600  # s between two whole pictures, and how long a film is read through for that
AGAIN = 3600  # s after which a film that could not be read is tried once more
# Darkness, the middle and light, in parts of white. The noise below and the clipped above say
# nothing about the colour of the light.
BANDS = ((0.08, 0.3), (0.3, 0.6), (0.6, 0.97))
SEEN = 0.03  # the share of the picture a band needs to be heard
# The colours that a light can have, in the units of the setting: lamps and shadows differ much in
# warmth and little in tint. The steps between two that are tried, and how sure one has to be.
LIGHTS, STEP, SURE = {"warmth": 120, "tint": 60}, 10, (0.3, 0.5)
NIGHT, DIM, FINE = 0.08, 0.14, 0.42  # brightness of the middle of a picture
LAMPS = 3  # so many times brighter than the middle: lamps in the dark, and not a dim room
# Haze: the darkest places against the brightest, and how much colour there is. In the first range
# it comes in, in the second it is over.
VEIL, COLOUR = (0.2, 0.4), (0.15, 0.3)
# A recording of a screen: so much of it is of one colour, to the FLAT of 255. Filmed pictures have
# a fifth at the most, and that in the night.
SCREEN, FLAT = 0.3, 3
# The skin of all people lies on one line, whatever its depth: blue falls by about 0.6 of what red
# rises. By less than this it is lilac.
SKIN = 0.55


class Look(NamedTuple):
    """One picture of a film, or several taken together."""

    warmth: float | None  # of its light, in the units of the setting; None: it cannot be told
    tint: float | None
    level: float  # how bright its middle is, 0 to 1; its people when they are brighter
    lamps: float = 1.0  # how many times brighter than that the brightest places are
    veil: float = 0.0  # the darkest places against the brightest
    colour: float = 1.0  # how much colour there is, 0 to 1
    people: float = 0.0  # the share of the picture that is of the colour of skin
    red: float | None = None  # of that skin, against its green, in powers of two
    blue: float | None = None
    flat: float = 0.0  # the share of the picture that is of one colour


SAME = (45, 45, 0.25)  # looks closer than this are of the same light


# --- the setting ------------------------------------------------------------------------------


def wanted(reel: Reel, item: dict) -> dict:
    """The setting of a clip or an insert over the one of the reel, without what changes nothing."""
    both = {**reel.data.get("color", {}), **item.get("color", {})}
    return {name: value for name, value in both.items() if value}


def of(project: Project, reel: Reel, item: dict, first: int, last: int) -> dict:
    """The numbers for these frames of the source, `auto` turned into numbers too."""
    want = wanted(reel, item)
    out = {name: want.get(name, 0) for name in TONES}
    if want.get("auto"):
        for name, value in chosen(project, reel.sources[item["src"]], first, last).items():
            out[name] = max(-100, min(100, out[name] + value))
    return {name: value for name, value in out.items() if value}


def chosen(project: Project, source: dict, first: int, last: int) -> dict:
    """The auto correction of the light that these frames were filmed in; {} when it needs none."""
    look = light(project, source, first, last)
    return correction(look) if look else {}


# --- the filter -------------------------------------------------------------------------------


def filters(tones: dict) -> str:
    """The filters of ffmpeg for a picture in full range RGB, "" when nothing changes.

    Black stays black and the brightest stays as bright: the brightness is a power, and the curve
    of the contrast is held at both ends.
    """
    warmth, tint, saturation, brightness, contrast = (tones.get(name, 0) / 100 for name in TONES)
    out = []
    if warmth or tint or brightness or contrast:
        ways = zip(WARM, PINK, strict=True)
        red, blue = (2 ** (warmth * warm + tint * pink) for warm, pink in ways)
        whole = sum(a * b for a, b in zip(LUMA, (red, 1, blue), strict=True))  # as bright as before
        power, bend = 2 ** (-0.8 * brightness), 0.9 * contrast

        def line(gain: float) -> str:
            level = f"st(0,pow(min(1,val*{gain / whole:.5f}/maxval),{power:.5f}))"
            return f"{level};maxval*(ld(0)+{bend:.4f}*ld(0)*(1-ld(0))*(2*ld(0)-1))"

        out.append(f"lutrgb=r='{line(red)}':g='{line(1)}':b='{line(blue)}'")
    if saturation:
        keep = 1 + saturation
        rows = [
            ":".join(f"{(1 - keep) * LUMA[j] + keep * (i == j):.5f}" for j in range(3))
            for i in range(3)
        ]
        out.append(f"colorchannelmixer={':0:'.join(rows)}")
    return ",".join(out)


def in_film(tones: dict) -> str:
    """The same for a picture as the renderer has it: BT.709, limited range, 4:2:0. In ten bits
    between the two, so that a smooth sky stays smooth."""
    core = filters(tones)
    if not core:
        return ""
    way = "flags=bicubic+accurate_rnd+full_chroma_int"
    return (
        f"scale=in_color_matrix=bt709:in_range=tv:out_range=pc:{way},format=gbrp10le,{core},"
        f"scale=out_color_matrix=bt709:out_range=tv:{way},format=yuv420p"
    )


def in_short(tones: dict) -> str:
    """The numbers as the Studio names a picture by them, "-20.0.0.10.0"; "" without any."""
    return ".".join(str(tones.get(name, 0)) for name in TONES) if tones else ""


def from_short(text: str) -> dict:
    return dict(zip(TONES, map(int, text.split(".")), strict=True)) if text else {}


def painted(picture: Any, tones: dict) -> Any:
    """A Pillow image through the same filters: the stills of the Studio."""
    from PIL import Image

    core = filters(tones)
    if not core:
        return picture
    size, way = "x".join(map(str, picture.size)), ["-f", "rawvideo", "-pix_fmt", "rgb24"]
    command = ["ffmpeg", "-v", "error", "-nostdin", *way, "-s", size, "-i", "pipe:0"]
    command += ["-vf", f"format=gbrp10le,{core}", *way, "pipe:1"]
    done = subprocess.run(command, input=picture.tobytes(), capture_output=True, timeout=30)
    done.check_returncode()
    return Image.frombytes("RGB", picture.size, done.stdout)


# --- the light of a film ----------------------------------------------------------------------


def look_at(picture: Any) -> Look:
    """`picture`: rows of RGB pixels, 0 to 255.

    A lamp colours all that is grey, the dark and the light alike. So its colour is the one that a
    good part of the pixels gathers around, in the shadows as well as in the light. A yellow wall
    is of one brightness, and other things beside it are not yellow. Skin is left out: it would be
    taken for a warm light.
    """
    import numpy as np

    pixels = np.asarray(picture, np.float64).reshape(-1, 3) / 255
    luma = pixels @ LUMA
    red, blue = (np.log2((pixels[:, i] + 0.004) / (pixels[:, 1] + 0.004)) for i in (0, 2))
    skin = (red > 0.15) & (red < 1.1) & (blue < -0.05) & (red > -blue) & (luma > 0.12)
    dark, level, top = (float(value) for value in np.quantile(luma, (0.05, 0.5, 0.95)))
    colour = (pixels.max(axis=1) - pixels.min(axis=1)) / (pixels.max(axis=1) + 0.02)
    about = {"lamps": top / (level + 0.004), "veil": dark / (top + 0.004)}
    kinds, of_kind, many = np.unique(
        (pixels * 31).astype(int), axis=0, return_inverse=True, return_counts=True
    )
    most = pixels[of_kind.reshape(-1) == many.argmax()].mean(axis=0)
    about["flat"] = float((np.abs(pixels - most).max(axis=1) <= FLAT / 255).mean())
    about |= {"colour": float(np.mean(colour)), "people": float(skin.mean())}
    if about["people"] >= SEEN:  # a person before a dark wall is lit well enough
        about["flat"] = 0.0  # and before one that is burnt out is no page
        level = max(level, float(np.median(luma[skin])))
        about["red"], about["blue"] = (float(np.median(each[skin])) for each in (red, blue))
    about = {name: round(value, 3) for name, value in about.items()}
    light = _light(red, blue, luma, ~skin & (pixels.max(axis=1) < 0.985))
    return Look(*light, round(level, 3), **about)


def _light(red: Any, blue: Any, luma: Any, plain: Any) -> tuple[float, float] | tuple[None, None]:
    """Warmth and tint of the light; less of them the less sure it is."""
    import numpy as np

    # The two axes of the setting, solved for the colour of every pixel.
    warmth = (red - blue) / (WARM[0] - WARM[1])
    tint = 100 * (red - WARM[0] * warmth) / PINK[0]
    warmth = 100 * warmth
    sides = [np.arange(-most - 2.5 * STEP, most + 3 * STEP, STEP) for most in LIGHTS.values()]
    bands = [plain & (luma >= low) & (luma < high) for low, high in BANDS]
    if np.mean(bands, axis=1).sum() < 0.25:  # a few lamps in the night
        return None, None
    near = []  # for each band and each light, the share of its pixels that are around it
    for band in bands:
        if band.mean() >= SEEN:
            count = np.histogram2d(warmth[band], tint[band], sides)[0]
            window = np.lib.stride_tricks.sliding_window_view(count, (5, 5))
            near.append(window.sum(axis=(2, 3)) / band.sum())
    middles = [(side[2:-3] + side[3:-2]) / 2 for side in sides]
    away = np.hypot(*np.meshgrid(*middles, indexing="ij"))
    sure = np.mean(np.sqrt(near), axis=0) * (1 - away / 400)  # of two alike the plainer one
    best = np.unravel_index(np.argmax(sure), sure.shape)
    if sum(share[best] >= 0.1 for share in near) < min(2, len(near)):
        return None, None
    trust = _part(float(sure[best]), *SURE)
    here = np.logical_or.reduce(bands)
    for values, middle, number in zip((warmth, tint), middles, best, strict=True):
        here &= np.abs(values - middle[number]) <= 2.5 * STEP
    return tuple(round(trust * float(np.median(values[here])), 1) for values in (warmth, tint))


def lights(looks: Iterable[Any]) -> list[int]:
    """Which light each look belongs to. A film goes from a room into the street and back: the
    room is one light, and all the clips made of it get the same correction."""
    first: list[Look] = []
    out = []
    for each in looks:
        look = Look(*each)
        for number, other in enumerate(first):
            pairs = list(zip(look, other, SAME, strict=False))
            if all(a is None or b is None or abs(a - b) < most for a, b, most in pairs):
                out.append(number)
                known = (a if b is None else b for a, b, _ in pairs)
                first[number] = Look(*known)
                break
        else:
            out.append(len(first))
            first.append(look)
    return out


def gathered(looks: list) -> tuple[list[int], list[Look]]:
    """The light of every second, and what each of the lights is like over the whole film."""
    of_all = lights(looks)
    out = []
    for light in range(max(of_all) + 1):
        same = [look for look, number in zip(looks, of_all, strict=True) if number == light]
        middle = []
        for values in zip(*same, strict=True):
            sure = [value for value in values if value is not None]
            middle.append(statistics.median(sure) if 2 * len(sure) >= len(values) else None)
        out.append(Look(*middle))
    return of_all, out


def correction(look: Look) -> dict:
    """What takes the picture back to the ordinary, within its limits.

    A blue light is not corrected: a sky in the window looks the same, and turns beige. Neither is
    a screen: a dark editor and a white page are meant so.
    """
    if look.flat >= SCREEN:
        return {}
    haze = _part(look.veil, *VEIL) * (1 - _part(look.colour, *COLOUR))
    warmth, tint = look.warmth or 0, look.tint or 0
    want = {"warmth": -max(0, warmth), "tint": -tint if abs(tint) >= FAINT else 0}
    # Both by the same share: a yellow lamp half taken out and its green wholly make faces pink.
    share = min([1.0, *(MOST[name] / abs(value) for name, value in want.items() if value)])
    share *= (1 - haze) * (warmth > -FAINT)
    share *= _good_for_skin(look, *(value * share for value in want.values()))
    want = {name: value * share for name, value in want.items()}
    want |= {"brightness": _lighter(look)}
    want |= {name: MOST[name] * haze for name in ("contrast", "saturation")}
    return {name: round(value) for name, value in want.items() if abs(value) >= LEAST[name]}


def _part(value: float, low: float, high: float) -> float:
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _good_for_skin(look: Look, warmth: float, tint: float) -> float:
    """How much of a correction the people in the picture bear. A face that is as it should be
    says that the walls are warm and not the light. A few pixels are no face yet."""
    if look.red is None:
        return 1.0

    def line(share: float) -> float:
        ways = [
            share * (warmth * warm + tint * pink) / 100
            for warm, pink in zip(WARM, PINK, strict=True)
        ]
        return -(look.blue + ways[1]) / max(0.05, look.red + ways[0])

    least = min(SKIN, line(0))
    good = next(share / 10 for share in range(10, -1, -1) if line(share / 10) >= least)
    return 1 - (1 - good) * _part(look.people, SEEN, 3 * SEEN)


def _lighter(look: Look) -> float:
    """More than half of the way to an ordinary brightness; a night is left alone."""
    level = look.level
    if not NIGHT < level < FINE or (level < 0.2 and look.lamps > LAMPS):
        return 0.0
    power = math.log(level + 0.6 * (FINE - level)) / math.log(level)
    return min(MOST["brightness"], -math.log2(power) / 0.8 * 100 * _part(level, NIGHT, DIM))


def told(look: Look) -> list[str]:
    """What a person would complain about and `auto` would better: "dark", "yellow", "green",
    "pink"."""
    warmth, tint, fix = look.warmth or 0, look.tint or 0, correction(look)
    found = {
        "dark": look.level < TELL["level"] and "brightness" in fix,
        "yellow": warmth >= TELL["tint"] and "warmth" in fix,
        "green": tint <= -TELL["tint"] and "tint" in fix,
        "pink": tint >= TELL["tint"] and "tint" in fix,
    }
    return [name for name, there in found.items() if there]


# --- kept beside the project ------------------------------------------------------------------


def _note_path(project: Project, source_id: str) -> Path:
    return project.folder / "analysis" / f"{source_id}-color.json"


@functools.lru_cache(32)
def _read(path: Path, changed: int, size: int) -> dict:
    """The note, with its looks gathered into lights. The Studio asks for every clip, once a second,
    and an hour of film is long to read. A damaged note is none: the film is measured again."""
    try:
        note = json.loads(_patiently(path.read_bytes).decode("utf-8"))
        return {**note, "lights": gathered(note["looks"])} if note.get("looks") else note
    except (ValueError, TypeError, AttributeError):
        return {}


def _note(project: Project, source: dict) -> dict:
    path = _note_path(project, source["id"])
    try:
        file = path.stat()
        note = _read(path, file.st_mtime_ns, file.st_size)
    except FileNotFoundError:
        return {}
    return note if note.get("sha256") == source["sha256"] else {}


def light(project: Project, source: dict, first: int, last: int) -> Look | None:
    """The light in which most of these frames were filmed; None while nobody has looked."""
    if "lights" not in (note := _note(project, source)):
        return None
    of_second, all_lights = note["lights"]
    frames = collections.Counter()
    for second in range(first // FPS, max(first // FPS + 1, -(-last // FPS))):
        shown = min(last, (second + 1) * FPS) - max(first, second * FPS)
        frames[of_second[min(second, len(of_second) - 1)]] += shown
    return all_lights[frames.most_common(1)[0][0]]


def failed(project: Project, source: dict) -> bool:
    return "failed" in _note(project, source)


def _corrected(reel: Reel) -> list[str]:
    """The films that auto corrects in this reel."""
    items = reel.data["clips"] + reel.data["inserts"]
    return sorted({item["src"] for item in items if wanted(reel, item).get("auto")})


def seen(project: Project, reel: Reel) -> list[str]:
    """Those of them whose light is known: once another one is, the reel looks otherwise."""
    return [name for name in _corrected(reel) if "lights" in _note(project, reel.sources[name])]


def due(project: Project, reel: Reel) -> bool:
    """One of them could not be measured, and it is time to try again. Once: a film that never opens
    must not have the reel drawn anew every hour."""
    sources = [reel.sources[name] for name in _corrected(reel)]
    once = [source for source in sources if _note(project, source).get("times", 1) == 1]
    return any(_note(project, each) and _to_measure(project, each) for each in once)


def _to_measure(project: Project, source: dict) -> bool:
    """A film that could not be read is tried again after a while: the machine may have been
    busy."""
    if not (note := _note(project, source)):
        return True
    age = time.time() - _note_path(project, source["id"]).stat().st_mtime
    return "lights" not in note and age >= AGAIN


def find(project: Project, reel: Reel, say: Callable[..., None]) -> None:
    """Measure the films and photos of the reel that were not measured yet."""
    from .media import BadFile
    from .render import RenderError

    for name in dict.fromkeys(item["src"] for item in reel.data["clips"] + reel.data["inserts"]):
        source = reel.sources[name]
        if not _to_measure(project, source):
            continue
        path = _note_path(project, source["id"])
        times = _note(project, source).get("times", 1) + 1 if failed(project, source) else 1
        try:
            looks = measure(project.folder / source["file"], source["kind"] == "photo", say)
            note = {"looks": looks} if looks else {"failed": "no pictures", "times": times}
        except (BadFile, RenderError) as error:
            note = {"failed": str(error), "times": times}
        path.parent.mkdir(exist_ok=True)
        _write(path, {"sha256": source["sha256"], **note})


def measure(path: Path, photo: bool, say: Callable[..., None] = lambda **state: None) -> list[Look]:
    """One look for every second of a film, at its last whole picture: those are read without the
    ones between them, an hour in seconds. Where there are few, as in what a messenger or a browser
    has written, the film is read through: a light would be that of many seconds before."""
    import numpy as np

    from . import media, render

    chain = f"scale={SIDE}:{SIDE}:flags=area,format=rgb24"
    way = []
    if not photo:
        video = media.probe(path)
        assume = f"setparams=colorspace={video.matrix}," if video.matrix else ""
        # Made small first: HDR is turned with long numbers, and 4K of them would take minutes.
        small = f"scale={4 * SIDE}:{4 * SIDE}:flags=area,{render.to_sdr(video.curve)}"
        chain = f"fps=1:start_time=0,{assume}{small if video.curve else ''}{chain}"
        way = ["-skip_frame", "nokey"]
    command = [*way, "-i", str(path), "-map", "0:V:0", "-vf", chain, "-f", "rawvideo", "pipe:1"]
    raw = render.run(command, 1800, "the light of the film", say).stdout
    pictures = np.frombuffer(raw, np.uint8).reshape(-1, SIDE * SIDE, 3)
    if way:
        seconds = video.frames / FPS  # in those without a whole picture the last one is repeated
        whole = len(pictures) and 1 + np.any(pictures[1:] != pictures[:-1], axis=(1, 2)).sum()
        if 2 * len(pictures) < seconds or (RARE * whole < seconds <= LONG):
            raw = render.run(command[len(way) :], 1800, "the light of the film", say).stdout
            pictures = np.frombuffer(raw, np.uint8).reshape(-1, SIDE * SIDE, 3)
    return [look_at(picture) for picture in pictures]
