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

from . import environment, media, sound
from .chrome import PROFILE, Chrome, ChromeError, find_chromium
from .project import FPS, Project, ProjectError, Reel

WIDTH, HEIGHT = 1080, 1920
PIECE = 10 * FPS
STAGE = Path(__file__).resolve().parent / "stage"
FONT = ("Inter", STAGE / "fonts" / "InterVariable.ttf")
QUALITY = {
    "final": {"width": WIDTH, "preset": "medium", "crf": 18},
    "draft": {"width": WIDTH // 2, "preset": "veryfast", "crf": 26},
}
# For the player of the Studio: the picture without graphics, which it draws over it by itself.
# Light enough to travel from a server, with a key picture every second to jump to.
BASE = {"width": WIDTH // 2, "preset": "veryfast", "crf": 26, "most": "1200k", "key": FPS}
# Until brands arrive every reel is dark letters on a white plate: readable over anything.
PLAIN = {
    "primary": "#16181D",
    "accent": "#FFFFFF",
    "light": "#FFFFFF",
    "textOnPrimary": "#FFFFFF",
    "textOnAccent": "#16181D",
}
PUSH = [1.0, 1.08]
FACE = [0.5, 0.4]  # where a face usually is, until faces are measured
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


def job_of(project: Project, reel: Reel) -> dict:
    """The reel in frames and files, ready for `render`. Refuses what it cannot show."""
    data = reel.data
    if not data["clips"]:
        raise NotYet("The reel is empty: there is nothing to show yet.")
    stage = stage_of(project, reel)
    for name, what in (("scenes", "scenes"), ("cover", "a cover")):
        if data.get(name):
            raise NotYet(f"This version cannot draw {what} yet. Remove it and make the reel again.")
    if data.get("layout", "full") != "full":
        raise NotYet("This version can only show the video over the whole screen.")
    style = data["captions"].get("style", "plate")
    if style not in ("plate", "none"):
        raise NotYet(f"There is no caption style {style}: use plate or none.")
    info = {
        source_id: media.probe(project.folder / source["file"])
        for source_id, source in reel.sources.items()
        if source["kind"] == "video"
        and any(source_id == item["src"] for item in data["clips"] + data["inserts"])
    }

    def shown(item: dict) -> dict:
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
        if "camera" in item and "zoom" in item["camera"]:
            out["camera"] = {"zoom": item["camera"]["zoom"], "focus": FACE}
        elif item.get("move") == "push":
            out["camera"] = {"zoom": PUSH, "focus": [0.5, 0.5]}
        return out

    clips = []
    for clip in data["clips"]:
        first, last = reel.span(clip)
        video = info.get(clip["src"])
        clips.append(
            {
                **shown(clip),
                "in": first,
                "out": last,
                "speech": "from" in clip,
                "sound": bool(video and video.sound and clip.get("sound") != "off"),
            }
        )
    inserts = []
    for insert in data["inserts"]:
        place = reel.insert_frames(insert)
        if place is None:
            continue
        if insert.get("sound") == "on":
            raise NotYet(f"The sound of insert {insert['id']} cannot be mixed in yet.")
        inserts.append(
            {**shown(insert), "in": insert["in"], "at": place[0], "n": place[1] - place[0]}
        )
    job = {"clips": clips, "inserts": inserts, "stage": stage}
    if "music" in data:
        track = project.folder / data["music"]["file"]
        job["music"] = {"file": str(track), "level": data["music"].get("level", -22)}
    return job


def stage_of(project: Project, reel: Reel) -> dict:
    """What the page draws. The renderer and the Studio both take it from here, so they agree."""
    stage: dict = {"font": FONT[0], "brand": PLAIN}
    words = caption_words(reel) if reel.data["captions"].get("style", "plate") == "plate" else []
    if words:
        spans = [
            [round(reel.starts[clip["id"]] / FPS, 4), round((reel.starts[clip["id"]] + n) / FPS, 4)]
            for clip in reel.data["clips"]
            for first, last in [reel.span(clip)]
            for n in [last - first]
        ]
        stage["captions"] = {"words": words, "spans": spans}
    return stage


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

        i = lo
        while i < hi:
            fix = fixes.get(words[i].id)
            count = len(fix["words"]) if fix else 1
            text = fix["text"].split() if fix else [words[i].text]
            start, end = at(words[i].shown[0]), at(words[i + count - 1].shown[1])
            i += count
            if end <= start:  # a shift by hand has taken the whole word out of the clip
                continue
            step = (end - start) / max(1, len(text))
            for k, piece in enumerate(text):
                begin = round(start + k * step, 4)
                finish = round(start + (k + 1) * step, 4)
                out.append({"text": piece, "start": begin, "end": finish, "seg": number})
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


def fitted(fit: str) -> str:
    scale = "increase" if fit == "cover" else "decrease"
    fill = f"crop={WIDTH}:{HEIGHT}"
    if fit == "contain":
        fill = f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2"
    return (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio={scale}:force_divisible_by=2:"
        "flags=bicubic+accurate_rnd+full_chroma_int:out_color_matrix=bt709:out_range=tv,"
        f"{fill},setsar=1,format=yuv420p,{BT709}"
    )


def moving(camera: dict | None, done: int, total: int) -> str:
    """A smooth zoom. `perspective` moves by fractions of a pixel, zoompan jumps by whole ones."""
    if not camera or camera["zoom"][0] == camera["zoom"][1] == 1:
        return ""
    (a, b), (fx, fy) = camera["zoom"], camera["focus"]
    p = f"min(1,(on+{done})/{max(1, total - 1)})"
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
    return out


def command(piece: dict, box: tuple | None, outputs: list[tuple[str, dict, Path]]) -> list[str]:
    """One run of ffmpeg. An output is ("reel" or "base", its quality, its file); the base is the
    same picture before the graphics are laid over it."""
    inputs: list[str] = []
    graph: list[str] = []

    def number() -> int:
        return inputs.count("-i")

    def picture(item: dict, first: int, count: int, camera: str) -> str:
        i = number()
        look = f"{fitted(item['fit'])}"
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
    camera = moving(clip.get("camera"), piece["done"], piece["total"])
    graph.append(f"{picture(clip, piece['in'], piece['n'], camera)},format=yuv444p[v]")
    for insert in piece["inserts"]:
        count = insert["to"] - insert["from"]
        camera = moving(insert.get("camera"), insert["skip"], insert["n"])
        over = picture(insert, insert["in"] + insert["skip"], count, camera)
        graph.append(f"{over},format=yuv444p,setpts=PTS+{insert['from']}/({FPS}*TB)[i]")
        graph.append(
            "[v][i]overlay=0:0:format=yuv444:eof_action=pass:"
            f"enable='between(n,{insert['from']},{insert['to'] - 1})'[v]"
        )
    kinds = [kind for kind, _, _ in outputs]
    if kinds == ["reel", "base"]:
        graph.append("[v]split[v][base]")
    elif kinds == ["base"]:
        graph.append("[v]null[base]")
    if box:
        # Blended in 4:4:4 and BT.709: in 4:2:0 the edge of a plate mixes with the transparent
        # black around it, and without the matrix the scaler takes BT.601.
        i = number()
        inputs.extend(["-f", "image2pipe", "-framerate", str(FPS), "-c:v", "png", "-i", "pipe:0"])
        graph.append(
            f"[{i}:v]scale=in_range=pc:out_range=tv:out_color_matrix=bt709:"
            "flags=accurate_rnd+full_chroma_int,format=yuva444p[g];"
            f"[v][g]overlay={box[0]}:{box[1]}:format=yuv444[v]"
        )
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


# --- the page with the graphics ---------------------------------------------------------------


class Stage:
    """The page that draws, opened when it is needed and again after any failure."""

    def __init__(self, exe: Path, props: dict, folder: Path, extra: tuple = ()):
        self.exe, self.props, self.folder, self.extra = exe, props, folder, extra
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
                + 'content="default-src \\'none\\'; style-src \\'unsafe-inline\\'">';
                document.body.style.margin = 0;
                document.body.appendChild(document.createElement('div')).id = 'stage'; 1"""
            )
            chrome.js((STAGE / "stage.js").read_text(encoding="utf-8") + ";1")
            family, file = FONT
            font = base64.b64encode(file.read_bytes()).decode()
            chrome.js(f"ReelStage.loadFont({json.dumps(family)}, '{font}')", 30)
            props = json.dumps(self.props)
            chrome.js(f"globalThis.S = ReelStage.createStage(stage, {props}); 1", 60)
        except BaseException:
            chrome.close()
            raise
        self.chrome = chrome
        return chrome

    def close(self) -> None:
        if self.chrome:
            self.chrome.close()
            self.chrome = None


# --- the reel ---------------------------------------------------------------------------------


def engine_version(exe: Path) -> str:
    """What the finished pieces were made with: a change of any of it makes them stale."""
    parts = [Path(__file__), Path(__file__).with_name("chrome.py"), STAGE / "stage.js", FONT[1]]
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
    hook: Callable | None = None,
    hung: float = 60,
) -> dict:
    """Make the file, and with `base` the same reel without graphics beside it.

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
    stage = Stage(exe, job["stage"], own)
    maker = _Maker(
        stage, folder, own, QUALITY[quality], engine_version(exe), say, hook, hung, total
    )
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
            if piece["done"] + piece["n"] == piece["total"]:
                clips = [*clips, piece["clip"]["id"]]
                say(ready=clips)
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
        "used": [path.name for made in ready for path in made.values()],
    }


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
        made = {"reel": self.folder / f"{self._name(piece, self.quality, [box, drawn])}.mp4"}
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
                box = None
            self._encode(piece, graphics, box, page, parts)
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
        facts = [
            [clip, piece["in"], piece["n"], piece["done"], piece["total"]],
            [look(insert) for insert in piece["inserts"]],
            [graphics, quality, self.engine],
        ]
        return hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:24]

    def _progress(self, piece: dict, done: int) -> None:
        self.say(percent=int(90 * (piece["at"] + done) / self.total), step="picture")

    def _encode(
        self, piece: dict, graphics: dict, box: tuple | None, page: Chrome, parts: list
    ) -> None:
        log = self.own / "ffmpeg.log"
        with open(log, "wb") as errors:
            ffmpeg = subprocess.Popen(
                command(piece, box, parts),
                stdin=subprocess.PIPE if box else subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=errors,
            )
            watch = _Watch(ffmpeg, self.hung)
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


class _Watch:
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
