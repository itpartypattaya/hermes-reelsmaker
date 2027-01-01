"""An engine for the page of development and for the tests: the same files, made quickly.

It keeps its state in `jobs/state.json` as the real one does and joins the base from the sources
with one run of ffmpeg, so the player really shows the frames that the project asks for.
`tempo` is how long one step of the made-up work lasts, in seconds; 0 means: only on request.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from PIL import Image

FPS = 30


def make(view, tempo: float = 0.4):
    real = sys.modules[view.Engine.__module__]
    color = real.color

    class FakeEngine(view.Engine):
        def __init__(self):
            self.stopped: set[str] = set()
            self.lacks = ""  # what is missing on this machine, in the words of the real engine

        def python(self):
            if self.lacks:
                raise real.environment.NoLibraries(self.lacks)
            return sys.executable

        def status(self, project):
            path = project.folder / "jobs" / "state.json"
            for _ in range(50):  # Windows refuses to read a file that is being replaced
                try:
                    return json.loads(path.read_text("utf-8")) if path.exists() else None
                except (PermissionError, ValueError):
                    time.sleep(0.01)
            raise AssertionError("the state file cannot be read")

        def write(self, project, **state):
            path = project.folder / "jobs" / "state.json"
            path.parent.mkdir(exist_ok=True)
            draft = path.with_suffix(".part")
            draft.write_text(json.dumps({"at": time.time(), **state}), "utf-8")
            for _ in range(50):
                try:
                    draft.replace(path)
                    return
                except PermissionError:
                    time.sleep(0.01)

        def start(self, project, kind, rev=None):
            if kind != "setup":
                self.python()
            state = self.status(project)
            if state and state["state"] in view.BUSY:
                return
            self.stopped.discard(project.id)
            rev = project.load().rev
            self.write(project, kind=kind, rev=rev, state="start", percent=0)
            if tempo:
                threading.Thread(target=self.work, args=(project, kind), daemon=True).start()

        def stop(self, project, launch=""):
            state = self.status(project)
            if launch and state and launch != state.get("launch"):
                raise real.jobs.Told("Another work has begun since.", "not_that")
            self.stopped.add(project.id)
            if state and state["state"] in view.BUSY:
                self.write(project, kind=state["kind"], state="stopped")

        def work(self, project, kind):
            if kind == "setup":
                for percent in range(5, 100, 20):
                    step = "installing the media libraries" if percent < 30 else "downloading"
                    self.write(project, kind=kind, state="run", percent=percent, step=step)
                    time.sleep(tempo)
                self.lacks = ""
                return self.write(project, kind=kind, state="done", percent=100)
            reel = project.load()
            clips = [clip["id"] for clip in reel.data["clips"]]
            for number in range(len(clips) + 1):
                if project.id in self.stopped:
                    return
                percent = 90 * number // len(clips)
                facts = {"percent": percent, "step": "picture", "ready": clips[:number]}
                self.write(project, kind=kind, rev=reel.rev, state="run", **facts)
                time.sleep(tempo)
            facts = {"percent": 95, "step": "sound", "ready": clips}
            self.write(project, kind=kind, rev=reel.rev, state="run", **facts)
            self.join(project, kind)
            if project.id not in self.stopped:
                self.write(project, kind=kind, rev=reel.rev, state="done", percent=100)

        def join(self, project, kind="base"):
            """Cut the clips out of their sources and join them, frame for frame."""
            reel = project.load()
            inputs, graph = [], []
            for i, piece in enumerate(view._pieces(project, reel, self)):
                source = reel.sources[piece["src"]]
                path = str(project.folder / source["file"])
                if source["kind"] == "photo":
                    inputs += ["-loop", "1", "-framerate", "30", "-i", path]
                    trim = f"trim=end_frame={piece['n']}"
                else:
                    inputs += ["-i", path]
                    trim = (
                        f"trim=start_frame={piece['first']}:end_frame={piece['first'] + piece['n']}"
                    )
                graph.append(
                    f"[{i}:v]{trim},setpts=PTS-STARTPTS,scale=270:480,setsar=1,fps=30[v{i}]"
                )
            count = len(graph)
            graph.append("".join(f"[v{i}]" for i in range(count)) + f"concat=n={count}:v=1[v]")
            seconds = reel.footage / FPS
            tone = f"sine=frequency=330:duration={seconds}"
            name = "final" if kind == "final" else "base"
            out = real.jobs.result_path(project, name, reel)
            out.parent.mkdir(exist_ok=True)
            command = ["ffmpeg", "-y", "-v", "error", *inputs, "-f", "lavfi", "-i", tone]
            command += ["-filter_complex", ";".join(graph), "-map", "[v]", "-map", f"{count}:a"]
            command += ["-frames:v", str(reel.footage), "-g", "30", "-pix_fmt", "yuv420p"]
            command += ["-preset", "ultrafast", "-c:a", "aac", "-movflags", "+faststart"]
            part = out.with_suffix(".part.mp4")
            subprocess.run([*command, str(part)], check=True, stdin=subprocess.DEVNULL)
            part.replace(out)

        def cover(self, project, picture: Path):
            """As the renderer leaves it beside a draft."""
            out = real.jobs.result_path(project, "cover", project.load())
            out.parent.mkdir(exist_ok=True)
            out.write_bytes(picture.read_bytes())

        def suffixes(self):
            return {".mp4", ".mov", ".jpg", ".png", ".mp3"}

        def take(self, project, path: Path):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            for source in project.load().data["sources"]:
                if source["sha256"] == digest:
                    return {**source, "new": False}
            kind = "video" if path.suffix in (".mp4", ".mov") else "photo"
            kind = "music" if path.suffix == ".mp3" else kind
            target = project.folder / "sources" / f"{digest[:12]}{path.suffix}"
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(path.read_bytes())
            row = {"op": "add_source", "file": f"sources/{target.name}", "sha256": digest}
            row |= {"kind": kind, **({"frames": 90} if kind != "photo" else {})}
            answer = view.ops.edit(project, project.load().rev, "person", [row])
            return {**project.load().sources[answer["changes"][0]["source"]], "new": True}

        def stills(self, project, wanted):
            for path, frame, out in wanted:
                place, _, shade = str(frame).partition(":")
                if path.suffix in (".jpg", ".png"):
                    out.write_bytes(path.read_bytes())
                    self._paint(out, shade)
                    continue
                command = ["ffmpeg", "-v", "error", "-y", "-ss", f"{int(place) / FPS + 0.001:.4f}"]
                command += ["-i", str(path), "-frames:v", "1", "-q:v", "5", str(out)]
                subprocess.run(command, stdin=subprocess.DEVNULL)
                self._paint(out, shade)

        def _paint(self, out: Path, shade: str) -> None:
            if shade:
                with Image.open(out) as plain:
                    color.painted(plain.convert("RGB"), color.from_short(shade)).save(out, "JPEG")

    return FakeEngine()
