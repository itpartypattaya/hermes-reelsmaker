"""What a review found in the way from a file to a video. Each of these went wrong before."""

import os

import pytest

from reelsmaker import cutting, jobs
from reelsmaker.repeats import compare


def source(name: str, frames: int = 300) -> dict:
    file = {"file": f"sources/{name}.mp4", "sha256": name * 64, "kind": "video"}
    return {"op": "add_source", **file, "frames": frames}


def back_to(project, rev: int) -> None:
    """The last revisions are damaged, and the project is recovered from an earlier one."""
    for number in range(rev + 1, project.load().rev + 1):
        (project.folder / "history" / f"{number:06d}.json").write_text("{", encoding="utf-8")
    (project.folder / "reel.json").write_text("{", encoding="utf-8")
    assert project.recover().rev == rev


def finished(project, kind="draft") -> dict:
    """The state of a work that has made this file."""
    file = jobs.result_path(project, kind, project.load())
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(b"video")
    return {"kind": kind, "rev": project.load().rev, "state": "done", "file": str(file)}


def test_an_old_video_is_not_current_after_a_recovery(empty):
    empty.edit(source("a"))
    empty.edit({"op": "add_clip", "src": "s1", "in": 0, "out": 60, "after": "end"})
    state = finished(empty.project)
    assert jobs.is_current(empty.project, state)
    back_to(empty.project, 2)
    empty.edit({"op": "add_clip", "src": "s1", "in": 90, "out": 150, "after": "end"})
    assert empty.reel.rev == state["rev"]
    assert not jobs.is_current(empty.project, state)


def test_a_missing_file_is_not_a_result(empty):
    empty.edit(source("a"))
    state = finished(empty.project)
    os.unlink(state["file"])
    assert not jobs.is_current(empty.project, state)


def test_the_same_edit_of_another_film_is_another_result(empty):
    clip = {"op": "add_clip", "src": "s1", "in": 0, "out": 100, "after": "end"}
    empty.edit(source("a"))
    empty.edit(clip)
    first = jobs.result_path(empty.project, "draft", empty.reel)
    back_to(empty.project, 1)
    empty.edit(source("b"))
    empty.edit(clip)
    assert jobs.result_path(empty.project, "draft", empty.reel) != first


def test_another_film_under_the_same_name_is_listened_to(empty):
    empty.edit(source("a"))
    note = {"sha256": "a" * 64, "words": 0, "speech": [], "unheard": [], "unsure": []}
    jobs._write(jobs._analysis_path(empty.project, "s1"), note)
    assert jobs.unheard(empty.project) == []
    back_to(empty.project, 1)
    empty.edit(source("b"))
    assert [each["id"] for each in jobs.unheard(empty.project)] == ["s1"]


def test_a_cut_off_work_goes_on_with_the_edit_it_was_asked_for(empty, monkeypatch):
    empty.edit(source("a"))
    asked = empty.reel.rev
    state = {"kind": "final", "rev": asked, "options": {}, "state": "run", "percent": 40, "at": 0}
    (empty.project.folder / "jobs").mkdir()
    jobs._write(empty.project.folder / "jobs" / "state.json", state)
    empty.edit({"op": "set", "max_frames": 900})
    monkeypatch.setattr(jobs, "_spawn", lambda *arguments: None)
    monkeypatch.setattr(jobs, "SLOW_START", 60)
    assert jobs.status(empty.project)["state"] == "cut_off"
    assert jobs.go_on(empty.project)["rev"] == asked


def test_a_worker_that_comes_too_late_leaves_the_newer_work_alone(empty, monkeypatch):
    launches = []
    monkeypatch.setattr(jobs, "_spawn", lambda project, python, state: launches.append(state))
    monkeypatch.setattr(jobs, "SLOW_START", 0)
    monkeypatch.setattr(jobs, "_prepare", lambda *arguments: {"made_by": "somebody"})
    jobs.start(empty.project, "prepare", wait=0)
    jobs.start(empty.project, "prepare", wait=0)  # the first one has not shown up
    jobs.work(empty.project.folder, launches[0]["launch"])
    assert "made_by" not in jobs._read(empty.project.folder / "jobs" / "state.json")
    jobs.work(empty.project.folder, launches[1]["launch"])
    assert jobs.status(empty.project)["made_by"] == "somebody"


def test_the_base_seen_last_is_kept_even_when_it_was_made_long_ago(empty, monkeypatch):
    empty.edit(source("a"))
    empty.edit({"op": "add_clip", "src": "s1", "in": 0, "out": 60, "after": "end"})
    finished(empty.project)
    base = jobs.result_path(empty.project, "base", empty.reel)
    base.write_bytes(b"base")
    base.with_suffix(".json").write_text('{"drawn": []}')  # it has been checked: nothing to do
    os.utime(base, (1, 1))
    jobs.start(empty.project, "draft", wait=0)
    assert base.stat().st_mtime > 1000


def test_our_package_and_not_one_from_the_folder_hermes_was_started_in(tmp_path, monkeypatch):
    (tmp_path / "reelsmaker.py").write_text("raise SystemExit('a stranger')", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "projects").mkdir()
    with pytest.raises(jobs.ProjectError, match="is not a project id"):
        jobs.helper(jobs.sys.executable, "take", tmp_path / "projects", "x")


# --- edits ------------------------------------------------------------------------------------


def speech(bench, *words, frames=300):
    transcript = bench.project.write_transcript(words)
    bench.edit({**source("a", frames), "transcript": transcript})
    last = f"w{len(words)}"
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": last, "after": "end"})


def test_a_shift_that_hides_a_word_heard_too_early_is_told(empty):
    speech(empty, ("Я", 0.5, 0.75, 29, 40), ("открыл", 1.4, 1.9, 40, 60))
    answer = empty.edit({"op": "trim", "clip": "c1", "trim": [11, 0]})
    assert "“Я”" in answer["notes"][0]["text"]


def test_restoring_a_word_does_not_undo_a_later_shift_by_hand(empty):
    speech(empty, ("раз", 0, 1), ("два", 1, 2), ("три", 2, 3))
    piece = empty.edit({"op": "cut", "clip": "c1", "from": "w2", "to": "w2"})["changes"][0]
    empty.edit({"op": "trim", "clip": "c1", "trim": [0, -10]})
    empty.edit({"op": "restore", "piece": piece["piece"]})
    shown = [empty.reel.span(clip) for clip in empty.reel.data["clips"]]
    assert shown[0] == (0, 20)
    assert shown[-1][1] == 90


def test_an_offer_does_not_touch_a_pause_given_back_in_the_same_file(empty):
    speech(empty, ("раз", 0, 1), ("два", 3, 4))
    offer = cutting.offer("s1", empty.project.transcript("t1"), "ru")
    empty.edit(*offer["edits"])
    # c1 is the speech with its pause, the offer has added two clips without it.
    assert [clip.split(":")[1] for clip in empty.clips()] == ["w1-w2", "w1-w1", "w2-w2"]


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Delivery is free.", "Delivery is free on Mondays."),
        ("Save 10.", "Save 10%."),
        ("Doors open at 9.", "Doors open at 9 PM."),
    ],
)
def test_a_finished_statement_that_gets_a_condition_is_asked_about(a, b):
    assert compare(a, b, "en")[0] == "ask"


def test_a_phrase_broken_off_and_said_whole_is_still_a_repeat():
    assert compare("Курс стоит", "Курс стоит 1500 рублей.", "ru")[0] == "repeat"
    assert compare("Курс стоит...", "Курс стоит 1500 рублей.", "ru")[0] == "repeat"


def test_the_batch_name_of_a_clip_covers_all_its_pieces(empty):
    speech(empty, ("раз", 0, 1), ("два", 1, 2), ("три", 4, 5))
    empty.edit(
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"},
        {"op": "cut", "clip": "new", "from": "w1", "to": "w1"},
        {"op": "tighten", "clip": "new"},
    )
    assert [clip.split(":")[1] for clip in empty.clips()] == ["w1-w3", "w2-w2", "w3-w3"]
