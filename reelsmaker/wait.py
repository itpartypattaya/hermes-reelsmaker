"""python wait.py <project folder>: ends when the work of the project ends.

The chat keeps this one in a terminal, and its last line is the notice that wakes the chat. The
work itself does not depend on it. Runs as a plain file, so it finds the package by itself.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelsmaker.jobs import BUSY, hold, status
from reelsmaker.project import Project

LIMIT = 3 * 3600


def main(folder: Path) -> str:
    project = Project.open(folder.parent, folder.name)
    call = f"call reelsmaker_open with project={project.id}"
    with hold(folder / "jobs" / "watch.lock") as mine:
        if not mine:  # one notice is enough
            return ""
        end = time.monotonic() + LIMIT
        while time.monotonic() < end:
            state = status(project)
            if state is None or state["state"] not in BUSY:
                break
            time.sleep(1)
    ends = {"done": "is ready", "cut_off": "was cut off and can go on"}
    how = ends.get(state["state"] if state else "", "has ended")
    return f"Reel {project.id}: {state['kind'] if state else 'the work'} {how}: {call}"


if __name__ == "__main__":
    print(main(Path(sys.argv[1]).resolve()))
