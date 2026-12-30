"""What runs outside of the process of Hermes.

    python -m reelsmaker work <project folder> <launch>                the worker, see `jobs`
    python -m reelsmaker take <project folder> <file> [agent|person]   copy a file in
    python -m reelsmaker look <project folder> <picture> [file frame...]     a picture
    python -m reelsmaker stills <project folder> [file frame picture...]     small ones
    python -m reelsmaker model <project folder>              download the speech and face models
    python -m reelsmaker brand <data folder> import <folder>           take a brand in
    python -m reelsmaker brand <data folder> save <slug> <json>        make or change a brand
    python -m reelsmaker entrance <project folder> <minutes> [local]   the page, see `entrance`
    python -m reelsmaker doctor <folder of projects>

Files from outside are opened by native decoders. A damaged file may bring such a decoder down,
and then it must not take Hermes with it. This also lets the media libraries live in an
environment of their own. The answer is one line of JSON, the last one.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from . import brand, faces
from .project import Project, ProjectError


def answer(command: str, folder: Path, rest: list[str]) -> Any:
    if command == "doctor":
        from . import doctor

        return doctor.check(folder)
    if command == "model":
        from . import speech

        faces.download(faces.model_path(Project(folder)))
        have = speech.installed()
        if not have:
            speech.download(next(iter(speech.MODELS)))
        return (have or speech.installed())[0]
    if command == "brand":  # `folder` is the data folder; fonts and logos are opened here
        action, *values = rest
        if action == "import":
            return brand.take_folder(folder, Path(values[0]))
        return brand.save(folder, values[0], json.loads(values[1]))
    project = Project.open(folder.parent, folder.name)
    from . import media

    if command == "take":
        return media.take(project, Path(rest[0]), *rest[1:])
    if command == "look":
        out = Path(rest[0])
        if rest[1:]:
            picture = media.strip(Path(rest[1]), [int(frame) for frame in rest[2:]])
        else:
            picture = media.sheet(project, project.load().data["sources"])
        out.write_bytes(picture)
        return {"file": str(out)}
    if command == "stills":
        for file, frame, out in zip(rest[0::3], rest[1::3], rest[2::3], strict=True):
            draft = Path(out).with_suffix(".part")
            try:
                picture = media.still(Path(file), int(frame))
                picture.thumbnail((960, 480))
                picture.save(draft, "JPEG", quality=80)
                draft.replace(out)
            except Exception as error:  # one place of one film: the others are still wanted
                print(f"{Path(file).name}, frame {frame}: {error}", file=sys.stderr)
            finally:
                draft.unlink(missing_ok=True)
        return len(rest) // 3
    raise SystemExit(f"unknown command {command}")


def main() -> None:
    command, folder, *rest = sys.argv[1:]
    place = Path(folder).resolve()
    if command == "work":
        from .jobs import work

        work(place, *rest)
        return
    if command == "entrance":
        from .entrance import serve

        serve(Project.open(place.parent, place.name), float(rest[0]), "local" in rest)
        return
    try:
        said = {"answer": answer(command, place, rest)}
    except ProjectError as error:
        said = {"error": str(error), "code": error.code}
    print(json.dumps(said))


main()
