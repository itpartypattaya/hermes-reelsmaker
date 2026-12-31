"""Where the faces are in a film or a photo: measured, never guessed.

The model is YuNet, 232 KB, the one of OpenCV's own collection. It runs on onnxruntime, which the
speech library brings anyway, so OpenCV is not needed. The measurement is kept beside the project,
bound to the hash of the file, and read by all who place something: the crop, the camera, the
titles, the checks. Those need nothing but the standard library.

A box is [x, y, width, height, confidence], in parts of the upright picture: 0.5 is its middle.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import subprocess
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from .project import FPS, Project, ProjectError, _patiently, _write

MODEL = "face_detection_yunet_2023mar.onnx"
SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
SOURCE = (  # MIT, Shiqi Yu
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/"
    f"f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet/{MODEL}"
)
SIDE = 640  # the model takes pictures of this size and no other
STEP = 8  # frames between two looks
HUNG = 60  # seconds without any work of ffmpeg
SURE = 0.85  # such a box is always a face
LEAST = 0.6
NEAR = 2 * FPS // STEP  # looks around one, to compare sizes with


class NoFaceModel(ProjectError):
    code = "no_face_model"


class Subject(NamedTuple):
    """Who is seen for a while: one person, or several taken together."""

    people: int
    middle: tuple[float, float]
    box: tuple[float, float, float, float]  # left, top, right, bottom of all the places


# --- the model --------------------------------------------------------------------------------


def model_path(project: Project) -> Path:
    """`projects` stands in the data folder of the plugin, and the model beside it."""
    return model_in(project.folder.parent.parent)


def model_in(home: Path) -> Path:
    named = os.environ.get("REELSMAKER_FACE_MODEL")
    return Path(named) if named else home / "models" / MODEL


def download(path: Path) -> None:
    """Only after the person's yes: it is a part of `setup`."""
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        with urllib.request.urlopen(SOURCE, timeout=60) as answer:
            content = answer.read(1 << 20)
        if hashlib.sha256(content).hexdigest() != SHA256:
            raise NoFaceModel("The face model came damaged, try again.")
        draft.write_bytes(content)
        os.replace(draft, path)
    except OSError as error:
        raise NoFaceModel(f"The face model did not come: {error}") from error
    finally:
        draft.unlink(missing_ok=True)


class Finder:
    def __init__(self, model: Path):
        if not model.exists():
            raise NoFaceModel("There is no face model on this machine.")
        import onnxruntime

        quiet = onnxruntime.SessionOptions()
        quiet.log_severity_level = 3
        self.net = onnxruntime.InferenceSession(
            str(model), quiet, providers=["CPUExecutionProvider"]
        )
        self.names = [out.name for out in self.net.get_outputs()]

    def look(self, picture: Any) -> list[list[float]]:
        """Boxes in the pixels of a BGR picture of SIDE by SIDE, the surest first."""
        import numpy as np

        feed = {"input": picture.transpose(2, 0, 1)[None].astype(np.float32)}
        out = dict(zip(self.names, self.net.run(None, feed), strict=True))
        found = []
        for stride in (8, 16, 32):
            likely = np.clip(out[f"cls_{stride}"][0, :, 0], 0, 1)
            there = np.clip(out[f"obj_{stride}"][0, :, 0], 0, 1)
            score = np.sqrt(likely * there)
            for i in np.flatnonzero(score >= LEAST):
                row, column = divmod(int(i), SIDE // stride)
                dx, dy, w, h = (float(value) for value in out[f"bbox_{stride}"][0, i])
                w, h = np.exp(w) * stride, np.exp(h) * stride
                x, y = (column + dx) * stride - w / 2, (row + dy) * stride - h / 2
                found.append([x, y, float(w), float(h), float(score[i])])
        found.sort(key=lambda box: -box[4])
        kept: list[list[float]] = []
        for box in found:
            if all(_shared(box, other) < 0.3 for other in kept):
                kept.append(box)
        return kept


def _shared(a: list[float], b: list[float]) -> float:
    wide = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    high = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    both = wide * high
    return both / (a[2] * a[3] + b[2] * b[3] - both) if both else 0.0


# --- measuring --------------------------------------------------------------------------------


def measure(path: Path, photo: bool, model: Path, say: Callable[[float], None] = lambda _: None):
    """The boxes of one file at every STEP-th frame. Runs in the worker, never in Hermes."""
    finder = Finder(model)  # first: without a model nothing else is needed

    import numpy as np

    from . import media
    from .render import Watch

    if photo:
        from PIL import Image

        with Image.open(path) as opened:
            width, height = opened.size
        frames = 1
    else:
        known = media.probe(path)
        width, height, frames = known.width, known.height, known.moves
    scale = SIDE / max(width, height)
    small = (max(2, round(width * scale)), max(2, round(height * scale)))
    chain = f"scale={small[0]}:{small[1]},pad={SIDE}:{SIDE}:0:0,format=bgr24"
    if not photo:
        # Counted from the start of the film: when its picture begins later than its sound, the
        # looks before that are at the first picture and not at a later one.
        chain = f"fps={FPS}/{STEP}:start_time=0:round=up,{chain}"
        if known.frames > frames:  # the last picture stands there while the sound goes on
            chain = media.LASTS + chain
    command = ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe"]
    command += ["-i", str(path), "-map", "0:V:0", "-vf", chain]
    command += ["-frames:v", "1"] if photo else []
    command += ["-f", "rawvideo", "pipe:1"]
    size = SIDE * SIDE * 3
    looks: list[list] = []
    reader = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    watch = Watch(reader, HUNG, most=math.inf)  # an hour of film is long work and not a hung one
    code = None
    try:
        while len(raw := reader.stdout.read(size)) == size:
            watch.idle = True  # it waits for us
            looks.append(finder.look(np.frombuffer(raw, np.uint8).reshape(SIDE, SIDE, 3)))
            say(min(1.0, len(looks) * STEP / frames))
            watch.idle = False
        code = reader.wait(HUNG)
    except subprocess.TimeoutExpired:
        pass  # it has given everything and does not end
    finally:
        watch.stop()
        reader.stdout.close()
        reader.kill()
        reader.wait(HUNG)
    # A part taken for the whole would leave the camera on a person who is no longer there.
    if code or not looks or len(looks) < (1 if photo else frames / STEP - 2):
        raise media.BadFile(f"{path.name} cannot be read to its end to look for faces.")
    looks = _without_false(looks, small[0], alone=photo)
    parts = [
        [
            [round(v, 4) for v in (x / small[0], y / small[1], w / small[0], h / small[1])]
            + [round(sure, 2)]
            for x, y, w, h, sure in look
        ]
        for look in looks
    ]
    if not photo and known.frames > frames:
        parts += parts[-1:] * (math.ceil(known.frames / STEP) - len(parts))
    return {"width": width, "height": height, "step": STEP, "looks": parts}


def _without_false(looks: list[list], width: int, alone: bool) -> list[list]:
    """Knees, folded hands and shoulders are taken for faces now and then, with low confidence.

    The rules come from it-reelsmaker, where they were measured on real reels: a sure box always
    stays; a weak one goes when it is under the chin of a sure face, or when two signs agree.
    """
    sizes = [[box[2] for box in look if box[4] >= SURE] for look in looks]
    kept = []
    for i, look in enumerate(looks):
        sure = [box for box in look if box[4] >= SURE]
        around = [size for near in sizes[max(0, i - NEAR) : i + NEAR + 1] for size in near]
        usual = statistics.median(around) if around else None
        beside = [box for near in looks[max(0, i - 1) : i] + looks[i + 1 : i + 2] for box in near]
        kept.append(
            [box for box in look if box[4] >= SURE or not _false(box, sure, usual, beside, width)]
            if not alone
            else sure or look
        )
    return kept


def _false(box: list, sure: list, usual: float | None, beside: list, width: int) -> bool:
    x, y, w, h, confidence = box
    middle = x + w / 2
    for face in sure:
        if y > face[1] + 0.9 * face[3] and abs(middle - face[0] - face[2] / 2) <= face[2]:
            return True  # hands or knees of the same person
        if y > face[1] + 1.5 * face[3] and w < 0.75 * face[2]:
            return True
    signs = [
        any(y > face[1] + 0.9 * face[3] for face in sure),
        h < 1.05 * w,  # a face is taller than wide
        usual is not None and not 0.35 * usual <= w <= 1.8 * usual,
        confidence < 0.8 and not any(_shared(box, other) > 0.3 for other in beside),
        x <= width / 180 or x + w >= width - width / 180,
    ]
    return sum(signs) >= 2


# --- kept beside the project ------------------------------------------------------------------


def _note_path(project: Project, source_id: str) -> Path:
    return project.folder / "analysis" / f"{source_id}-faces.json"


def _note(project: Project, source: dict) -> dict:
    path = _note_path(project, source["id"])
    if not path.exists():
        return {}
    note = json.loads(_patiently(path.read_bytes).decode("utf-8"))
    return note if note.get("sha256") == source["sha256"] else {}


def known(project: Project, source: dict) -> dict | None:
    """What was measured in this source; None while nobody has looked."""
    note = _note(project, source)
    return note if "looks" in note else None


def failed(project: Project, source: dict) -> bool:
    """Somebody has looked, and the file could not be read to its end."""
    return "failed" in _note(project, source)


def unseen(project: Project) -> list[dict]:
    sources = project.load().data["sources"]
    return [s for s in sources if s["kind"] in ("video", "photo") and known(project, s) is None]


def find(project: Project, sources: list[dict], say: Callable[[float], None]) -> None:
    """Measure what is not measured yet. Raises NoFaceModel when there is nothing to do it with.
    A film that cannot be measured is noted down as such: the reel is made without its faces."""
    from .media import BadFile

    model = model_path(project)
    for number, source in enumerate(sources):

        def part(share: float, number: int = number) -> None:
            say((number + share) / len(sources))

        part(0)
        try:
            note = measure(project.folder / source["file"], source["kind"] == "photo", model, part)
        except BadFile as error:
            note = {"failed": str(error)}
        path = _note_path(project, source["id"])
        path.parent.mkdir(exist_ok=True)
        _write(path, {"sha256": source["sha256"], **note})


# --- asking -----------------------------------------------------------------------------------


def looks_between(note: dict, first: int, last: int) -> list[list]:
    """The looks at the frames [first, last) of a source, at least one; a photo has only one."""
    looks, step = note["looks"], note["step"]
    begin = min(first // step, len(looks) - 1)
    return looks[begin : max(begin + 1, -(-last // step))]


def subject(note: dict | None, first: int, last: int, side: str = "") -> Subject | None:
    """Who is in the picture during these frames; None: nobody, or nobody has looked.

    `side`, left or right, takes one of several people."""
    if note is None:
        return None
    looks = looks_of(note, first, last, side)
    seen = [look for look in looks if look]
    if 3 * len(seen) < len(looks) or not seen:
        return None
    people = 1
    while sum(len(look) > people for look in seen) > len(seen) / 4:
        people += 1

    def edge(pick: Callable[[list], float], share: float) -> float:
        values = sorted(pick(look) for look in seen)
        return values[round(share * (len(values) - 1))]

    # Without the few looks where somebody jerked the head or a stranger went by.
    left = edge(lambda look: min(box[0] for box in look), 0.05)
    top = edge(lambda look: min(box[1] for box in look), 0.05)
    right = edge(lambda look: max(box[0] + box[2] for box in look), 0.95)
    low = edge(lambda look: max(box[1] + box[3] for box in look), 0.95)
    if people == 1:
        middle = (
            statistics.median(look[0][0] + look[0][2] / 2 for look in seen),
            statistics.median(look[0][1] + look[0][3] / 2 for look in seen),
        )
    else:
        middle = ((left + right) / 2, (top + low) / 2)
    return Subject(people, middle, (left, top, right, low))


def looks_of(note: dict, first: int, last: int, side: str = "") -> list[list]:
    """The looks at the people the shot is about, or at the one of them on this side."""
    looks = [_main(look) for look in looks_between(note, first, last)]
    return _one_of(looks, side) if side else looks


def larger(note: dict, first: int, last: int) -> str:
    """The side of the one who sits closer to the camera, "" when they cannot be told apart."""
    wide = {}
    for side in ("left", "right"):
        if subject(note, first, last, side):  # somebody who is there most of the time
            seen = [look[0][2] for look in looks_of(note, first, last, side) if look]
            wide[side] = statistics.median(seen)
    return max(wide, key=lambda side: wide[side]) if len(wide) else ""


def _one_of(looks: list[list], side: str) -> list[list]:
    """The same person in every look, also in those where the other one was not found."""
    pairs = [sorted(box[0] + box[2] / 2 for box in look) for look in looks if len(look) > 1]
    if not pairs:
        return looks
    ends = [statistics.median(pair[0] for pair in pairs)]
    ends.append(statistics.median(pair[-1] for pair in pairs))
    want, other = ends if side == "left" else ends[::-1]

    def his(box: list) -> bool:
        middle = box[0] + box[2] / 2
        return abs(middle - want) < abs(middle - other)

    return [sorted(filter(his, look), key=lambda box: -box[2])[:1] for look in looks]


def _main(look: list[list]) -> list[list]:
    """Faces of the people the shot is about, the largest first; not of passers-by behind them."""
    ordered = sorted(look, key=lambda box: -box[2])
    return [box for box in ordered if box[2] >= 0.5 * ordered[0][2]]
