"""The Studio outside Hermes: the shipped `desktop/plugin.js` and the real backend on a plain page.

    python studio/mock/server.py DATA PORT --modules NODE_MODULES [--tokens FILE.css] [--tempo S]
        [--real]

NODE_MODULES is a folder with react and react-dom. FILE.css gives the roles of the Hermes theme;
without it the page uses plain colours of its own. The fonts that it names lie beside it. The page
takes ?view=panel|page|phone, ?theme=light|dark, ?lang=ru|en and ?reel=ID. With --real the work is
done by the engine of the plugin: it takes ffmpeg, Chromium and the media libraries.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import subprocess
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}
FONTS = (".ttf", ".woff2")


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def vendor(modules: Path, out: Path) -> None:
    """React as one file: Hermes gives plugins its own copy, here it comes from NODE_MODULES."""
    if out.exists():
        return
    entry = out.with_name("entry.js")
    entry.write_text(
        "import * as React from 'react'\nimport * as jsx from 'react/jsx-runtime'\n"
        "import { createRoot } from 'react-dom/client'\n"
        "export { React, jsx, createRoot }\n"
    )
    command = ["bun", "build", str(entry), "--outfile", str(out), "--target", "browser"]
    command += ["--define", 'process.env.NODE_ENV="production"']
    link = out.with_name("node_modules")
    if not link.exists():
        import shutil

        shutil.copytree(modules, link)
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


def app(data: Path, tempo: float, tokens: Path | None, real: bool = False):
    from fastapi import Body, FastAPI, HTTPException
    from fastapi.responses import Response

    backend = load("studio_backend", ROOT / "dashboard" / "plugin_api.py")
    engine = load("studio_engine", HERE / "engine.py").make(backend.view, tempo)
    demo = load("studio_demo", HERE / "demo.py")
    panel = backend.Panel(None if real else engine)
    events = types.SimpleNamespace(emit=lambda name, facts: True)
    own = types.SimpleNamespace(data_dir=data, events=events, settings={})
    page = FastAPI()
    given = Body()  # noqa: F841
    hermes = load("studio_hermes", HERE / "hermes.py")
    hermes.mount(page, panel, own, "/api/plugins/hermes-reelsmaker")
    projects = data / "projects"

    @page.post("/mock/demo")
    def make_demo(base: bool = True):
        name = demo.build(
            backend.Project, backend.ops.edit, projects, data / "material", plain=real
        )
        project = backend.Project.open(projects, name)
        if base and not real:
            engine.join(project)
        return {"id": name}

    @page.post("/mock/base/{reel}/{kind}")
    def join(reel: str, kind: str):
        engine.join(backend.Project.open(projects, reel), kind)
        return {}

    @page.post("/mock/cover/{reel}")
    def cover(reel: str):
        engine.cover(backend.Project.open(projects, reel), data / "material" / "beans.png")
        return {}

    @page.post("/mock/lacks")
    def lacks(facts: dict = given):
        engine.lacks = facts["text"]
        return {}

    @page.post("/mock/state/{reel}")
    def state(reel: str, facts: dict = given):
        project = backend.Project.open(projects, reel)
        if facts:
            engine.write(project, **facts)
        else:
            (project.folder / "jobs" / "state.json").unlink(missing_ok=True)
        return {}

    @page.post("/mock/make/{reel}/{kind}")
    def make(reel: str, kind: str):
        (panel.engine or backend.view.Engine(own)).start(backend.Project.open(projects, reel), kind)
        return {}

    @page.post("/mock/agent/{reel}")
    def agent(reel: str, edits: list = given):
        project = backend.Project.open(projects, reel)
        return backend.ops.edit(project, project.load().rev, "agent", edits)

    @page.post("/mock/say/{reel}")
    def say(reel: str, facts: dict = given):
        """One more film, with these words in it, at the end of the reel."""
        project, said = backend.Project.open(projects, reel), facts["text"].split()
        words = [(word, i * 0.4, i * 0.4 + 0.3) for i, word in enumerate(said)]
        film = {**project.load().data["sources"][0], "sha256": hashlib.sha256(b"say").hexdigest()}
        film = {name: film[name] for name in ("file", "sha256", "kind", "frames")}
        source = {"op": "add_source", **film, "transcript": project.write_transcript(words)}
        rev = project.load().rev
        added = backend.ops.edit(project, rev, "agent", [source])["changes"][0]["source"]
        clip = {"op": "add_clip", "src": added, "from": "w1", "to": f"w{len(words)}"}
        return backend.ops.edit(project, rev + 1, "agent", [{**clip, "after": "end"}])

    @page.post("/mock/lost/{reel}")
    def lose(reel: str, facts: dict = given):
        jobs = sys.modules[backend.view.Engine.__module__].jobs
        for name, code in facts.items():
            jobs.lose(backend.Project.open(projects, reel), name, name, code)
        return {}

    @page.post("/mock/name/{reel}/{source}")
    def call(reel: str, source: str, facts: dict = given):
        engine.name(backend.Project.open(projects, reel), source, facts["names"])
        return {}

    @page.post("/mock/recover/{reel}")
    def recover(reel: str):
        """The last version and the reel are spoiled, and the agent brings back the one before."""
        project = backend.Project.open(projects, reel)
        (project.folder / "history" / f"{project.load().rev:06d}.json").write_bytes(b"{")
        (project.folder / "reel.json").write_bytes(b"{")
        project.recover()
        return {"rev": project.load().rev}

    @page.get("/mock/file/{reel}/{name}")
    def raw(reel: str, name: str):
        return backend.Project.open(projects, reel).load().data.get(name)

    @page.get("/{path:path}")
    def file(path: str):
        if path == "tokens.css":
            content = tokens.read_text("utf-8") if tokens else ""
            return Response(content, media_type="text/css")
        folder = {"vendor.js": data, "desktop/plugin.js": ROOT}.get(path, HERE)
        if tokens and path.endswith(FONTS):
            folder = tokens.parent
        found = (folder / (path or "index.html")).resolve()
        if not found.is_relative_to(folder.resolve()) or not found.is_file():
            raise HTTPException(404)
        kind = TYPES.get(found.suffix, "application/octet-stream")
        headers = {"cache-control": "no-store"}
        return Response(found.read_bytes(), media_type=kind, headers=headers)

    return page


if __name__ == "__main__":
    import uvicorn

    options = argparse.ArgumentParser()
    options.add_argument("data", type=Path)
    options.add_argument("port", type=int)
    options.add_argument("--modules", type=Path, required=True)
    options.add_argument("--tokens", type=Path)
    options.add_argument("--tempo", type=float, default=0.4)
    options.add_argument("--real", action="store_true", help="the engine of the plugin itself")
    given = options.parse_args()
    folder = given.data.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    vendor(given.modules.resolve(), folder / "vendor.js")
    uvicorn.run(
        app(folder, given.tempo, given.tokens, given.real),
        host="127.0.0.1",
        port=given.port,
        log_level="warning",
    )
