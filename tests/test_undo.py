"""Undo takes back the last change of the edit itself.

Files, the instruction and the marks on its tasks are not the edit: they stay as they are.
"""

from __future__ import annotations

import pytest
from conftest import words

from reelsmaker.ops import EditRefused, edit
from reelsmaker.project import BrokenProject

CUT = {"op": "cut", "clip": "c1", "from": "w8", "to": "w10"}
PHOTO = {"op": "add_source", "file": "sources/s4.jpg", "sha256": "d" * 64, "kind": "photo"}


def scene(text: str) -> dict:
    return {"op": "add_scene", "type": "hook", "at": words("c1", 1, 3), "props": {"text": text}}


def task(quote: str, **more) -> dict:
    return {"op": "add_task", "quote": quote, "check": "look", **more}


def tasks(bench) -> dict[str, tuple[str, list[str]]]:
    return {item["id"]: (item["state"], item["by"]) for item in bench.reel.data["brief"]["tasks"]}


@pytest.fixture
def told(talk):
    talk.edit(
        {"op": "add_brief", "text": "Убери цену. Вывеска в кадре. Адрес в конце"},
        task("Убери цену", by=["c1"]),
        task("Вывеска в кадре"),
    )
    return talk


@pytest.mark.parametrize(
    "paperwork",
    [
        {"op": "change_task", "task": "b1", "state": "done"},
        {"op": "remove_task", "task": "b2"},
        task("Адрес в конце"),
        {"op": "add_brief", "text": "И потише музыку"},
        PHOTO,
        {"op": "set_transcript", "src": "s2", "transcript": "t2"},
    ],
    ids=lambda op: op["op"],
)
def test_undo_reaches_past_paperwork_to_the_last_cut(told, paperwork):
    told.project.write_transcript([("Плеск", 0.0, 1.0)])
    told.edit(CUT)
    told.edit(paperwork)
    sources, text = told.reel.data["sources"], told.reel.data["brief"]["text"]
    kept = set(tasks(told))
    told.undo()
    assert told.clips() == ["c1:w1-w20"]
    assert told.reel.data["sources"] == sources
    assert told.reel.data["brief"]["text"] == text
    assert set(tasks(told)) == kept


def test_file_stays_when_the_clip_made_of_it_in_the_same_batch_is_undone(talk):
    talk.edit(PHOTO, {"op": "add_clip", "src": "s4", "out": 60, "after": "start"})
    answer = talk.undo()
    assert talk.clips() == ["c1:w1-w20"]
    assert [source["id"] for source in talk.reel.data["sources"]] == ["s1", "s2", "s3", "s4"]
    # The person is told about the clip that left, not about the file that did not.
    assert "Added clip c2" in answer["changes"][0]["text"]
    assert "photo" not in answer["changes"][0]["text"]


def test_tasks_touched_by_an_undo_are_checked_again_and_the_others_are_not(talk):
    talk.edit(
        {"op": "add_clip", "src": "s3", "out": 60, "after": "start"},
        {"op": "add_clip", "src": "s2", "in": 0, "out": 90, "after": "c2"},
        {"op": "add_brief", "text": "Фото первым. Убери цену"},
        task("Фото первым", by=["c2"], state="done"),
        task("Убери цену", by=["c1"]),
    )
    talk.edit(CUT, {"op": "change_task", "task": "b2", "state": "done"})
    answer = talk.undo()
    assert tasks(talk) == {"b1": ("done", ["c2"]), "b2": ("recheck", ["c1"])}
    assert answer["recheck"] == ["b2"]


def test_task_may_point_at_what_an_undo_takes_away(told):
    told.edit(scene("Список"))
    told.edit({"op": "change_task", "task": "b1", "state": "done", "by": ["g1", "c1"]})
    told.edit({"op": "change_task", "task": "b2", "state": "done", "by": ["g1"]})
    answer = told.undo()
    assert told.reel.data["scenes"] == []
    assert tasks(told) == {"b1": ("recheck", ["c1"]), "b2": ("recheck", [])}
    assert answer["recheck"] == ["b1", "b2"]


def test_undo_in_a_row_walks_back_through_the_changes_of_the_edit_only(told):
    told.edit(CUT)
    told.edit({"op": "change_task", "task": "b1", "state": "done"})
    told.edit({"op": "move", "clip": "c3", "after": "start"})
    told.edit(PHOTO)
    text = told.reel.data["brief"]["text"]
    told.undo()
    assert told.clips() == ["c1:w1-w7", "c3:w11-w20"]
    # Paperwork between two undos does not send the second one forth again.
    told.edit({"op": "change_task", "task": "b1", "state": "done"})
    told.undo()
    assert told.clips() == ["c1:w1-w20"]
    told.undo()
    assert told.clips() == []
    with pytest.raises(EditRefused, match="nothing left to undo"):
        told.undo()
    assert len(told.reel.data["sources"]) == 4
    assert told.reel.data["brief"]["text"] == text


def test_nothing_to_undo_when_only_files_and_the_instruction_came_in(stock):
    stock.edit({"op": "add_brief", "text": "Весело"}, task("Весело"))
    before = stock.reel.data
    with pytest.raises(EditRefused, match="nothing left to undo"):
        stock.undo()
    assert stock.reel.data == before


def test_going_back_to_a_revision_returns_its_edit_and_keeps_the_rest(told):
    whole = told.reel.rev
    told.edit(CUT)
    cut = told.reel.rev
    told.edit(PHOTO, {"op": "add_brief", "text": "Ещё"})
    told.edit(scene("Список"))
    sources, text = told.reel.data["sources"], told.reel.data["brief"]["text"]
    for rev, clips in [(whole, ["c1:w1-w20"]), (cut, ["c1:w1-w7", "c3:w11-w20"])]:
        told.undo(to=rev)
        assert told.clips() == clips
        assert told.reel.data["scenes"] == []
        assert told.reel.data["sources"] == sources
        assert told.reel.data["brief"]["text"] == text
    # From here a plain undo goes to what stood before that cut.
    told.undo()
    assert told.clips() == ["c1:w1-w20"]


def test_answer_names_the_change_that_was_undone(told):
    told.edit(CUT, {"op": "change_task", "task": "b1", "state": "done"})
    rev = told.reel.rev
    told.edit({"op": "add_brief", "text": "Ещё"}, by="person")
    text = told.undo()["changes"][0]["text"]
    assert text == f"Undid revision {rev}, made by agent: Cut “Первая ошибка цена”"


def test_undo_whose_answer_was_lost_is_not_done_twice(told):
    told.edit(CUT)
    told.edit({"op": "move", "clip": "c3", "after": "start"})
    rev = told.reel.rev
    for repeated in (False, True):
        answer = edit(told.project, rev, "person", [{"op": "undo"}])
        assert answer["repeated"] is repeated
        assert told.clips() == ["c1:w1-w7", "c3:w11-w20"]


# --- a number names one thing for the whole life of the project ---


def test_number_of_a_removed_scene_is_not_given_away(talk):
    talk.edit(scene("Первая"))
    talk.edit({"op": "remove_scene", "scene": "g1"})
    assert talk.edit(scene("Вторая"))["changes"][0]["scene"] == "g2"


def test_number_of_an_undone_scene_is_not_given_away(talk):
    talk.edit(scene("Первая"))
    talk.undo()
    assert talk.edit(scene("Вторая"))["changes"][0]["scene"] == "g2"


def test_number_of_a_removed_task_is_not_given_away(told):
    told.edit({"op": "remove_task", "task": "b2"})
    assert told.edit(task("Адрес в конце"))["changes"][0]["task"] == "b3"


def test_numbers_of_clips_joined_back_are_not_given_away(talk):
    talk.edit(CUT)
    assert talk.clips() == ["c1:w1-w7", "c3:w11-w20"]
    talk.edit({"op": "restore", "piece": "c2"})
    assert talk.clips() == ["c1:w1-w20"]
    clip = {"op": "add_clip", "src": "s3", "out": 60, "after": "end"}
    assert talk.edit(clip)["changes"][0]["clip"] == "c4"


def test_file_that_could_give_a_number_twice_is_not_accepted(talk):
    path = talk.project.folder / "reel.json"
    content = path.read_text(encoding="utf-8")
    path.write_text(content.replace('"c1"', '"c9"'), encoding="utf-8")
    with pytest.raises(BrokenProject, match="c9"):
        talk.project.load()
