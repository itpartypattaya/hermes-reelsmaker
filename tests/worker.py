"""A second process for the tests: python worker.py MODE ROOT PROJECT [ARGUMENT ...]"""

from __future__ import annotations

import os
import stat
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from reelsmaker import ops  # noqa: E402
from reelsmaker.project import Conflict, Project  # noqa: E402

LONG_TEXT = "Длинная инструкция, чтобы запись занимала заметное время. " * 2000


def die_at(point: str) -> None:
    """Make the process vanish in the middle of saving, the way a power cut or a kill does.

    "fsync-2" dies when the second file is about to reach the disk, with only half of it written;
    "replace-2" dies with the second file written but not yet moved into place.
    """
    name, number = point.split("-")
    calls = {"fsync": 0, "replace": 0}
    real = {"fsync": os.fsync, "replace": os.replace}

    def fsync(handle):
        if stat.S_ISREG(os.fstat(handle).st_mode):
            calls["fsync"] += 1
            if name == "fsync" and calls["fsync"] == int(number):
                os.ftruncate(handle, os.fstat(handle).st_size // 2)
                os._exit(9)
        return real["fsync"](handle)

    def replace(source, target):
        calls["replace"] += 1
        if name == "replace" and calls["replace"] == int(number):
            os._exit(9)
        return real["replace"](source, target)

    os.fsync, os.replace = fsync, replace


def wait_for(path: Path) -> None:
    deadline = time.monotonic() + 20
    while not path.exists():
        if time.monotonic() > deadline:
            raise SystemExit(f"{path.name} never appeared")
        time.sleep(0.01)


def main(mode: str, root: str, project_id: str, *args: str) -> None:
    project = Project.open(Path(root), project_id)
    if mode == "die":
        die_at(args[0])
        ops.edit(project, project.load().rev, "agent", [{"op": "set", "brand": "new"}])
    elif mode == "spin":
        # Save without a pause and report every revision that is safely in place.
        while True:
            rev = project.load().rev
            text = [{"op": "set", "brand": f"brand-{rev}"}]
            print(ops.edit(project, rev, "agent", text)["rev"], flush=True)
    elif mode == "slow":
        # Stop inside the edit, after the revision was checked, until the rival has tried too.
        apply = ops._apply

        def slowly(*arguments):
            Path(args[0], "inside").touch()
            wait_for(Path(args[0], "rival"))
            time.sleep(0.7)
            return apply(*arguments)

        ops._apply = slowly
        text = [{"op": "set", "brand": "slow"}]
        print(ops.edit(project, int(args[1]), "agent", text)["rev"])
    elif mode == "storm":
        for i in range(int(args[1])):
            while True:
                try:
                    edits = [{"op": "add_brief", "text": f"{args[0]}{i}."}]
                    ops.edit(project, project.load().rev, "agent", edits)
                    break
                except Conflict:
                    continue


if __name__ == "__main__":
    main(*sys.argv[1:])
