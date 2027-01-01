"""Where a picture stands on the screen: the window, the crop, the camera, and faces after them.

The renderer turns these numbers into ffmpeg filters; the titles, the captions and the checks ask
here where the faces end up. One place for both, so a title keeps clear of the face that the
viewer sees and not of the one in the file. Only the standard library.
"""

from __future__ import annotations

from . import faces
from .project import Project, Reel

WIDTH, HEIGHT = 1080, 1920
WHOLE = (0, 0, WIDTH, HEIGHT)
# "Framed": a window with round corners on a field of the brand's colour, as in it-reelsmaker.
WINDOW = (25, 340, 1030, 1240)
ROUND = 50
PUSH = [1.0, 1.08]
# Where a zoom brings the face, in parts of the window: the eyes a little above the middle.
AIM = (0.5, 0.42)
SIDES = ("left", "right")
SHORT, NEAR = 150, 90  # frames: a piece where a face may be missed, and where else to look for it
SPARE = 0.92  # how much of the window several people may take when the camera is at its closest

Box = tuple[float, float, float, float]  # left, top, right, bottom


def window_of(layout: str) -> tuple[int, int, int, int]:
    return WINDOW if layout == "framed" else WHOLE


def shot(project: Project, reel: Reel, item: dict, first: int, last: int, layout: str) -> dict:
    """How a clip or an insert is shown: which part of the picture, and how the camera moves.

    `first`, `last`: the frames of the source it shows. Whatever is not measured stays in the
    middle. `who` tells how many people were found, None for nobody, and `only`, when they do not
    fit into the window together, which of them is shown. `near`: nobody in these frames, but
    somebody right before or after them, and the camera stays there.
    """
    source = reel.sources[item["src"]]
    note = faces.known(project, source)
    camera = item.get("camera")
    focus = (camera or {}).get("focus", "face")
    who = faces.subject(note, first, last)
    size = (note["width"], note["height"]) if note else None
    window = window_of(layout)
    out: dict = {"fit": item.get("fit", "cover"), "window": window, "who": who and who.people}
    out |= {"size": size, "aim": [0.5, 0.5], "only": ""}
    if out["fit"] == "cover":
        seen = (first, last)
        if who is None and last - first <= SHORT:
            # The face was turned away for a phrase. The camera stays where it was a moment ago:
            # in the middle of a wide film there may be a wall.
            seen = (max(0, first - NEAR), last + NEAR)
            who = faces.subject(note, *seen)
            out["near"] = who is not None
        if who and who.people > 1:
            if focus in SIDES:
                out["only"] = focus
            elif focus != "center" and (who.box[2] - who.box[0]) * _shares(size, window) > SPARE:
                out["only"] = faces.larger(note, *seen)  # a half of each is nobody
            one = out["only"] and faces.subject(note, *seen, out["only"])
            if one:
                who = one
            else:  # hardly ever there: better all of them than an empty place
                out["only"] = ""
        out["aim"] = _aim(size, window, who)
    if camera and "zoom" in camera:
        zoom = list(camera["zoom"])
        over = camera.get("over", [first, last])
    elif item.get("move") == "push":
        zoom, focus, over = PUSH, "face", [first, last]
    else:
        return out
    at = [0.5, 0.5]
    if who and focus != "center":
        box = _in_window(who.box, out)
        if who.people > 1:  # all of them stay in the picture
            most = max(1.0, SPARE / max(box[2] - box[0], box[3] - box[1], 0.01))
            zoom = [min(value, round(most, 3)) for value in zoom]
        middle = _in_window((*who.middle, *who.middle), out)
        at = [_hold(middle[i], AIM[i], max(zoom)) for i in (0, 1)]
    if zoom[0] != 1 or zoom[1] != 1:
        out["camera"] = {"zoom": zoom, "focus": at, "over": list(over)}
    return out


def _shares(size: tuple[int, int], window: tuple) -> float:
    """How many widths of the window the whole width of the picture takes, cropped to cover it."""
    return size[0] * max(window[2] / size[0], window[3] / size[1]) / window[2]


def still(project: Project, reel: Reel, clip: dict, frame: int) -> dict:
    """One frame of a clip as a picture of its own, with the same person in it: a single look may
    have found only the other one."""
    first, last = reel.span(clip)
    plain = {name: value for name, value in clip.items() if name not in ("camera", "move")}
    out = shot(project, reel, plain, frame, frame + 1, "full")
    whole = shot(project, reel, clip, first, last, "full")
    if whole["only"]:
        note = faces.known(project, reel.sources[clip["src"]])
        his = faces.looks_of(note, first, last, whole["only"])[_look_at(note, first, frame)]
        out["aim"] = whole["aim"]
        if his:
            x, y, w, h, _ = his[0]
            who = faces.Subject(1, (x + w / 2, y + h / 2), (x, y, x + w, y + h))
            out["aim"] = _aim(out["size"], out["window"], who)
    return out


def _look_at(note: dict, first: int, frame: int) -> int:
    """Which of the looks from `first` on shows this frame."""
    last = len(note["looks"]) - 1
    return min(frame // note["step"], last) - min(first // note["step"], last)


def worth_a_cover(project: Project, reel: Reel, clip: dict) -> list[tuple[int, float]]:
    """Every frame of the clip where all it shows were found, and how good they look there."""
    first, last = reel.span(clip)
    note = faces.known(project, reel.sources[clip["src"]])
    if note is None:
        return []
    side = shot(project, reel, clip, first, last, "full")["only"]
    looks = faces.looks_of(note, first, last, side)
    who = faces.subject(note, first, last, side)
    if who is None:
        return []
    out = []
    for frame in range(first, last):
        look = looks[_look_at(note, first, frame)]
        if len(look) == who.people:
            out.append((frame, min(box[4] * box[2] for box in look)))
    return out


def _aim(size: tuple[int, int] | None, window: tuple, who: faces.Subject | None) -> list[float]:
    """Which part of a picture that is wider or taller than the window is kept: 0 is the left or
    the top of it, 1 the other end. The middle of the face goes to the middle of the window."""
    if size is None or who is None:
        return [0.5, 0.5]
    scale = max(window[2] / size[0], window[3] / size[1])
    out = []
    for side, middle, whole in zip(size, who.middle, window[2:], strict=True):
        spare = side * scale - whole
        want = middle * side * scale - whole / 2
        out.append(round(min(1.0, max(0.0, want / spare)), 4) if spare > 1 else 0.5)
    return out


def _hold(middle: float, want: float, zoom: float) -> float:
    """The point the zoom goes to, so that at its closest the face stands at `want`, or as near to
    it as the edge of the picture allows."""
    if zoom <= 1:
        return 0.5
    return round(min(1.0, max(0.0, (middle - want / zoom) / (1 - 1 / zoom))), 4)


def _in_window(box: Box, shown: dict) -> Box:
    """From parts of the source to parts of the window, before the camera."""
    size, window = shown["size"], shown["window"]
    out = []
    for i in (0, 1):
        pick = max if shown["fit"] == "cover" else min
        scale = pick(window[2] / size[0], window[3] / size[1])
        long = size[i] * scale
        start = (window[2 + i] - long) * shown["aim"][i]
        out.append([(start + value * long) / window[2 + i] for value in (box[i], box[i + 2])])
    return out[0][0], out[1][0], out[0][1], out[1][1]


def zoom_at(camera: dict, frame: int) -> float:
    """The same curve as `render.moving`."""
    (a, b), (first, last) = camera["zoom"], camera["over"]
    p = min(1.0, max(0.0, (frame - first) / max(1, last - first - 1)))
    return a + (b - a) * p * p * (3 - 2 * p)


def on_screen(box: Box, shown: dict, frame: int) -> Box:
    """A box in parts of the source, in pixels of the reel at this frame of the source."""
    parts = list(_in_window(box, shown))
    if "camera" in shown:
        zoom = zoom_at(shown["camera"], frame)
        for i, focus in enumerate(shown["camera"]["focus"]):
            corner = focus * (1 - 1 / zoom)
            for k in (i, i + 2):
                parts[k] = (parts[k] - corner) * zoom
    x, y, w, h = shown["window"]
    return x + parts[0] * w, y + parts[1] * h, x + parts[2] * w, y + parts[3] * h


def offer(project: Project, reel: Reel, layout: str) -> list[dict]:
    """Edits that give the clips of one talking person a camera, for the agent to choose from.

    A cut on the same picture reads as a mistake; with another size of the shot it reads as editing.
    So the sizes change from clip to clip: a slow move closer, then a closer shot that stands. Only
    clips that nobody has given a camera to, and only where a face was measured. Of two people who
    do not fit together the larger one is taken: who speaks, the code does not know.
    """
    out: list[dict] = []
    sizes = ([1.0, 1.08], [1.14, 1.14], [1.0, 1.05], [1.08, 1.16])
    for clip in reel.data["clips"]:
        if "from" not in clip or "camera" in clip:
            continue
        note = faces.known(project, reel.sources[clip["src"]])
        who = faces.subject(note, *reel.span(clip))
        if who is None:
            continue
        shown = shot(project, reel, clip, *reel.span(clip), layout)
        if who.people > 1 and not shown["only"]:
            continue  # all of them are in the picture: that is worth more than a move
        one = faces.subject(note, *reel.span(clip), shown["only"])
        if (one.box[2] - one.box[0]) * _shares(shown["size"], shown["window"]) > 0.5:
            continue  # a face of half the picture leaves no room to come closer
        camera = {"zoom": sizes[len(out) % len(sizes)], "focus": shown["only"] or "face"}
        out.append({"op": "look", "clip": clip["id"], "camera": camera})
    return out


# --- faces in the finished reel ---------------------------------------------------------------


class Faces:
    """Faces as the viewer sees them, for every moment of the reel."""

    def __init__(self, project: Project, reel: Reel, layout: str):
        self.window = window_of(layout)
        self.shown: list[tuple[int, int, int, dict, dict | None]] = []
        self.unmeasured: list[str] = []
        for insert in reversed(reel.data["inserts"]):  # the last one added lies on top
            place = reel.insert_frames(insert)
            if place:
                self._add(project, reel, insert, place, insert["in"], layout)
        for clip in reel.data["clips"]:
            start, (first, last) = reel.starts[clip["id"]], reel.span(clip)
            self._add(project, reel, clip, (start, start + last - first), first, layout)

    def _add(self, project, reel, item, place, first, layout) -> None:
        source = reel.sources[item["src"]]
        note = faces.known(project, source)
        if note is None and item["src"] not in self.unmeasured:
            self.unmeasured.append(item["src"])
        look = shot(project, reel, item, first, first + place[1] - place[0], layout)
        self.shown.append((*place, first, look, note))

    def at(self, frame: int) -> list[Box]:
        """Boxes in pixels of the reel; an insert hides the faces under it."""
        for start, end, first, look, note in self.shown:
            if start <= frame < end:
                if note is None:
                    return []
                of_source = first + frame - start
                boxes = faces.looks_between(note, of_source, of_source + 1)[0]
                left, top, wide, high = self.window
                seen = []
                for x, y, w, h, _ in boxes:
                    box = on_screen((x, y, x + w, y + h), look, of_source)
                    if box[2] > left and box[0] < left + wide and box[3] > top:
                        if box[1] < top + high:
                            seen.append(box)
                return seen
        return []

    def between(self, start: int, end: int) -> list[tuple[int, Box]]:
        """(frame, box) for every look in [start, end)."""
        frames = [*range(start, end, faces.STEP), end - 1]
        return [(frame, box) for frame in frames for box in self.at(frame)]
