"""A made-up reel to edit: one talking video, one silent video and one photo.

The words of the talking video stand on a regular grid, so expected frames can be worked out by
hand: word n takes frames [12 * (n - 1), 12 * (n - 1) + 9), then three frames of silence.
"""

from __future__ import annotations

import pytest

from reelsmaker.ops import edit
from reelsmaker.project import Project

SPEECH = (
    "Привет сегодня три ошибки при выборе велосипеда Первая ошибка цена "
    "Вторая ошибка размер рамы Третья ошибка тормоза Приходи в прокат"
).split()


def word_frames(number: int) -> tuple[int, int]:
    return 12 * (number - 1), 12 * (number - 1) + 9


def words(clip: str, first: int, last: int) -> dict:
    return {"clip": clip, "from": f"w{first}", "to": f"w{last}"}


class Bench:
    """A project together with the revision the test has last seen."""

    def __init__(self, project: Project):
        self.project = project

    @property
    def reel(self):
        return self.project.load()

    def edit(self, *edits: dict, by: str = "agent") -> dict:
        return edit(self.project, self.reel.rev, by, list(edits))

    def undo(self, **args) -> dict:
        return self.edit({"op": "undo", **args}, by="person")

    def clips(self) -> list[str]:
        """What plays, in order: "c1:w1-w5" for speech, "c2:0-90" for the rest."""
        shown = []
        for clip in self.reel.data["clips"]:
            if "from" in clip:
                shown.append(f"{clip['id']}:{clip['from']}-{clip['to']}")
            else:
                first, last = self.reel.span(clip)
                shown.append(f"{clip['id']}:{first}-{last}")
        return shown

    def frames(self, element_id: str) -> tuple[int, int] | None:
        """Where a scene or an insert plays; None when it is not in the reel."""
        layout = self.reel.layout()
        for item in layout["scenes"] + layout["inserts"]:
            if item["id"] == element_id:
                return item["start"], item["end"]
        assert element_id in layout["off"], f"{element_id} is neither in the reel nor off it"
        return None

    def content(self) -> dict:
        """All that the project says, without its two counters: of revisions and of given ids."""
        return {name: value for name, value in self.reel.data.items() if name not in ("rev", "ids")}


@pytest.fixture
def root(tmp_path):
    # Real folders of the people this is for: Cyrillic and spaces.
    return tmp_path / "Мои ролики"


@pytest.fixture
def empty(root) -> Bench:
    return Bench(Project.create(root, by="agent", lang="ru"))


@pytest.fixture
def stock(empty) -> Bench:
    """Sources only: s1 speech of 20 words, s2 silent video of 150 frames, s3 photo."""
    spoken = [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(SPEECH)]
    transcript = empty.project.write_transcript(spoken)
    empty.edit(
        {
            "op": "add_source",
            "file": "sources/s1.mp4",
            "sha256": "a" * 64,
            "kind": "video",
            "frames": 300,
            "transcript": transcript,
        },
        {
            "op": "add_source",
            "file": "sources/бассейн.mp4",
            "sha256": "b" * 64,
            "kind": "video",
            "frames": 150,
        },
        {"op": "add_source", "file": "sources/s3.jpg", "sha256": "c" * 64, "kind": "photo"},
    )
    return empty


@pytest.fixture
def talk(stock) -> Bench:
    """The whole speech as one clip c1: frames of the reel equal frames of the source."""
    stock.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w20", "after": "end"})
    return stock


@pytest.fixture
def twice(talk) -> Bench:
    """The phrase w8-w10 opens the reel as c2 and is said again in its own place in c1."""
    talk.edit({"op": "add_clip", "src": "s1", "from": "w8", "to": "w10", "after": "start"})
    return talk
