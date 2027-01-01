"""The backend of the Studio as the screen uses it: over HTTP, with the real core underneath."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from test_noto import borrowed, comes, covering

from reelsmaker import brand
from reelsmaker.jobs import result_path
from reelsmaker.ops import EditRefused

pytest.importorskip("fastapi", reason="the backend of the panel needs FastAPI, Hermes brings it")
pytest.importorskip("httpx", reason="the test client of FastAPI needs httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Screen:
    def __init__(self, data: Path):
        self.backend = load("plugin_api_under_test", ROOT / "dashboard" / "plugin_api.py")
        engine = load("engine_under_test", ROOT / "studio" / "mock" / "engine.py")
        self.engine = engine.make(self.backend.view, tempo=0)
        self.events: list = []
        events = types.SimpleNamespace(emit=lambda name, facts: self.events.append((name, facts)))
        own = self.own = types.SimpleNamespace(data_dir=data, events=events)
        app = FastAPI()
        panel = self.backend.Panel(self.engine)
        load("hermes_of_the_page", ROOT / "studio" / "mock" / "hermes.py").mount(app, panel, own)
        self.client = TestClient(app)

    def get(self, path: str, **query):
        answer = self.client.get(path, params=query)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def post(self, path: str, body: dict | None = None):
        answer = self.client.post(path, json=body or {})
        assert answer.status_code == 200, answer.text
        return answer.json()


@pytest.fixture
def root(tmp_path):
    """The folder of projects of conftest, where the plugin keeps it."""
    return tmp_path / "Мои ролики" / "projects"


@pytest.fixture
def screen(tmp_path):
    return Screen(tmp_path / "Мои ролики")


@pytest.fixture
def cut(talk):
    """Words 6-9 of the talk are cut out: c1, then c3 behind the cut piece c2."""
    talk.edit({"op": "cut", "clip": "c1", "from": "w6", "to": "w9", "why": "retake"})
    return talk


def look(screen: Screen, bench) -> dict:
    return screen.get(f"/reel/{bench.project.id}")["reel"]


def by_hand(screen: Screen, bench, *edits: dict, rev: int | None = None) -> dict:
    body = {"base_rev": bench.reel.rev if rev is None else rev, "edits": list(edits)}
    return screen.post(f"/reel/{bench.project.id}/edit", body)


def video(bench, kind: str, rev: int, content: bytes = b"film") -> None:
    path = result_path(bench.project, kind, bench.project.revision(rev))
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(content)


# --- what the screen shows --------------------------------------------------------------------


def test_a_cut_place_is_offered_back_where_it_stood(screen, cut):
    reel = look(screen, cut)
    piece = reel["cuts"][0]
    assert piece["id"] == "c2"
    assert piece["text"] == "выборе велосипеда Первая ошибка"
    assert piece["at"] == reel["clips"][1]["at"] == reel["clips"][0]["n"]


def test_words_have_their_time_in_the_reel_not_in_the_source(screen, cut):
    after = look(screen, cut)["clips"][1]
    first = after["words"][0]
    assert first["text"] == "цена"
    assert first["start"] == after["at"], "the word right behind the cut starts with its clip"


def test_a_word_heard_too_early_is_shown_where_it_sounds_as_in_the_file(screen, empty):
    # The recogniser heard the second word at 0.4 s, the sound of it begins with frame 24.
    spoken = [("Раз", 0.0, 0.3, 0, 9), ("два", 0.4, 1.2, 24, 36)]
    source = {"op": "add_source", "file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video"}
    empty.edit({**source, "frames": 60, "transcript": empty.project.write_transcript(spoken)})
    empty.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w2", "after": "end"})
    reel = look(screen, empty)
    second = reel["clips"][0]["words"][1]
    assert second["start"] == 24
    assert reel["stage"]["captions"]["words"][1]["start"] == 24 / 30


def test_a_caption_fix_of_two_words_is_one_word_on_the_screen(screen, talk):
    talk.edit({"op": "caption", "clip": "c1", "words": ["w2", "w3"], "text": "Сегодня 3"})
    words = look(screen, talk)["clips"][0]["words"]
    assert [word["text"] for word in words[:3]] == ["Привет", "Сегодня 3", "ошибки"]
    assert (words[1]["id"], words[1]["to"]) == ("w2", "w3")


def test_doubtful_words_are_marked_until_the_person_has_fixed_them(screen, talk):
    folder = talk.project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    (folder / "s1.json").write_text(
        json.dumps({"sha256": "a" * 64, "unsure": [["w2", 0.3], ["w7", 0.5]]}), encoding="utf-8"
    )
    talk.edit({"op": "caption", "clip": "c1", "words": ["w2"], "text": "Сегодня"})
    words = look(screen, talk)["clips"][0]["words"]
    assert [word["id"] for word in words if word.get("doubt")] == ["w7"]


def test_states_of_a_reel_from_the_first_cut_to_the_final(screen, talk):
    phase = lambda: look(screen, talk)["phase"]  # noqa: E731
    assert phase() == "waiting", "clips are chosen, there is no video yet"
    video(talk, "base", talk.reel.rev)
    assert phase() == "draft"
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    assert phase() == "stale", "the edit is newer than the video"
    assert "font" not in look(screen, talk)["video"]
    talk.undo()
    assert phase() == "draft", "after an undo the old video shows the edit again"
    video(talk, "final", talk.project.entry(talk.reel.rev)["same_as"])
    assert phase() == "final"
    talk.edit({"op": "add_brief", "text": "Спасибо"})
    assert phase() == "final", "a new message does not make the video old"


def test_a_project_recovered_from_an_older_revision_opens(screen, talk):
    video(talk, "base", talk.reel.rev)
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    video(talk, "base", talk.reel.rev)
    screen.engine.write(talk.project, kind="draft", state="done", rev=talk.reel.rev)
    (talk.project.folder / "history" / f"{talk.reel.rev:06d}.json").write_bytes(b"{")
    (talk.project.folder / "reel.json").write_bytes(b"{")
    lost = json.loads((talk.project.folder / "jobs" / "state.json").read_text("utf-8"))["rev"]
    talk.project.recover()
    assert lost > talk.reel.rev
    # The last work and the last video are of a revision that is no more.
    assert look(screen, talk)["phase"] == "draft"


def test_the_numbers_of_versions_agree_after_an_undo(screen, talk):
    video(talk, "base", talk.reel.rev)
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    talk.undo()
    reel = look(screen, talk)
    assert reel["video"]["rev"] == reel["rev"]


@pytest.mark.parametrize(
    ("kind", "before", "phase"),
    [
        ("setup", True, "setup"),
        ("fetch", False, "fetch"),
        ("prepare", False, "transcribe"),
        ("draft", False, "work"),
        ("draft", True, "render"),
        ("final", True, "render"),
    ],
)
def test_work_in_progress_shows_its_own_state(screen, talk, kind, before, phase):
    if before:
        video(talk, "base", talk.reel.rev)
    state = {"kind": kind, "state": "run", "percent": 40, "step": "picture", "ready": ["c1"]}
    screen.engine.write(talk.project, **state)
    reel = look(screen, talk)
    assert reel["phase"] == phase
    assert (reel["work"]["percent"], reel["work"]["ready"]) == (40, ["c1"])


def test_the_first_draft_is_not_called_an_update_in_its_last_second(screen, talk):
    rev = talk.reel.rev
    screen.engine.write(talk.project, kind="draft", rev=rev, state="run", percent=97)
    video(talk, "base", rev)
    assert look(screen, talk)["phase"] == "work"
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    screen.engine.write(talk.project, kind="draft", rev=talk.reel.rev, state="run", percent=5)
    assert look(screen, talk)["phase"] == "render"


def test_a_work_that_was_cut_off_is_an_error_with_its_reason(screen, talk):
    state = {"kind": "final", "state": "failed", "error": "No room", "code": "error"}
    screen.engine.write(talk.project, **state)
    reel = look(screen, talk)
    assert (reel["phase"], reel["work"]["error"]) == ("error", "No room")


def test_a_setup_that_failed_before_the_first_file_is_not_called_an_empty_reel(screen, empty):
    failed = {"kind": "setup", "state": "failed", "error": "no network", "code": "error"}
    screen.engine.write(empty.project, **failed)
    assert look(screen, empty)["phase"] == "error"
    screen.engine.write(empty.project, kind="setup", state="stopped")
    assert look(screen, empty)["phase"] == "empty"


def test_a_link_that_gave_nothing_is_told_in_a_reel_without_files(screen, empty):
    """The job itself ends well: it has tried all the links it was given."""
    told = ["cake.mp4: This is a folder.", "tea.mp4: It is gone."]
    done = {"kind": "fetch", "state": "done", "refused": told, "taken": [], "code": "folder"}
    screen.engine.write(empty.project, **done)
    reel = look(screen, empty)
    assert reel["phase"] == "error"
    assert (reel["work"]["code"], reel["work"]["error"]) == ("folder", " ".join(told))
    screen.engine.write(empty.project, kind="fetch", state="failed", error="oh", code="error")
    assert look(screen, empty)["phase"] == "error"
    for calm in ({"state": "stopped"}, {"state": "done", "refused": [], "taken": []}):
        screen.engine.write(empty.project, kind="fetch", **calm)
        assert look(screen, empty)["phase"] == "empty"


def test_a_link_that_gave_nothing_does_not_stop_a_reel_that_has_files(screen, talk):
    done = {"kind": "fetch", "state": "done", "refused": ["tea.mp4: It is gone."], "taken": []}
    screen.engine.write(talk.project, **done)
    assert look(screen, talk)["phase"] == "waiting"


def test_files_that_did_not_come_by_their_links_are_named_until_the_person_closes_them(
    screen, talk
):
    """Three links, one file: the agent goes on with what has come, and the last work is not the
    download any more."""
    jobs = sys.modules[type(screen.engine).__mro__[1].__module__].jobs
    before = screen.get(f"/reel/{talk.project.id}")
    assert before["reel"]["lost"] == []
    jobs.lose(talk.project, "https://disk.example/1", "мельница.mov", "private")
    jobs.lose(
        talk.project, "https://disk.example/2?key=a", "https://disk.example/2?key=a", "folder"
    )
    screen.engine.write(talk.project, kind="prepare", state="done", rev=talk.reel.rev)
    news = screen.get(f"/reel/{talk.project.id}", have=before["stamp"])
    lost = news["reel"]["lost"]
    assert [(row["name"], row["code"]) for row in lost] == [
        ("мельница.mov", "private"),
        ("https://disk.example/2", "folder"),
    ]
    path = f"/reel/{talk.project.id}/lost"
    left = screen.post(f"{path}/{lost[0]['id']}/forget")["reel"]["lost"]
    assert left == lost[1:]
    assert screen.post(f"{path}/{lost[0]['id']}/forget")["reel"]["lost"] == left, "pressed twice"


def test_an_insert_tells_where_its_phrase_ends_also_when_its_film_is_shorter(screen, talk):
    at = {"clip": "c1", "from": "w1", "to": "w5"}
    source = next(each["id"] for each in talk.reel.data["sources"] if each["id"] != "s1")
    talk.edit({"op": "add_insert", "src": source, "in": 0, "out": 10, "at": at})
    row = look(screen, talk)["inserts"][-1]
    last = next(word for word in look(screen, talk)["clips"][0]["words"] if word["id"] == "w5")
    assert row["end"] - row["start"] == 10
    assert row["held"] == last["end"] > row["end"]


def test_before_and_after_point_at_the_first_frame_that_differs(screen, talk):
    talk.edit({"op": "cut", "clip": "c1", "from": "w6", "to": "w9"})
    last = look(screen, talk)["last"]
    assert last["changes"][0]["op"] == "cut"
    assert last["changes"][0]["said"] == "выборе велосипеда Первая ошибка"
    assert 57 <= last["frame"] <= 57 + 10, "word 6 starts at frame 60, the clip ends at 57"


def test_the_mark_on_the_spoken_word_goes_to_the_screen_and_is_named_when_it_changes(screen, talk):
    assert look(screen, talk)["stage"]["captions"]["highlight"]
    talk.edit({"op": "set", "highlight": False})
    reel = look(screen, talk)
    assert "highlight" not in reel["stage"]["captions"]
    assert reel["last"]["changes"] == [{"op": "set", "fields": {"highlight": False}}]
    assert reel["last"]["frame"] is not None, "before and after can be compared"


def test_accents_turned_off_are_named_and_shown_as_a_change(screen, talk):
    hook = {"op": "add_scene", "type": "hook", "at": "start"}
    talk.edit({**hook, "props": {"text": "Три ошибки", "accent": "ошибки"}})
    assert look(screen, talk)["stage"]["scenes"][0]["accent"] == 1
    talk.edit({"op": "set", "accent": False})
    reel = look(screen, talk)
    assert "accent" not in reel["stage"]["scenes"][0]
    assert reel["last"]["changes"] == [{"op": "set", "fields": {"accent": False}}]
    assert reel["last"]["frame"] is not None


def test_paperwork_of_the_agent_does_not_hide_the_last_edit(screen, talk):
    talk.edit({"op": "cut", "clip": "c1", "from": "w6", "to": "w9"})
    rev = talk.reel.rev
    talk.edit({"op": "add_brief", "text": "Ещё одно"})
    assert look(screen, talk)["last"]["rev"] == rev


def test_what_the_agent_missed_shows_only_when_it_has_made_its_list(screen, talk):
    talk.edit({"op": "add_brief", "text": "В начале фото. И как в прошлый раз."})
    assert look(screen, talk)["brief"]["gaps"] == []
    talk.edit({"op": "add_task", "quote": "В начале фото.", "check": "code"})
    assert look(screen, talk)["brief"]["gaps"] == ["И как в прошлый раз."]


def test_nothing_new_is_answered_shortly(screen, talk):
    first = screen.get(f"/reel/{talk.project.id}")
    path = f"/reel/{talk.project.id}"
    assert screen.get(path, have=first["stamp"]) == {"same": True}
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    assert screen.get(path, have=first["stamp"])["reel"]["rev"] == talk.reel.rev


def test_silence_and_speech_that_was_not_made_out_are_two_things(screen, stock):
    """s2 is a video without words. The person has to hear about it only in the second case."""
    file = stock.project.folder / "analysis" / "s2.json"
    file.parent.mkdir(exist_ok=True)

    def heard(note: dict | None):
        if note is not None:
            facts = {"sha256": "b" * 64, "words": 0, **note}
            file.write_text(json.dumps(facts), encoding="utf-8")
        return look(screen, stock)["sources"][1].get("heard")

    assert heard(None) is None, "nobody has listened yet"
    assert heard({"speech": []}) == "silence"
    assert heard({"speech": [[0.5, 2.0]], "unheard": [[0.5, 2.0]]}) == "unclear"
    assert heard({"speech": [], "sha256": "f" * 64}) is None, "a note about another film"


def test_doubts_that_come_after_the_words_reach_the_open_screen(screen, talk):
    path = f"/reel/{talk.project.id}"
    stamp = screen.get(path)["stamp"]
    folder = talk.project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    (folder / "s1.json").write_text(
        json.dumps({"sha256": "a" * 64, "unsure": [["w2", 0.3]]}), encoding="utf-8"
    )
    answer = screen.get(path, have=stamp)
    assert answer["reel"]["clips"][0]["words"][1]["doubt"] is True


def test_a_damaged_project_does_not_hide_the_others(screen, talk, root):
    broken = screen.post("/reels")["id"]
    (root / broken / "reel.json").write_bytes(b'{"schema": 1, "id"')
    rows = {row["id"]: row["phase"] for row in screen.get("/reels")["reels"]}
    assert rows == {broken: "broken", talk.project.id: "waiting"}
    assert screen.get(f"/reel/{broken}")["refused"]["code"] == "broken"
    fresh = talk.project.folder / "reel.json"
    data = {**json.loads(fresh.read_text(encoding="utf-8")), "smell": "roses"}
    fresh.write_text(json.dumps(data), encoding="utf-8")
    rows = {row["id"]: row["phase"] for row in screen.get("/reels")["reels"]}
    assert rows == {broken: "broken", talk.project.id: "newer"}
    assert screen.get(f"/reel/{talk.project.id}")["refused"]["code"] == "unknown_schema"


def test_the_list_does_not_read_the_reels_through(screen, talk, monkeypatch):
    """With thirty reels the Studio stood for seconds: each was prepared as if it were opened."""
    for name in ("doubts", "otherwise", "written", "stage"):
        monkeypatch.setattr(screen.engine, name, lambda *args: pytest.fail("this takes long"))
    video(talk, "base", talk.reel.rev)
    (row,) = screen.get("/reels")["reels"]
    assert (row["id"], row["phase"], row["rev"]) == (talk.project.id, "draft", talk.reel.rev)
    assert row["title"].startswith("Привет сегодня три ошибки")


def test_the_list_and_the_open_reel_say_the_same(screen, talk):
    def same() -> str:
        (row,) = screen.get("/reels")["reels"]
        reel = look(screen, talk)
        assert row == {"changed": row["changed"], **{k: reel[k] for k in row if k != "changed"}}
        return row["phase"]

    first = talk.reel.rev
    seen = [same()]
    screen.engine.write(talk.project, kind="draft", rev=first, state="run", percent=97)
    video(talk, "base", first)
    seen.append(same())
    screen.engine.write(talk.project, kind="draft", rev=first, state="done")
    seen.append(same())
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    seen.append(same())
    screen.engine.write(talk.project, kind="draft", rev=talk.reel.rev, state="run", percent=5)
    seen.append(same())
    screen.engine.write(talk.project, kind="draft", rev=talk.reel.rev, state="failed", error="oh")
    seen.append(same())
    talk.undo()
    screen.engine.write(talk.project, kind="final", rev=talk.reel.rev, state="done")
    video(talk, "final", first)
    seen.append(same())
    assert seen == ["waiting", "work", "draft", "stale", "render", "error", "final"]


def test_windows_that_ask_for_the_list_together_share_one_answer_and_no_old_one(screen, talk):
    real, begun, go_on, asked = screen.engine.videos, threading.Event(), threading.Event(), []

    def videos(project, kind):  # the edit has been read by now
        if kind == "base":
            asked.append(project.id)
        begun.set()
        assert go_on.wait(10)
        return real(project, kind)

    screen.engine.videos = videos
    rev = talk.reel.rev
    with ThreadPoolExecutor(5) as pool:
        first = pool.submit(screen.get, "/reels")
        assert begun.wait(10)
        rows = [pool.submit(screen.get, "/reels") for _ in range(4)]
        time.sleep(0.3)  # all of them are waiting
        talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
        go_on.set()
        assert first.result()["reels"][0]["rev"] == rev, "it was read before the edit"
        late = screen.get("/reels")["reels"][0]
        assert [row.result()["reels"][0]["rev"] for row in rows] == [rev + 1] * 4
    assert late["rev"] == rev + 1
    assert len(asked) <= 3, "each window has the list made anew"


# --- edits by hand ----------------------------------------------------------------------------


def test_every_edit_by_hand_is_signed_by_the_person_and_undone_by_one_button(screen, cut):
    cut.edit(
        {"op": "add_insert", "src": "s2", "in": 0, "out": 30, "at": {**W(1, 2)}},
        {"op": "add_scene", "type": "hook", "at": {**W(1, 2)}, "props": {"text": "Раз"}},
        {"op": "set", "music": {"file": "sources/m.mp3", "level": -22}},
    )
    hand = [
        {"op": "move", "clip": "c3", "after": "start"},
        {"op": "trim", "clip": "c1", "trim": [0, -5]},
        {"op": "cut", "clip": "c3"},
        {"op": "restore", "piece": "c2"},
        {"op": "change_scene", "scene": "g1", "at": W(3, 4)},
        {"op": "change_insert", "insert": "i1", "at": W(3, 4)},
        {"op": "set", "music": {"level": -30}},
    ]
    for each in hand:
        before = cut.content()
        answer = by_hand(screen, cut, each)
        assert "refused" not in answer, (each, answer)
        assert cut.content() != before, each
        assert cut.project.entry(cut.reel.rev)["by"] == "person"
        assert answer["reel"]["rev"] == cut.reel.rev
        by_hand(screen, cut, {"op": "undo"})
        assert cut.content() == before, each


def test_a_word_of_the_captions_is_written_anew_by_hand(screen, talk):
    shown = lambda: [word["text"] for word in look(screen, talk)["clips"][0]["words"]]  # noqa: E731
    before, change = shown(), {"op": "caption", "clip": "c1", "words": ["w2"]}
    assert "refused" not in by_hand(
        screen, talk, {**change, "text": "«Своё, 5\u00a0да!» 👨\u200d👩\u200d👧"}
    )
    assert shown() == [before[0], "«Своё, 5\u00a0да!» 👨\u200d👩\u200d👧", *before[2:]]
    assert talk.project.entry(talk.reel.rev)["by"] == "person"
    assert "refused" not in by_hand(screen, talk, {**change, "text": ""})
    assert shown() == [before[0], "", *before[2:]], "an empty text takes the word off the screen"
    by_hand(screen, talk, {"op": "undo"})
    by_hand(screen, talk, {"op": "undo"})
    assert shown() == before


@pytest.mark.parametrize("text", ["две\nстроки", "ы" * 121, "   ", "ноль\0"])
def test_what_is_no_word_of_a_caption_is_refused(screen, talk, text):
    rev = talk.reel.rev
    answer = by_hand(screen, talk, {"op": "caption", "clip": "c1", "words": ["w2"], "text": text})
    assert answer["refused"]["code"] == "refused"
    assert talk.reel.rev == rev


@pytest.fixture
def asked(talk):
    """A reel with a draft and two points of the instruction, one of them marked by the agent."""
    talk.edit({"op": "add_brief", "text": "Вывеска первой. Музыка потише"})
    talk.edit(
        {"op": "add_task", "quote": "Вывеска первой", "check": "look", "state": "done"},
        {"op": "add_task", "quote": "Музыка потише", "check": "look"},
    )
    video(talk, "base", talk.reel.rev)
    video(talk, "final", talk.reel.rev)
    return talk


def points(screen, bench) -> list:
    return [
        (task["state"], task.get("agreed", False)) for task in look(screen, bench)["brief"]["tasks"]
    ]


def test_the_person_closes_the_points_of_the_instruction_and_opens_them_again(screen, asked):
    assert points(screen, asked) == [("done", False), ("todo", False)]
    yes = {"op": "change_task", "task": "b1", "state": "done", "agreed": True}
    no = {"op": "change_task", "task": "b2", "state": "skipped"}
    answer = by_hand(screen, asked, yes)
    assert answer["reel"]["phase"] == "final", "a mark is no edit: nothing has to be made anew"
    by_hand(screen, asked, no)
    assert points(screen, asked) == [("done", True), ("skipped", False)]
    by_hand(screen, asked, {"op": "trim", "clip": "c1", "trim": [0, -5]})
    assert points(screen, asked) == [("done", True), ("skipped", False)]
    for task in ("b1", "b2"):
        by_hand(screen, asked, {"op": "change_task", "task": task, "state": "todo"})
    assert points(screen, asked) == [("todo", False), ("todo", False)]


@pytest.mark.parametrize(
    "wrong",
    [
        {"state": "failed"},  # what has not come out is told by the agent, with the reason
        {"state": "done"},  # a hand marks nothing for the agent
        {"state": "skipped", "agreed": True},
        {"state": "todo", "quote": "Вывеска"},
        {"state": "todo", "by": ["c1"]},
        {"agreed": True},
    ],
)
def test_a_hand_says_only_yes_no_and_not_yet_about_a_point(screen, asked, wrong):
    rev = asked.reel.rev
    answer = by_hand(screen, asked, {"op": "change_task", "task": "b1", **wrong})
    assert answer["refused"]["code"] == "refused"
    assert asked.reel.rev == rev


def test_the_words_of_the_person_go_to_the_chat_of_the_reel_that_is_there_now(screen, talk):
    path = f"/reel/{talk.project.id}/chat"
    assert screen.get(path) == {"chat": ""}
    (talk.project.folder / "chat").write_text("first", encoding="utf-8")
    assert screen.get(path) == {"chat": "first"}, "an older Hermes does not show its chats"
    chains = {"first": ("first", "second")}
    screen.own.sessions = types.SimpleNamespace(lineage=lambda chat: chains.get(chat, ()))
    assert screen.get(path) == {"chat": "second"}, "a long chat goes on under a new number"
    chains.clear()
    assert screen.get(path) == {"chat": ""}, "it was deleted"

    def broken(chat: str) -> tuple:
        raise RuntimeError("The session store could not be read.")

    screen.own.sessions.lineage = broken
    assert screen.get(path) == {"chat": "first"}


def W(first: int, last: int) -> dict:
    return {"clip": "c1", "from": f"w{first}", "to": f"w{last}"}


def test_an_edit_made_for_an_old_revision_changes_nothing(screen, talk):
    seen = talk.reel.rev
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    now = talk.content()
    refused = by_hand(screen, talk, {"op": "cut", "clip": "c1"}, rev=seen)["refused"]
    assert (refused["code"], refused["rev"]) == ("conflict", talk.reel.rev)
    assert talk.content() == now


def test_nothing_is_edited_while_work_is_going_on(screen, talk):
    screen.engine.write(talk.project, kind="draft", state="run", percent=10)
    before = talk.reel.rev
    refused = by_hand(screen, talk, {"op": "cut", "clip": "c1", "extra": 1})["refused"]
    assert refused["code"] == "refused"
    refused = by_hand(screen, talk, {"op": "cut", "clip": "c1"})["refused"]
    assert (refused["code"], talk.reel.rev) == ("working", before)


@pytest.mark.parametrize(
    "edit",
    [
        {"op": "add_source", "file": "sources/x.mp4", "sha256": "d" * 64, "kind": "photo"},
        {"op": "set", "music": {"file": "../../secret.mp3", "level": -20}},
        {"op": "set", "lang": "en"},
        {"op": "set", "music": {"level": 40}},
        {"op": "set", "music": {"level": False}},
        {"op": "set", "music": {"at": -5}},
        {"op": "set", "music": {"at": 5, "level": -20}},
        {"op": "set", "music": {"src": "s1"}},
        {"op": "set"},
        {"op": "change_scene", "scene": "g1", "props": {"text": "x"}},
        {"op": "undo", "to": 1},
        {"op": ["cut"]},
        {},
    ],
)
def test_the_studio_makes_only_the_edits_of_a_hand(screen, talk, edit):
    talk.edit({"op": "set", "music": {"file": "sources/m.mp3", "level": -22}})
    before = talk.reel.rev
    assert by_hand(screen, talk, edit)["refused"]["code"] == "refused"
    assert talk.reel.rev == before


def test_the_slider_of_the_music_reaches_as_far_as_the_agent(screen, talk):
    """Quieter music than the slider knew stood at its end, and one press of a key jumped away."""
    talk.edit({"op": "set", "music": {"file": "sources/m.mp3", "level": -22}})
    said = (ROOT / "studio" / "model.js").read_text("utf-8")
    low, high = json.loads(re.search(r"export const LOUD = (\[.+?\])", said)[1])
    for level in (low, high):
        assert "refused" not in by_hand(screen, talk, {"op": "set", "music": {"level": level}})
        assert talk.reel.data["music"]["level"] == level
    for level in (low - 1, high + 1):
        with pytest.raises(EditRefused, match="level"):
            talk.edit({"op": "set", "music": {"level": level}})


def test_a_photo_cannot_be_stretched_until_hermes_runs_out_of_memory(screen, stock):
    stock.edit({"op": "add_clip", "src": "s3", "out": 45, "after": "end"})
    edit = {"op": "trim", "clip": "c1", "trim": [0, 900_000_000]}
    assert by_hand(screen, stock, edit)["refused"]["code"] == "refused"
    assert by_hand(screen, stock, {**edit, "trim": [0, 900]})["reel"]["length"] == 945


def test_an_edit_and_a_render_do_not_begin_at_the_same_moment(screen, talk):
    """One window presses "Make the final" while the edit of another is on its way in."""
    status, slowed = screen.engine.status, threading.Event()

    def slow(project):
        now = status(project)
        if not slowed.is_set():
            slowed.set()
            time.sleep(0.4)  # the edit has seen that nothing is going on and is about to be made
        return now

    screen.engine.status = slow
    rev = talk.reel.rev
    with ThreadPoolExecutor(2) as windows:
        cut = {"op": "trim", "clip": "c1", "trim": [5, 0]}
        edited = windows.submit(by_hand, screen, talk, cut)
        slowed.wait(5)
        made = screen.post(f"/reel/{talk.project.id}/make", {"what": "final", "rev": rev})
        assert "refused" not in edited.result()
    assert made["refused"]["code"] == "conflict", "the final would show an edit nobody has seen"


def test_the_screen_knows_that_a_reel_has_no_captions(screen, talk):
    path = f"/reel/{talk.project.id}"
    assert screen.get(path)["reel"]["captions"] is True
    talk.edit({"op": "set", "style": "none"})
    assert screen.get(path)["reel"]["captions"] is False


def test_other_windows_hear_of_an_edit_without_its_text(screen, talk):
    by_hand(screen, talk, {"op": "cut", "clip": "c1", "why": "x"})
    assert screen.events == []
    by_hand(screen, talk, {"op": "trim", "clip": "c1", "trim": [5, 0]})
    facts = {"project": talk.project.id, "rev": talk.reel.rev}
    assert screen.events == [("changed", facts)]


def test_a_final_is_made_only_of_the_version_on_the_screen(screen, talk):
    seen = talk.reel.rev
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    path = f"/reel/{talk.project.id}/make"
    assert screen.post(path, {"what": "final", "rev": seen})["refused"]["code"] == "conflict"
    start, asked = screen.engine.start, []
    screen.engine.start = lambda *args: (asked.append(args[1:]), start(*args))
    answer = screen.post(path, {"what": "final", "rev": talk.reel.rev})
    assert answer["reel"]["phase"] == "render"
    assert asked == [("final", talk.reel.rev)], "the agent may edit before the renderer has begun"
    stopped = screen.post(f"/reel/{talk.project.id}/stop")
    assert stopped["reel"]["phase"] == "waiting"


# --- files ------------------------------------------------------------------------------------


@pytest.mark.parametrize("reel", ["..", "r-..%2f..", "r-0000", "%2e%2e%2fprojects", "r-7f3a%00"])
def test_a_reel_is_named_by_its_number_only(screen, talk, reel):
    answer = screen.client.get(f"/reel/{reel}")
    refused = answer.status_code == 404 or answer.json()["refused"]["code"] == "not_found"
    assert refused, answer.text


def test_a_video_comes_whole_in_pieces_and_only_by_its_number(screen, talk):
    content = bytes(range(256)) * 5000
    video(talk, "base", 3, content)
    path, got = f"/reel/{talk.project.id}/video/base/3", b""
    while piece := base64.b64decode(screen.get(path, at=len(got))["data"]):
        got += piece
    assert got == content
    assert screen.get(path.replace("/3", "/4"))["refused"]["code"] == "gone"
    assert screen.client.get(path.replace("base", "draft")).status_code == 422


def test_pictures_are_made_together_once_and_kept(screen, stock):
    asked = []

    def stills(project, wanted):
        asked.append([(path.name, frame) for path, frame, _ in wanted])
        for path, frame, out in wanted:
            out.write_bytes(f"{path.name} {frame}".encode())

    screen.engine.stills = stills
    path = f"/reel/{stock.project.id}/stills"
    first = screen.get(path, want="s1:30,s3:12,s1:9999")["pictures"]
    assert base64.b64decode(first["s1:30"]) == b"s1.mp4 30"
    assert base64.b64decode(first["s1:9999"]) == b"s1.mp4 299", "the last frame there is"
    assert base64.b64decode(first["s3:12"]) == b"s3.jpg 0", "a photo has one picture"
    assert screen.get(path, want="s1:30,s3:0")["pictures"].keys() == {"s1:30", "s3:0"}
    assert len(asked) == 1, "what was made once is not made again"
    for bad in ("s9:1", "s1", "s1:-1", "../s1:1", ""):
        assert screen.get(path, want=bad)["refused"]["code"] == "not_found"


def test_a_damaged_file_does_not_take_the_other_pictures_with_it(screen, stock):
    def stills(project, wanted):
        for path, frame, out in wanted:
            if path.name == "s3.jpg":
                raise screen.backend.ProjectError("The media process broke")
            out.write_bytes(str(frame).encode())

    screen.engine.stills = stills
    path, calls = f"/reel/{stock.project.id}/stills", []
    answer = screen.get(path, want="s1:1,s3:0,s2:2,s1:3")
    assert answer["pictures"].keys() == {"s1:1", "s2:2", "s1:3"}
    screen.engine.stills = lambda project, wanted: calls.append(wanted)
    assert screen.get(path, want="s3:0,s1:1")["pictures"].keys() == {"s1:1"}
    assert calls == [], "nobody waits for the damaged file again"


def test_pictures_that_are_ready_do_not_wait_for_those_that_are_not(screen, stock):
    path = f"/reel/{stock.project.id}/stills"
    screen.engine.stills = lambda project, wanted: [out.write_bytes(b"x") for *_, out in wanted]
    screen.get(path, want="s1:1")
    begun, over = threading.Event(), threading.Event()
    screen.engine.stills = lambda project, wanted: (begun.set(), over.wait(10))
    with ThreadPoolExecutor(1) as window:
        slow = window.submit(screen.get, path, want="s2:5")
        begun.wait(5)
        assert screen.get(path, want="s1:1")["pictures"].keys() == {"s1:1"}
        assert not slow.done()
        over.set()


def test_the_numbers_of_a_recovered_project_do_not_bring_the_old_edit_back(screen, talk):
    path = f"/reel/{talk.project.id}"
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    stamp, lost = screen.get(path)["stamp"], talk.reel.rev
    (talk.project.folder / "history" / f"{lost:06d}.json").write_bytes(b"{")
    (talk.project.folder / "reel.json").write_bytes(b"{")
    talk.project.recover()
    talk.edit({"op": "cut", "clip": "c1", "from": "w9", "to": "w20"})
    assert talk.reel.rev == lost
    words = screen.get(path, have=stamp)["reel"]["clips"][0]["words"]
    assert [word["text"] for word in words][:2] == ["Привет", "сегодня"]


def test_one_place_that_cannot_be_drawn_leaves_the_rest_of_the_film(screen, stock):
    calls = []

    def stills(project, wanted):
        calls.append(len(wanted))
        for _, frame, out in wanted:
            if frame != 299:  # the film is cut short near its end
                out.write_bytes(b"x")

    screen.engine.stills = stills
    path = f"/reel/{stock.project.id}/stills"
    for _ in range(2):
        assert screen.get(path, want="s1:1,s1:299,s1:5")["pictures"].keys() == {"s1:1", "s1:5"}
    assert calls == [3]


def mark_of(content: bytes) -> str:
    pieces = [content[at : at + (1 << 20)] for at in range(0, len(content), 1 << 20)]
    return hashlib.sha256(b"".join(hashlib.sha256(p).digest() for p in pieces)).hexdigest()


def send(screen, bench, content: bytes, name: str = "видео с моря.mp4", upto: int | None = None):
    """Do what the screen does with a file; `upto`: the page is closed after so many bytes."""
    mark = mark_of(content)
    path = f"/reel/{bench.project.id}/upload"
    begun = screen.post(path, {"name": name, "size": len(content), "mark": mark})
    if "refused" in begun:
        return begun
    have, started = begun["have"], begun["have"]
    while have < (len(content) if upto is None else upto):
        data = base64.b64encode(content[have : have + 100_000]).decode()
        have = screen.post(f"{path}/{begun['upload']}", {"at": have, "data": data})["have"]
    if upto is not None:
        return {"started": started}
    return {"started": started, **screen.post(f"{path}/{begun['upload']}/end")}


def test_an_upload_goes_on_after_the_page_was_closed(screen, stock):
    content = b"".join(i.to_bytes(4, "big") for i in range(90_000))
    send(screen, stock, content, upto=200_000)
    done = send(screen, stock, content)
    assert done["started"] == 200_000, "nothing is sent twice"
    source = stock.reel.sources[done["source"]]
    assert (stock.project.folder / source["file"]).read_bytes() == content
    left = [path.suffix for path in (stock.project.folder / "inbox").iterdir()]
    assert left == [".json"], "of the copy only a small record is left"


def test_a_piece_sent_twice_is_written_once(screen, stock):
    content = b"0123456789" * 1000
    mark = mark_of(content)
    path = f"/reel/{stock.project.id}/upload"
    body = {"name": "a.mp4", "size": len(content), "mark": mark}
    number = screen.post(path, body)["upload"]
    piece = {"at": 0, "data": base64.b64encode(content[:4000]).decode()}
    assert screen.post(f"{path}/{number}", piece)["have"] == 4000
    assert screen.post(f"{path}/{number}", piece)["have"] == 4000
    assert (stock.project.folder / "inbox" / number).read_bytes() == content[:4000]


def test_a_file_that_came_damaged_is_refused_and_can_be_sent_again(screen, stock):
    content = b"0123456789" * 30_000
    mark = mark_of(content)
    path = f"/reel/{stock.project.id}/upload"
    body = {"name": "a.mp4", "size": len(content), "mark": mark}
    number = screen.post(path, body)["upload"]
    spoiled = content[:150_000] + b"X" + content[150_001:]  # far from both ends
    screen.post(f"{path}/{number}", {"at": 0, "data": base64.b64encode(spoiled).decode()})
    before = len(stock.reel.data["sources"])
    assert screen.post(f"{path}/{number}/end")["refused"]["code"] == "damaged"
    assert len(stock.reel.data["sources"]) == before
    assert send(screen, stock, content)["started"] == 0


def test_a_file_that_does_not_open_is_not_called_a_file_of_the_wrong_kind(screen, stock):
    """An .mp4 with something else inside: "only videos, photos and music" would be a riddle."""

    def take(project, path):  # as the helper of the real engine passes on a refusal of media.take
        error = screen.backend.ProjectError(f"{path.name} cannot be read to its end.")
        error.code = "bad_file"
        raise error

    screen.engine.take = take
    content = b"no film at all" * 5000
    assert send(screen, stock, content)["refused"]["code"] == "not_opened"
    assert send(screen, stock, content, "notes.txt")["refused"]["code"] == "bad_file"
    assert send(screen, stock, content)["started"] == 0, "nothing of it is kept"


def test_a_finished_upload_whose_answer_was_lost_is_not_sent_again(screen, stock):
    content = b"0123456789" * 30_000
    first = send(screen, stock, content)
    again = send(screen, stock, content)
    assert (again["started"], again["source"]) == (len(content), first["source"])
    assert again["new"] is False
    assert len(stock.reel.data["sources"]) == 4


def test_a_file_from_the_studio_keeps_the_names_the_person_knows(screen, stock):
    """The agent is told “kitchen.mp4 first”; the same film may be dropped once more, renamed,
    before it has come whole and after."""
    from reelsmaker import jobs

    content = b"0123456789" * 30_000
    send(screen, stock, content, "kitchen.mp4", upto=100_000)
    done = send(screen, stock, content, "Кухня.mp4")
    source = stock.reel.sources[done["source"]]
    assert jobs.names(stock.project) == {source["sha256"]: ["kitchen.mp4", "Кухня.mp4"]}
    send(screen, stock, content, "третье имя.mp4")
    known = ["kitchen.mp4", "Кухня.mp4", "третье имя.mp4"]
    assert jobs.names(stock.project) == {source["sha256"]: known}


def test_the_screen_is_told_where_the_missing_words_stand(screen, talk):
    text = "📍 1. Оставь логотип\n2. логотип"
    point = {"op": "add_task", "quote": "Оставь логотип", "check": "look"}
    talk.edit({"op": "add_brief", "text": text}, point)
    brief = look(screen, talk)["brief"]
    assert brief["gaps"] == ["логотип"]
    assert brief["pieces"] == [["📍 1. Оставь логотип\n2. ", False], ["логотип", True], ["", False]]


def test_the_files_are_shown_under_the_names_the_person_knows(screen, stock):
    """The name comes a moment after the file itself, when the screen may have looked already."""
    from reelsmaker import jobs

    source = stock.reel.data["sources"][0]
    before = screen.get(f"/reel/{stock.project.id}")
    assert before["reel"]["sources"][0]["names"] == []
    shown = ["Кухня утром.mp4", "kitchen.mp4", "clip_202612311200.mp4"]
    told = {
        "Кухня утром.mp4": ["Кухня утром.mp4"],
        # as Hermes keeps what came into a chat
        "doc_0a1b2c3d4e5f_kitchen.mp4": ["kitchen.mp4"],
        "video_0a1b2c3d4e5f.mp4": [],
        "clip_202612311200.mp4": ["clip_202612311200.mp4"],  # the time of a phone
        # an address, and what is said of a file that came by a link without a name
        "https://for-an-hour.example/a1/film.mp4": [],
        "file.mp4": [],
    }
    for name in told:
        jobs.add_name(stock.project, source, name)
    # The screen asks for news only.
    reel = screen.get(f"/reel/{stock.project.id}", have=before["stamp"])["reel"]
    assert reel["sources"][0]["names"] == shown
    assert reel["sources"][1]["names"] == []


def test_two_windows_that_finish_one_file_take_it_once(screen, stock):
    content = b"0123456789" * 30_000
    take, calls = screen.engine.take, []

    def slow(project, path):
        calls.append(path)
        time.sleep(0.3)
        return take(project, path)

    screen.engine.take = slow
    send(screen, stock, content, upto=len(content))
    number = next((stock.project.folder / "inbox").glob("*.json")).stem
    path = f"/reel/{stock.project.id}/upload/{number}/end"
    with ThreadPoolExecutor(3) as windows:
        answers = list(windows.map(lambda _: screen.post(path), range(3)))
    assert {answer.get("source") for answer in answers} == {"s4"}, answers
    assert len(calls) == 1


def test_while_a_large_file_is_taken_in_others_hear_of_it_and_do_not_hang(screen, stock):
    """Hermes gives an answer 60 seconds; the copy of a large file may take longer."""
    screen.backend.PATIENCE = 0.2
    content = b"0123456789" * 30_000
    take, begun, over = screen.engine.take, threading.Event(), threading.Event()

    def slow(project, path):
        begun.set()
        over.wait(10)
        return take(project, path)

    screen.engine.take = slow
    send(screen, stock, content, upto=len(content))
    number = next((stock.project.folder / "inbox").glob("*.json")).stem
    path = f"/reel/{stock.project.id}/upload"
    with ThreadPoolExecutor(1) as window:
        first = window.submit(screen.post, f"{path}/{number}/end")
        begun.wait(5)
        body = {"name": "видео с моря.mp4", "size": len(content), "mark": mark_of(content)}
        assert screen.post(path, body)["refused"]["code"] == "taking"
        over.set()
        assert first.result()["source"] == "s4"
    assert screen.post(f"{path}/{number}/end")["source"] == "s4"


def test_a_file_that_came_whole_is_kept_while_the_project_is_busy(screen, stock):
    content, take = b"0123456789" * 30_000, screen.engine.take

    def busy(project, path):
        error = screen.backend.ProjectError("being changed by someone else")
        error.code = "busy"
        raise error

    screen.engine.take = busy
    assert send(screen, stock, content)["refused"]["code"] == "taking"
    screen.engine.lacks = "removed meanwhile"
    number = next((stock.project.folder / "inbox").glob("*.json")).stem
    path = f"/reel/{stock.project.id}/upload/{number}/end"
    assert screen.post(path)["refused"]["code"] == "no_libraries"
    screen.engine.take, screen.engine.lacks = take, ""
    assert screen.post(path)["new"] is True, "not a byte was sent again"


def test_only_videos_and_photos_are_taken(screen, stock):
    assert send(screen, stock, b"MZ", "setup.exe")["refused"]["code"] == "bad_file"
    inbox = stock.project.folder / "inbox"
    assert not inbox.exists() or not list(inbox.iterdir())


def test_a_file_is_not_sent_in_vain_while_the_media_libraries_are_not_there(screen, stock):
    screen.engine.lacks = "about 450 MB from pypi.org"
    refused = send(screen, stock, b"0123456789" * 1000)["refused"]
    assert refused["code"] == "no_libraries"
    assert not list((stock.project.folder / "inbox").glob("*"))
    path = f"/reel/{stock.project.id}/make"
    assert "refused" in screen.post(path, {"what": "draft", "rev": stock.reel.rev})
    begun = screen.post(path, {"what": "setup", "rev": stock.reel.rev})
    assert begun["reel"]["phase"] == "setup", "it is neither a render nor a transcription"
    screen.engine.lacks = ""
    assert send(screen, stock, b"0123456789" * 1000)["new"] is True


def test_the_panel_opens_in_hermes_which_gives_services_only_inside_a_request(screen, talk):
    data = talk.project.folder.parent.parent
    own = types.SimpleNamespace(data_dir=data, settings={}, events=None)
    app, panel = FastAPI(), screen.backend.Panel()  # with the engine of the plugin itself
    load("hermes_of_the_page", ROOT / "studio" / "mock" / "hermes.py").mount(app, panel, own)
    answer = TestClient(app).get(f"/reel/{talk.project.id}").json()
    assert answer["reel"]["phase"] == "waiting"
    assert answer["reel"]["stage"]["captions"]["words"][0]["text"] == "Привет"
    own.settings["python"] = "/opt/media/python"  # the settings are those of the plugin, too
    body = {"name": "a.mp4", "size": 10, "mark": "0" * 64}
    assert TestClient(app).post(f"/reel/{talk.project.id}/upload", json=body).json()["have"] == 0


def test_the_plugin_finds_the_python_with_the_libraries_as_the_tools_do(screen, tmp_path):
    services = types.SimpleNamespace(settings={"python": "/opt/media/python"}, data_dir=tmp_path)
    engine = screen.backend.view.Engine(services)
    assert engine.python() == "/opt/media/python"
    started = []
    real = sys.modules[type(engine).__module__]
    real.jobs.start = lambda *args, **more: started.append((args[1:], more)) or {}
    engine.start(None, "draft", 7)
    engine.start(None, "setup")
    home = str(tmp_path)
    assert started == [
        (("draft", "/opt/media/python"), {"wait": 0, "rev": 7}),
        (("setup", sys.executable), {"wait": 0, "home": home}),
    ]


def test_a_press_during_another_work_is_refused_and_not_lost(screen, tmp_path):
    """The agent has begun a draft a second ago, and the screen does not know of it yet."""
    services = types.SimpleNamespace(settings={"python": "python"}, data_dir=tmp_path)
    engine = screen.backend.view.Engine(services)
    real = sys.modules[type(engine).__module__]
    going = {"state": "run", "kind": "draft", "rev": 3, "already": True}
    real.jobs.start = lambda *args, **more: going
    engine.start(None, "draft", 3)  # the same work: what was asked for is being done
    for other in (("final", 3), ("draft", 4), ("setup", None)):
        with pytest.raises(real.jobs.Told) as refusal:
            engine.start(None, *other)
        assert refusal.value.code == "other_work"


# --- the look ---


@pytest.fixture
def song(talk):
    track = {"op": "add_source", "file": "sources/m.mp3", "sha256": "d" * 64, "kind": "music"}
    talk.edit({**track, "frames": 900}, {"op": "set", "music": {"src": "s4", "level": -20}})
    return talk


def test_the_music_is_moved_by_hand_undone_and_taken_out(screen, song):
    answer = by_hand(screen, song, {"op": "set", "music": {"at": 60}})
    assert answer["reel"]["music"] == {"level": -20, "at": 60, "number": 4}
    entry = song.project.entry(song.reel.rev)
    assert entry["by"] == "person", "the agent sees who did it"
    assert by_hand(screen, song, {"op": "undo"})["reel"]["music"]["at"] == 0
    assert by_hand(screen, song, {"op": "set", "music": None})["reel"]["music"] is None


def test_the_colour_is_set_by_hand_for_the_reel_and_for_one_clip(screen, talk):
    at = {"clip": "c1", "from": "w2", "to": "w4"}
    talk.edit({"op": "add_insert", "src": "s3", "in": 0, "out": 90, "at": at})
    reel = by_hand(screen, talk, {"op": "set", "color": {"warmth": 20}})["reel"]
    assert reel["color"] == {"warmth": 20} and reel["clips"][0]["color"] == {}
    assert reel["clips"][0]["shade"] == reel["inserts"][0]["shade"] == "20.0.0.0.0"
    assert reel["last"]["changes"][0]["fields"] == {"color": {"warmth": 20}}
    one = {"op": "look", "clip": "c1", "color": {"warmth": 0, "contrast": 10}}
    reel = by_hand(screen, talk, one)["reel"]
    assert reel["clips"][0]["shade"] == "0.0.0.0.10"
    assert reel["last"]["changes"][0]["color"] is True
    assert reel["last"]["before"]["pieces"][0]["shade"] == "20.0.0.0.0", "before and after"
    over = {"op": "change_insert", "insert": "i1", "color": {"saturation": -100}}
    assert by_hand(screen, talk, over)["reel"]["inserts"][0]["shade"] == "20.0.-100.0.0"
    reel = by_hand(screen, talk, {"op": "look", "clip": "c1", "color": None})["reel"]
    assert reel["clips"][0]["shade"] == "20.0.0.0.0"
    for wrong in (
        {"op": "set", "color": {"warmth": 500}},
        {"op": "set", "color": {"warmth": 5}, "music": None},
        {"op": "look", "clip": "c1", "camera": {"zoom": [1, 1.2]}},
        {"op": "look", "clip": "c1", "color": "warm"},
    ):
        assert by_hand(screen, talk, wrong)["refused"]["code"] == "refused"


def test_the_video_says_which_colours_it_was_made_with(screen, talk):
    """So that the screen knows on a pause whether to show it or a fresh still."""
    talk.edit({"op": "set", "color": {"warmth": 20}})
    video(talk, "base", talk.reel.rev, b"film")
    talk.edit({"op": "set", "color": {"warmth": -20}})
    reel = screen.get(f"/reel/{talk.project.id}")["reel"]
    assert reel["video"]["pieces"][0]["shade"] == "20.0.0.0.0"
    assert reel["clips"][0]["shade"] == "-20.0.0.0.0"


def test_a_picture_in_colour_is_another_picture(screen, stock):
    asked = []

    def stills(project, wanted):
        asked.extend(str(frame) for _, frame, _ in wanted)
        for _, frame, out in wanted:
            out.write_bytes(str(frame).encode())

    screen.engine.stills = stills
    path = f"/reel/{stock.project.id}/stills"
    want = "s1:30,s1:30:-20.0.0.10.0,s1:30:100.-100.0.0.0"
    pictures = screen.get(path, want=want)["pictures"]
    assert [base64.b64decode(pictures[name]).decode() for name in want.split(",")] == [
        "30",
        "30:-20.0.0.10.0",
        "30:100.-100.0.0.0",
    ]
    assert len(asked) == 3
    for bad in ("s1:30:", "s1:30:1.2.3", "s1:30:101.0.0.0.0", "s1:30:0.0.0.0.0;x", "s1::0.0.0.0.0"):
        assert screen.get(path, want=bad)["refused"]["code"] == "not_found"


def test_music_dropped_into_a_silent_reel_is_its_music(screen, talk):
    send(screen, talk, b"a song" * 100, "song.mp3")
    assert talk.reel.data["music"]["file"].endswith(".mp3")
    first = talk.reel.data["music"]
    send(screen, talk, b"another" * 100, "other.mp3")
    assert talk.reel.data["music"] == first, "the second one waits for a word of the person"


def test_music_that_the_agent_chose_at_that_moment_stays(screen, talk, monkeypatch):
    """The reel had no music when the upload looked, and has some when it writes."""
    song = {"op": "add_source", "file": "sources/m.mp3", "sha256": "d" * 64, "kind": "music"}
    talk.edit({**song, "frames": 900})
    real, tried = screen.backend.ops.edit, []

    def edit(project, rev, by, edits):
        if edits[0]["op"] == "set" and not tried:
            tried.append(talk.edit({"op": "set", "music": {"src": "s4", "level": -30}}))
        return real(project, rev, by, edits)

    monkeypatch.setattr(screen.backend.ops, "edit", edit)
    send(screen, talk, b"a song" * 100, "song.mp3")
    assert tried and talk.reel.data["music"] == {"file": "sources/m.mp3", "level": -30}


def test_music_is_set_when_the_end_is_said_again(screen, talk, monkeypatch):
    """The file was taken in, then the program was closed: the page says the end once more."""
    content = b"a song" * 100
    path = f"/reel/{talk.project.id}/upload"
    facts = {"name": "song.mp3", "size": len(content), "mark": mark_of(content)}
    number = screen.post(path, facts)["upload"]
    screen.post(f"{path}/{number}", {"at": 0, "data": base64.b64encode(content).decode()})
    with monkeypatch.context() as patch:
        closed = screen.backend.ProjectError("closed")
        patch.setattr(screen.backend.ops, "edit", lambda *args: (_ for _ in ()).throw(closed))
        patch.setattr(screen.engine, "take", taking(screen, talk))
        screen.post(f"{path}/{number}/end")
    assert "music" not in talk.reel.data
    screen.post(f"{path}/{number}/end")
    assert talk.reel.data["music"]["file"].endswith(".mp3")


def sent(screen, bench, content: bytes, name: str, choice: str) -> tuple[str, dict]:
    """A file chosen once: whatever is asked again within this choice is a repetition."""
    path = f"/reel/{bench.project.id}/upload"
    facts = {"name": name, "size": len(content), "mark": mark_of(content)}
    begun = screen.post(path, facts)
    if begun["have"] < len(content):
        data = base64.b64encode(content).decode()
        screen.post(f"{path}/{begun['upload']}", {"at": 0, "data": data})
    end = f"{path}/{begun['upload']}/end"
    return end, screen.post(end, {"choice": choice})


def test_music_taken_out_does_not_return_when_the_answer_was_lost(screen, talk):
    """The page has not heard that the song is there and asks again; the person has removed it."""
    song = b"a song" * 100
    end, _ = sent(screen, talk, song, "song.mp3", "first")
    talk.edit({"op": "set", "music": None}, by="person")
    screen.post(end, {"choice": "first"})
    assert "music" not in talk.reel.data
    sent(screen, talk, song, "song.mp3", "first")  # after a longer break from its beginning
    assert "music" not in talk.reel.data
    sent(screen, talk, song, "song.mp3", "second")
    assert "music" in talk.reel.data, "the person has dropped the same song once more"
    talk.edit({"op": "set", "music": None}, by="person")
    for choice in ("first", "second"):  # two windows, and neither has heard its answer
        screen.post(end, {"choice": choice})
        assert "music" not in talk.reel.data, choice


@pytest.mark.parametrize("record", ["", '{"size": 30'])
def test_an_upload_whose_record_is_damaged_goes_on(screen, stock, record):
    """The power went while it was being written. The file could not be sent ever after."""
    content = b"0123456789" * 30_000
    send(screen, stock, content, upto=200_000)
    (note,) = (stock.project.folder / "inbox").glob("u-*.json")
    note.write_text(record, encoding="utf-8")
    path = f"/reel/{stock.project.id}/upload/{note.stem}"
    assert screen.post(f"{path}/end")["refused"]["code"] == "gone"
    done = send(screen, stock, content)
    assert (done["started"], done["new"]) == (200_000, True), "what has come stays"


def test_a_file_is_not_sent_again_when_hermes_was_closed_while_taking_it_in(screen, stock):
    """Half a gigabyte had come, and its copy into the project was cut off."""
    content = b"0123456789" * 30_000
    send(screen, stock, content, upto=len(content))
    inbox = stock.project.folder / "inbox"
    (upload,) = (path for path in inbox.iterdir() if not path.suffix)
    upload.replace(upload.with_name(f"{upload.name}.mp4"))  # as it is called while it is taken in
    done = send(screen, stock, content)
    assert (done["started"], done["new"]) == (len(content), True), "not a byte is sent again"
    assert [path.suffix for path in inbox.iterdir()] == [".json"]


def test_a_stop_is_for_the_work_that_the_person_has_seen(screen, talk):
    going = {"kind": "draft", "state": "run", "rev": talk.reel.rev}
    screen.engine.write(talk.project, **going, launch="aa")
    seen = look(screen, talk)["work"]["launch"]
    screen.engine.write(talk.project, **{**going, "kind": "prepare"}, launch="bb")
    path = f"/reel/{talk.project.id}/stop"
    assert screen.post(path, {"launch": seen})["refused"]["code"] == "not_that"
    assert look(screen, talk)["work"]["state"] == "run"
    assert screen.post(path, {"launch": "bb"})["reel"]["work"]["state"] == "stopped"


def taking(screen, talk):
    """The engine takes a file in by itself, whatever has happened to the edits of the page."""
    from reelsmaker.ops import edit

    def take(project, path):
        song = {"op": "add_source", "file": "sources/m.mp3", "sha256": "d" * 64, "kind": "music"}
        edit(project, project.load().rev, "person", [{**song, "frames": 900}])
        return {**project.load().sources["s4"], "new": True}

    return take


def test_a_brand_that_changed_is_seen_without_an_edit(screen, talk):
    """The agent has changed a colour: the page would draw the old one over the new video."""
    from reelsmaker import brand

    home = talk.project.folder.parent.parent
    brand.save(home, "tea", {"name": "Tea", "colors": {"accent": "#111111"}})
    talk.edit({"op": "set", "brand": "tea"})
    path = f"/reel/{talk.project.id}"
    before = screen.get(path)
    assert screen.get(path, have=before["stamp"]) == {"same": True}
    time.sleep(0.02)
    brand.save(home, "tea", {"colors": {"accent": "#F4C95D"}, "forbidden_words": ["Чай"]})
    after = screen.get(path, have=before["stamp"])
    assert after["reel"]["stage"]["brand"]["accent"] == "#F4C95D"


def fetched(screen: Screen, bench, name: str) -> bytes:
    """A font as the Studio takes it: piece by piece."""
    path, out = f"/reel/{bench.project.id}/font/{name}", b""
    while len(out) < (answer := screen.get(path, at=len(out)))["size"]:
        out += base64.b64decode(answer["data"])
    return out


def test_the_screen_gets_the_fonts_of_the_reel_and_no_others(screen, talk):
    stage = screen.get(f"/reel/{talk.project.id}")["reel"]["stage"]
    assert stage["fonts"] == {"heading": "Inter", "body": "Inter"}
    assert fetched(screen, talk, "Inter") == brand.INTER.read_bytes()
    for other in ("body", "noto-sans-sc", "InterVariable.ttf"):
        answer = screen.get(f"/reel/{talk.project.id}/font/{other}")
        assert answer["refused"]["code"] == "gone"
    assert screen.client.get(f"/reel/{talk.project.id}/font/..%2F..").status_code in (404, 422)


def test_the_cover_and_the_findings_belong_to_the_edit_that_was_drawn(screen, talk):
    scene = {"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "Всего 90 бат"}}
    talk.edit(scene, {"op": "set", "cover": {"text": "Чай"}})
    path = f"/reel/{talk.project.id}"
    seen = screen.get(path)["reel"]
    assert ([each["code"] for each in seen["findings"]], seen["cover"]) == (["number"], None)
    assert screen.get(f"{path}/cover")["refused"]["code"] == "gone"
    out = result_path(talk.project, "cover", talk.reel)
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(b"jpeg")
    drawn = {"drawn": [{"code": "on_face", "text": "", "at": 3, "ids": [], "what": ""}]}
    note = result_path(talk.project, "base", talk.reel).with_suffix(".json")
    note.write_text(json.dumps(drawn), encoding="utf-8")
    seen = screen.get(path)["reel"]
    assert [each["code"] for each in seen["findings"]] == ["number", "on_face"]
    assert base64.b64decode(screen.get(f"{path}/cover")["data"]) == b"jpeg"
    talk.edit({"op": "remove_scene", "scene": "g1"})
    seen = screen.get(path)["reel"]
    assert (seen["findings"], seen["cover"]) == ([], None)


def test_a_new_camera_is_shown_as_the_place_that_changed(screen, cut):
    clip = cut.reel.data["clips"][1]["id"]
    cut.edit({"op": "look", "clip": clip, "camera": {"zoom": [1.1, 1.1]}})
    last = screen.get(f"/reel/{cut.project.id}")["reel"]["last"]
    assert last["frame"] >= cut.reel.starts[clip]


def test_a_name_from_the_lists_shows_what_was_heard_and_goes_back_by_hand(screen, empty):
    words = [("чат", 0, 0.3), ("джипити", 0.4, 0.7), ("молодец", 0.8, 1.2)]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 60}
    empty.edit(
        {"op": "add_source", **file, "transcript": empty.project.write_transcript(words)},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"},
    )
    folder = empty.project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    note = {"sha256": "a" * 64, "unsure": [["w2", 0.3]]}
    (folder / "s1.json").write_text(json.dumps(note), encoding="utf-8")
    row = look(screen, empty)["clips"][0]["words"][0]
    assert (row["text"], row["heard"], row["words"]) == ("ChatGPT", "чат джипити", ["w1", "w2"])
    assert row["doubt"], "it was hardly heard, however it is written"

    path = f"/reel/{empty.project.id}/edit"
    change = {"op": "caption", "clip": "c1", "words": ["w1", "w2"]}
    assert "refused" in screen.post(path, {"base_rev": empty.reel.rev, "edits": [change]})
    screen.post(path, {"base_rev": empty.reel.rev, "edits": [{**change, "text": None}]})
    row = look(screen, empty)["clips"][0]["words"][0]
    assert row["text"] == "чат джипити" and "heard" not in row
    assert row["words"] == ["w1", "w2"], "the next fix is of both words, or one of them comes back"


def test_a_word_that_may_be_a_name_is_marked_until_somebody_decides(screen, empty):
    said = "Мне нравится зум. Пишу в вацеп".split()
    words = [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(said)]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 90}
    empty.edit(
        {"op": "set", "lang": "ru"},
        {"op": "add_source", **file, "transcript": empty.project.write_transcript(words)},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w6", "after": "end"},
    )
    shown = lambda: look(screen, empty)["clips"][0]["words"]  # noqa: E731
    assert [word["text"] for word in shown() if word.get("doubt")] == ["зум."]
    assert shown()[-1]["text"] == "WhatsApp", "this one is no question"
    folder = empty.project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    note = {"sha256": "a" * 64, "unsure": [["w3", 0.3]], "other": [["w3", 1, "шум."]]}
    (folder / "s1.json").write_text(json.dumps(note), encoding="utf-8")
    word = shown()[2]
    assert word["doubt"] and word["other"]["other"] == "шум.", "both questions stay"
    empty.edit({"op": "caption", "clip": "c1", "words": ["w3"], "text": "Zoom."})
    assert not any(word.get("doubt") for word in shown())


def test_a_name_is_settled_in_the_studio_once_for_all_its_places(screen, empty):
    said = "Нужен зум. Снова зум. Скачай оттуда".split()
    words = [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(said)]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 90}
    empty.edit(
        {"op": "set", "lang": "ru"},
        {"op": "add_source", **file, "transcript": empty.project.write_transcript(words)},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w6", "after": "end"},
    )
    shown = look(screen, empty)["clips"][0]["words"]
    assert [word.get("maybe") for word in shown] == [None, "Zoom", None, "Zoom", None, None]
    for name in ({"YouTube": True}, {"Zoom": None}, {"Zoom": True, "YouTube": True}, {}, "Zoom"):
        answer = by_hand(screen, empty, {"op": "set", "meant": name})
        assert answer["refused"]["code"] == "refused", "only what is asked there"
    reel = by_hand(screen, empty, {"op": "set", "meant": {"Zoom": True}})["reel"]
    shown = reel["clips"][0]["words"]
    assert [word["text"] for word in shown if word["text"].startswith("Zoom")] == ["Zoom.", "Zoom."]
    assert not any(word.get("maybe") or word.get("doubt") for word in shown)
    assert reel["last"]["changes"] == [{"op": "set", "fields": {"meant": {"Zoom": True}}}]


def test_the_studio_asks_about_every_word_that_the_answer_will_change(screen, empty):
    """The word that told of a lens was cut out: the captions no longer know that it was one."""
    said = "Нужен зум. Это зум объектива".split()
    words = [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(said)]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 90}
    empty.edit(
        {"op": "set", "lang": "ru"},
        {"op": "add_source", **file, "transcript": empty.project.write_transcript(words)},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w5", "after": "end"},
    )

    def asked():
        shown = look(screen, empty)["clips"][0]["words"]
        return {word["id"] for word in shown if word.get("maybe")}

    assert asked() == {"w2"}, "a lens is no question"
    empty.edit({"op": "cut", "clip": "c1", "from": "w5", "to": "w5"})
    told = asked()
    empty.edit({"op": "set", "meant": {"Zoom": True}})
    fixes = empty.reel.data["captions"]["edits"]
    assert told == {word for fix in fixes for word in fix["words"]}


def test_the_words_of_a_second_model_are_shown_and_taken_by_hand(screen, talk):
    folder = talk.project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    note = {"sha256": "a" * 64, "unsure": [["w2", 0.3], ["w3", 0.3]], "other": [["w2", 2, "Две"]]}
    (folder / "s1.json").write_text(json.dumps(note), encoding="utf-8")
    words = look(screen, talk)["clips"][0]["words"]
    offered = words[1]["other"]
    assert (offered["words"], offered["other"]) == (["w2", "w3"], "Две")
    assert words[2]["other"] == offered and "other" not in words[0] | words[3]

    path = f"/reel/{talk.project.id}/edit"
    take = {"op": "caption", "clip": "c1", "words": offered["words"], "text": offered["other"]}
    answer = screen.post(path, {"base_rev": talk.reel.rev, "edits": [{**take, "clip": "c9"}]})
    assert "refused" in answer
    screen.post(path, {"base_rev": talk.reel.rev, "edits": [take]})
    row = look(screen, talk)["clips"][0]["words"][1]
    assert (row["text"], row["id"], row["to"]) == ("Две", "w2", "w3")
    assert "other" not in row and "doubt" not in row
    back = {"op": "caption", "clip": "c1", "words": ["w2", "w3"], "text": None}
    screen.post(path, {"base_rev": talk.reel.rev, "edits": [back]})
    assert look(screen, talk)["clips"][0]["words"][1]["other"] == offered


def test_a_clip_that_begins_inside_the_words_of_a_second_model_does_not_offer_them(screen, talk):
    folder = talk.project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    note = {"sha256": "a" * 64, "unsure": [["w2", 0.3]], "other": [["w2", 2, "Две"]]}
    (folder / "s1.json").write_text(json.dumps(note), encoding="utf-8")
    talk.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"})
    clips = look(screen, talk)["clips"]
    assert not any("other" in word for clip in clips for word in clip["words"])


def test_the_words_of_a_second_model_wait_for_the_transcript(screen, empty):
    """They are written a moment before it, and a work may be cut off between the two."""
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 60}
    empty.edit({"op": "add_source", **file})
    folder = empty.project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    note = {"sha256": "a" * 64, "words": 3, "unsure": [["w2", 0.3]], "other": [["w2", 1, "Две"]]}
    (folder / "s1.json").write_text(json.dumps(note), encoding="utf-8")
    assert look(screen, empty)["clips"] == []


def test_the_words_of_a_second_model_are_for_their_own_file_only(screen, talk):
    """Words are numbered from w1 in every file."""
    folder = talk.project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    note = {"sha256": "a" * 64, "unsure": [["w2", 0.3]], "other": [["w2", 1, "Две"]]}
    (folder / "s1.json").write_text(json.dumps(note), encoding="utf-8")
    words = [("Да", 0, 0.3), ("конечно", 0.4, 0.9), ("можно", 1, 1.4)]
    file = {"file": "sources/s2.mp4", "sha256": "b" * 64, "kind": "video", "frames": 60}
    second = {"op": "add_source", **file, "transcript": talk.project.write_transcript(words)}
    talk.edit(second)
    source = talk.reel.data["sources"][-1]["id"]
    talk.edit({"op": "add_clip", "src": source, "from": "w1", "to": "w3", "after": "end"})
    clip = talk.reel.data["clips"][-1]["id"]
    shown = {each["clip"]: each["words"] for each in look(screen, talk)["clips"]}
    assert shown["c1"][1]["other"]["other"] == "Две"
    assert not any("other" in word for word in shown[clip])


def test_the_screen_is_told_where_no_space_stands(screen, empty):
    said = [(text, i / 5, i / 5 + 0.2) for i, text in enumerate("三 个 常 见 错 误 iPhone".split())]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 60}
    empty.edit(
        {"op": "add_source", **file, "transcript": empty.project.write_transcript(said)},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w7", "after": "end"},
    )
    empty.edit({"op": "caption", "clip": "c1", "words": ["w3", "w4"], "text": "典型"})
    reel = look(screen, empty)
    words = reel["clips"][0]["words"]
    assert [(word["text"], word.get("glue", False)) for word in words] == [
        ("三", False), ("个", True), ("典型", True), ("错", True), ("误", True), ("iPhone", False),
    ]  # fmt: skip
    assert words[2]["heard"] == "常见"
    assert reel["title"] == "三个常见错误 iPhone"


def test_a_font_that_has_come_reaches_the_screen_without_an_edit(screen, talk, monkeypatch):
    """Larger than a piece. And the edit before, shown beside, still has it when the reel does not
    need it any more."""
    title = {"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "水壶"}}
    talk.edit(title)
    reel = look(screen, talk)
    assert "more" not in reel["stage"]["fonts"]
    assert "other_writing" in [each["code"] for each in reel["findings"]]
    content = borrowed({"水": "W", "壶": "W"}) + bytes(3 << 20)
    noto = sys.modules[screen.backend.view.Engine.__module__].noto
    comes(monkeypatch, brand.home_of(talk.project), "noto-sans-sc", content, noto)
    reel = look(screen, talk)
    (name,) = reel["stage"]["fonts"]["more"]
    assert "other_writing" not in [each["code"] for each in reel["findings"]]
    assert fetched(screen, talk, name) == content
    talk.edit({"op": "remove_scene", "scene": "g1"})
    reel = look(screen, talk)
    assert "more" not in reel["stage"]["fonts"]
    assert reel["last"]["before"]["stage"]["fonts"]["more"] == [name]
    assert fetched(screen, talk, name) == content
    for text in ("Ещё одно", "И ещё"):  # paperwork makes no new picture "before"
        talk.edit({"op": "add_brief", "text": text})
    assert look(screen, talk)["last"]["before"]["stage"]["fonts"]["more"] == [name]
    assert fetched(screen, talk, name) == content


def test_after_a_font_the_old_video_stays_and_an_update_is_offered(screen, talk, monkeypatch):
    """The person has said yes to the font and looks at the Studio: the video vanished, as if there
    had been no draft. It was drawn without the font, so it is not the finished one either."""
    talk.edit({"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "水壶"}})
    video(talk, "base", talk.reel.rev)
    note = result_path(talk.project, "base", talk.reel).with_suffix(".json")
    note.write_text(json.dumps({"drawn": [], "fonts": []}), encoding="utf-8")
    assert look(screen, talk)["phase"] == "draft"
    noto = sys.modules[screen.backend.view.Engine.__module__].noto
    comes(monkeypatch, brand.home_of(talk.project), "noto-sans-sc", covering("水壶"), noto)
    reel = look(screen, talk)
    assert reel["video"] and reel["phase"] == "stale"
    assert reel["video"]["font"], "nothing was edited: the screen must not speak of new edits"
    (name,) = reel["stage"]["fonts"]["more"]
    note.write_text(json.dumps({"drawn": [], "fonts": [name]}), encoding="utf-8")
    assert look(screen, talk)["phase"] == "draft"


def test_a_font_for_another_reel_leaves_a_finished_draft_as_it_is(screen, talk, monkeypatch):
    video(talk, "base", talk.reel.rev)
    note = result_path(talk.project, "base", talk.reel).with_suffix(".json")
    note.write_text(json.dumps({"drawn": [], "fonts": []}), encoding="utf-8")
    noto = sys.modules[screen.backend.view.Engine.__module__].noto
    comes(monkeypatch, brand.home_of(talk.project), "noto-sans-sc", covering("水壶"), noto)
    assert look(screen, talk)["phase"] == "draft"


# --- calm: long work, slow machines, things left behind ---------------------------------------


def test_the_progress_of_a_work_comes_without_the_reel(screen, talk):
    """While a render goes on, the picture on the screen is the same: a whole reel each second
    would make the player and every drawing begin anew."""
    video(talk, "base", talk.reel.rev)
    path = f"/reel/{talk.project.id}"
    going = {"kind": "final", "state": "run", "rev": talk.reel.rev, "step": "picture"}
    screen.engine.write(talk.project, **going, percent=10, ready=[])
    stamp = screen.get(path)["stamp"]
    screen.engine.write(talk.project, **going, percent=40, ready=["c1"])
    answer = screen.get(path, have=stamp)
    assert "reel" not in answer
    assert (answer["work"]["percent"], answer["work"]["ready"]) == (40, ["c1"])
    video(talk, "final", talk.reel.rev)
    screen.engine.write(talk.project, **{**going, "state": "done"}, percent=100)
    assert screen.get(path, have=stamp)["reel"]["phase"] == "final"


def test_what_the_render_has_found_reaches_the_open_screen(screen, talk):
    """The remarks come with the file, not with an edit."""
    path = f"/reel/{talk.project.id}"
    stamp = screen.get(path)["stamp"]
    base = result_path(talk.project, "base", talk.reel)
    base.parent.mkdir(exist_ok=True)
    drawn = [{"code": "on_face", "level": "warn", "text": "A text lies on a face.", "at": 3}]
    base.with_suffix(".json").write_text(json.dumps({"drawn": drawn}), encoding="utf-8")
    found = screen.get(path, have=stamp)["reel"]["findings"]
    assert "on_face" in [each["code"] for each in found]


def own_engine(screen: Screen, data: Path):
    """The engine of the plugin itself, with the Python of the tests as that of the media."""
    services = types.SimpleNamespace(settings={"python": sys.executable}, data_dir=data)
    return screen.backend.view.Engine(services)


def hurry(monkeypatch):
    """Processes run for real, and their time is up at once: a machine busy with a render."""
    run = subprocess.run

    def short(command, **more):
        return run(command, **{**more, "timeout": 0.05} if "timeout" in more else more)

    monkeypatch.setattr(subprocess, "run", short)


@pytest.mark.parametrize("trouble", ["too slow", "did not start"])
def test_pictures_that_did_not_come_in_time_come_later(
    screen, stock, tmp_path, monkeypatch, trouble
):
    """Nothing is wrong with the film: the machine was busy, or the Python was not there."""
    engine = own_engine(screen, tmp_path)
    path = f"/reel/{stock.project.id}/stills"
    with monkeypatch.context() as patch:
        if trouble == "too slow":
            hurry(patch)
        else:
            engine.services.settings["python"] = str(tmp_path / "no" / "python")
        screen.engine.stills = engine.stills
        first = screen.get(path, want="s1:1,s1:2")
    assert first["pictures"] == {}
    screen.engine.stills = lambda project, wanted: [out.write_bytes(b"x") for *_, out in wanted]
    answer = screen.get(path, want="s1:1,s1:2")
    assert answer["pictures"].keys() == {"s1:1", "s1:2"}
    assert first["late"] == ["s1:1", "s1:2"], "the screen knows that it is worth asking again"
    assert "late" not in answer


def test_many_slow_films_are_answered_before_the_screen_gives_up(screen, stock, monkeypatch):
    """Eight films, each with its own 25 seconds: the screen waits 150, and what it does not hear of
    in time stays empty."""
    clock = types.SimpleNamespace(now=time.time(), begun=time.time())
    monkeypatch.setattr(screen.backend, "time", types.SimpleNamespace(time=lambda: clock.now))
    films = [
        {"op": "add_source", "file": f"sources/x{i}.jpg", "sha256": f"{i}" * 64, "kind": "photo"}
        for i in range(5)
    ]
    stock.edit(*films)

    def stills(project, wanted):
        clock.now += 25
        error = screen.backend.ProjectError("It took more than 25 s and was given up.")
        error.code = "slow"
        raise error

    screen.engine.stills = stills
    want = ",".join(f"s{i}:0" for i in range(1, 9))
    answer = screen.get(f"/reel/{stock.project.id}/stills", want=want)
    assert clock.now - clock.begun <= 30, "the busy machine is not asked film by film as well"
    assert len(answer["late"]) == 8


def test_a_film_that_broke_the_decoder_once_is_tried_again_after_a_while(
    screen, stock, monkeypatch
):
    """The process may have been killed for want of memory; the film is not damaged for ever."""
    broke = screen.backend.ProjectError("The media process broke")
    path, calls = f"/reel/{stock.project.id}/stills", []

    def stills(project, wanted):
        calls.append(len(wanted))
        if len(calls) == 1:
            raise broke
        for *_, out in wanted:
            out.write_bytes(b"x")

    screen.engine.stills = stills
    now = time.time()
    for minutes in (0, 1, 9):
        later = types.SimpleNamespace(time=lambda at=now + minutes * 60: at)
        monkeypatch.setattr(screen.backend, "time", later)
        assert screen.get(path, want="s1:1") == {"pictures": {}}
    assert len(calls) == 1, "nobody waits for it meanwhile"
    monkeypatch.setattr(screen.backend, "time", types.SimpleNamespace(time=lambda: now + 11 * 60))
    assert screen.get(path, want="s1:1")["pictures"].keys() == {"s1:1"}


def test_a_reel_begun_in_the_studio_has_the_brand_of_new_reels(screen, root):
    from reelsmaker.project import Project

    home = root.parent
    assert "brand" not in Project.open(root, screen.post("/reels")["id"]).load().data
    brand.save(home, "tea", {"name": "Tea", "colors": {"accent": "#111111"}})
    (home / "brands" / "default").write_text("tea", encoding="utf-8")
    assert Project.open(root, screen.post("/reels")["id"]).load().data["brand"] == "tea"


@pytest.mark.parametrize("half", ["analysis/s1.json", "jobs/state.json"])
def test_a_reel_with_a_half_written_note_does_not_hide_the_others(
    screen, talk, root, half, tmp_path
):
    good = screen.post("/reels")["id"]
    file = talk.project.folder / half
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(b'{"sha256": "aaa')  # the machine was switched off in the middle of it
    screen.engine.status = own_engine(screen, tmp_path).status  # it reads as in Hermes
    rows = {row["id"]: row["phase"] for row in screen.get("/reels")["reels"]}
    assert rows == {good: "empty", talk.project.id: "waiting"}, "and it is not shut itself"


def test_a_reel_that_lost_a_version_is_not_called_deleted(screen, talk):
    (talk.project.folder / "history" / f"{talk.reel.rev:06d}.json").unlink()
    refused = screen.get(f"/reel/{talk.project.id}")["refused"]
    assert refused["code"] == "broken"


def test_a_reel_with_a_half_written_note_is_opened_all_the_same(screen, talk, tmp_path):
    """Its versions are whole. Called damaged, it sent the person to the agent, and the agent
    could not open it either."""
    screen.engine.status = own_engine(screen, tmp_path).status
    file = talk.project.folder / "jobs" / "state.json"
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(b'{"kind": "dra')
    assert look(screen, talk)["rev"] == talk.reel.rev


def test_a_reel_removed_while_the_list_is_made_does_not_hide_the_others(screen, talk, monkeypatch):
    gone = screen.post("/reels")["id"]
    real = screen.engine.status

    def status(project):
        if project.folder.name == gone:
            shutil.rmtree(project.folder)
        return real(project)

    monkeypatch.setattr(screen.engine, "status", status)
    rows = [row["id"] for row in screen.get("/reels")["reels"]]
    assert rows == [talk.project.id]


def test_the_change_of_the_music_is_what_has_changed(screen, song):
    """The agent sends the whole track again to make it quieter: no music was added."""
    song.edit({"op": "set", "music": {"src": "s4", "level": -30}})
    reel = look(screen, song)
    assert reel["last"]["changes"] == [{"op": "set", "fields": {"music": {"level": -30}}}]
    assert reel["history"][0]["changes"] == reel["last"]["changes"]
    added = reel["history"][1]["changes"][0]["fields"]["music"]
    assert added == {"src": "s4", "level": -20}, "here it was added"


# --- uploads ---


def aged(place: Path, days: float) -> None:
    then = time.time() - days * 24 * 3600
    for path in place.iterdir():
        os.utime(path, (then, then))


def test_uploads_nobody_came_back_to_are_taken_away(screen, stock):
    """Also those of other reels: nobody opens an abandoned one to send a file there."""
    content = b"0123456789" * 30_000
    send(screen, stock, content, upto=200_000)
    left = stock.project.folder / "inbox"
    # The last one is called as an upload is, and has no record of one.
    names = ("море.mp4", "u-0123456789abcdef.копия.mp4", "u-0123456789abcdef.mp4")
    by_hand = {left / name for name in names}
    for path in by_hand:
        path.write_bytes(b"film")
    aged(left, 8)
    other = screen.post("/reels")["id"]
    body = {"name": "a.mp4", "size": 10, "mark": "0" * 64}
    assert screen.post(f"/reel/{other}/upload", body)["have"] == 0
    assert set(left.iterdir()) == by_hand
    assert send(screen, stock, content)["started"] == 0, "it can be sent from its beginning"


def test_what_was_sent_to_the_alpha_is_still_known(screen, stock):
    """Its records have no sum of the file."""
    content = b"0123456789" * 30_000
    done = send(screen, stock, content)
    (record,) = (stock.project.folder / "inbox").glob("u-*.json")
    facts = json.loads(record.read_text(encoding="utf-8"))
    del facts["sha256"]
    record.write_text(json.dumps(facts), encoding="utf-8")
    again = send(screen, stock, content)
    assert (again["started"], again["source"]) == (len(content), done["source"])


def test_a_file_that_stands_under_an_old_number_is_not_taken_for_the_one_sent(screen, stock):
    """After a recovery the number of a source that was lost goes to the next file."""
    content = b"0123456789" * 30_000
    source = send(screen, stock, content)["source"]
    path = stock.project.folder / "reel.json"
    reel = json.loads(path.read_text(encoding="utf-8"))
    next(each for each in reel["sources"] if each["id"] == source)["sha256"] = "f" * 64
    path.write_text(json.dumps(reel), encoding="utf-8")
    assert send(screen, stock, content)["started"] == 0, "the bytes are sent, and not only promised"


def test_the_copy_of_a_process_that_was_stopped_is_taken_away(screen, stock):
    """Its time was up in the middle of ten gigabytes, and it could not clean up after itself."""
    sources = stock.project.folder / "sources"
    sources.mkdir(exist_ok=True)
    dead, going, film = sources / ".411.part", sources / ".412.part", sources / "abc.mp4"
    for path in (dead, going, film):
        path.write_bytes(b"film")
    then = time.time() - 2 * 3600
    for path in (dead, film):
        os.utime(path, (then, then))
    screen.post(f"/reel/{screen.post('/reels')['id']}/upload", BODY)
    assert set(sources.iterdir()) == {going, film}


def test_uploads_that_go_on_or_are_done_stay(screen, stock):
    content, other = b"0123456789" * 30_000, b"9876543210" * 30_000
    done = send(screen, stock, content)
    inbox = stock.project.folder / "inbox"
    aged(inbox, 30)
    record = set(inbox.iterdir())
    send(screen, stock, other, upto=200_000)
    fresh = set(inbox.iterdir()) - record
    screen.post(f"/reel/{screen.post('/reels')['id']}/upload", BODY)
    assert set(inbox.iterdir()) == record | fresh
    assert send(screen, stock, other)["started"] == 200_000
    again = send(screen, stock, content)
    assert (again["started"], again["source"]) == (len(content), done["source"])


BODY = {"name": "a.mp4", "size": 10, "mark": "0" * 64}


def test_an_old_upload_goes_on_when_its_file_is_offered_again(screen, stock):
    content = b"0123456789" * 30_000
    send(screen, stock, content, upto=200_000)
    aged(stock.project.folder / "inbox", 8)
    assert send(screen, stock, content)["started"] == 200_000


def test_an_old_upload_being_taken_in_right_now_is_not_taken_away(screen, stock):
    """All of it lay there for a week waiting for the libraries, and now they have come."""
    content = b"0123456789" * 30_000
    send(screen, stock, content, upto=len(content))
    inbox = stock.project.folder / "inbox"
    aged(inbox, 8)
    number, take = next(inbox.glob("*.json")).stem, screen.engine.take
    other = screen.post("/reels")["id"]

    def slow(project, path):
        screen.post(f"/reel/{other}/upload", BODY)
        return take(project, path)

    screen.engine.take = slow
    assert screen.post(f"/reel/{stock.project.id}/upload/{number}/end")["new"] is True


def test_a_large_file_that_takes_long_is_not_thrown_away(screen, stock, tmp_path, monkeypatch):
    """The copy of ten gigabytes on a slow disk: the person has been sending it for hours."""
    content = b"0123456789" * 30_000
    take, engine = screen.engine.take, own_engine(screen, tmp_path)
    screen.engine.take = engine.take
    with monkeypatch.context() as patch:
        hurry(patch)
        refused = send(screen, stock, content)["refused"]["code"]
    screen.engine.take = take
    again = send(screen, stock, content)
    assert (again["started"], again["new"]) == (len(content), True), "not a byte is sent again"
    assert refused == "slow"
