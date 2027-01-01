"""Long work in its own process: it survives a kill, a second call and a chat that went away."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from reelsmaker import fetch, jobs
from reelsmaker.project import ProjectError

psutil = pytest.importorskip("psutil", reason="the tests kill processes through psutil")

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def slow(empty, monkeypatch):
    """A worker that counts to 100 instead of making a video, through the real process and files."""
    script = empty.project.folder / "worker.py"
    script.write_text(
        "import sys, time, pathlib\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from reelsmaker import jobs\n"
        "def count(project, state, say):\n"
        "    ready = project.folder / 'count'\n"
        "    done = int(ready.read_text()) if ready.exists() else 0\n"
        "    for i in range(done, state['options'].get('steps', 100)):\n"
        "        say(percent=i, step='counting')\n"
        "        part = ready.with_suffix('.part')\n"
        "        part.write_text(str(i + 1))\n"
        "        jobs._patiently(lambda: part.replace(ready))\n"  # a kill may come at any moment
        "        time.sleep(0.05)\n"
        "    if state['options'].get('fail'): raise RuntimeError('the disk is full')\n"
        "    return {'started_at': done}\n"
        "jobs._prepare = count\n"
        "jobs.work(pathlib.Path(sys.argv[1]), sys.argv[2])\n",
        encoding="utf-8",
    )
    started = []

    def spawn(project, python, state):
        command = [sys.executable, str(script), str(project.folder), state["launch"]]
        quiet = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
        started.append(subprocess.Popen(command, **quiet))

    monkeypatch.setattr(jobs, "_spawn", spawn)
    empty.started = started
    yield empty
    jobs.stop(empty.project)
    for process in started:
        process.wait(10)


def until(project, *states, limit=15):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        state = jobs.status(project)
        if state and state["state"] in states:
            return state
        time.sleep(0.05)
    raise AssertionError(f"still {jobs.status(project)}")


def test_a_short_work_is_done_before_the_call_returns(slow):
    state = jobs.start(slow.project, "prepare", steps=3)
    assert (state["state"], state["percent"]) == ("done", 100)


def test_a_long_work_goes_on_after_the_call(slow):
    assert jobs.start(slow.project, "prepare", wait=1)["state"] in jobs.BUSY
    assert until(slow.project, "done")["percent"] == 100


def test_a_second_call_does_not_start_a_second_worker(slow):
    jobs.start(slow.project, "prepare", wait=1)
    again = jobs.start(slow.project, "prepare", wait=0)
    assert again["already"]
    assert len(slow.started) == 1


def test_two_calls_at_the_same_moment_start_one_worker(slow):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(4) as pool:
        calls = [pool.submit(jobs.start, slow.project, "prepare", wait=0) for _ in range(4)]
        for call in calls:
            call.result()
    assert len(slow.started) == 1


def test_the_same_number_after_a_recovery_is_not_the_same_video(empty):
    def drawn(style):
        empty.edit({"op": "set", "style": style})
        return jobs.result_path(empty.project, "draft", empty.reel)

    first = drawn("none")
    (empty.project.folder / "reel.json").write_text("{", encoding="utf-8")
    (empty.project.folder / "history" / "000002.json").write_text("{", encoding="utf-8")
    empty.project.recover()
    assert empty.reel.rev == 1
    assert drawn("plate") != first


def test_a_killed_work_is_seen_as_cut_off_and_goes_on_from_where_it_was(slow):
    jobs.start(slow.project, "prepare", wait=2)
    pid = until(slow.project, "run")["pid"]
    psutil.Process(pid).kill()
    assert until(slow.project, "cut_off")["kind"] == "prepare"
    jobs.go_on(slow.project)
    assert until(slow.project, "done")["started_at"] > 0


def test_a_work_that_keeps_dying_is_not_started_for_ever(slow):
    """Too little memory: the system kills it each time, and each notice would start it again."""
    jobs.start(slow.project, "prepare", wait=0, steps=5000)
    for _ in range(jobs.TRIES):
        psutil.Process(until(slow.project, "run")["pid"]).kill()
        until(slow.project, "cut_off")
        answer = jobs.go_on(slow.project)
    assert answer["state"] == "failed"
    assert "memory" in answer["error"]
    assert len(slow.started) == jobs.TRIES


def test_a_work_that_said_something_before_it_died_is_quoted_first(slow):
    """Its words may be the reason, or a warning of a library: then the memory is still a hint."""
    folder = slow.project.folder / "jobs"
    folder.mkdir(exist_ok=True)
    (folder / "worker.log").write_text("OSError: No space left on device\n", encoding="utf-8")
    state = {"kind": "prepare", "state": "run", "rev": 1, "options": {}, "launch": "x"}
    long_ago = time.time() - 600
    jobs._write(folder / "state.json", {**state, "tries": jobs.TRIES, "at": long_ago})
    answer = jobs.go_on(slow.project)
    assert answer["state"] == "failed"
    assert 0 < answer["error"].index("No space left") < answer["error"].index("memory")


def test_stop_stops_and_says_so(slow):
    jobs.start(slow.project, "prepare", wait=0)
    end = time.monotonic() + 15  # a loaded machine needs more than a second for a new process
    while not (slow.project.folder / "count").exists() and time.monotonic() < end:
        time.sleep(0.05)
    assert jobs.stop(slow.project)["state"] == "stopped"
    counted = (slow.project.folder / "count").read_text()
    time.sleep(0.3)
    assert (slow.project.folder / "count").read_text() == counted
    # And a new start is not stopped by the old request.
    assert jobs.start(slow.project, "prepare", steps=int(counted) + 2)["state"] == "done"


def test_a_stop_of_a_work_that_has_just_ended_does_not_stop_the_next_one(slow):
    """Between the look at the screen and the press the draft was ready, and the agent has begun to
    listen to a new file."""
    first = jobs.start(slow.project, "prepare", wait=15, steps=2)
    assert first["state"] == "done"
    jobs.start(slow.project, "prepare", wait=0, steps=3000)
    jobs.ask_later(slow.project, {"what": "final"})
    with pytest.raises(jobs.Told) as refused:
        jobs.stop(slow.project, launch=first["launch"])
    assert refused.value.code == "not_that"
    assert jobs.asked(slow.project) == [{"what": "final"}]
    going = until(slow.project, "run")
    assert jobs.stop(slow.project, launch=going["launch"])["state"] == "stopped"


def test_a_late_stop_leaves_what_was_asked_for_after_another_work(slow):
    """The press was long on its way: the next work has begun meanwhile, a final was asked for
    during it, and it has ended too."""
    first = jobs.start(slow.project, "prepare", wait=15, steps=2)
    assert jobs.start(slow.project, "prepare", wait=15, steps=3)["state"] == "done"
    jobs.ask_later(slow.project, {"what": "final"})
    with pytest.raises(jobs.Told) as refused:
        jobs.stop(slow.project, launch=first["launch"])
    assert refused.value.code == "not_that"
    assert jobs.asked(slow.project) == [{"what": "final"}]


def test_a_state_that_is_being_replaced_is_not_a_missing_one(empty):
    """Now and then Windows takes the old file away some 20 to 40 ms before it puts the new one in
    its place. A stop then said nothing, and a second start could write over the work going on."""
    folder = empty.project.folder / "jobs"
    folder.mkdir()
    file, draft = folder / "state.json", folder / "state.json.4242.tmp"
    assert jobs.status(empty.project) is None  # nobody has asked for anything yet
    draft.write_text(json.dumps({"kind": "prepare", "state": "done"}), encoding="utf-8")
    putting = threading.Timer(0.1, draft.replace, [file])
    putting.start()
    assert jobs.status(empty.project) == {"kind": "prepare", "state": "done"}
    putting.join()


def test_a_draft_left_by_a_crash_is_no_state(empty):
    folder = empty.project.folder / "jobs"
    folder.mkdir()
    (folder / "state.json.4242.tmp").write_text("{", encoding="utf-8")
    began = time.monotonic()
    assert jobs.status(empty.project) is None
    assert time.monotonic() - began < 5


def test_a_failure_is_told_in_words(slow):
    state = jobs.start(slow.project, "prepare", steps=2, fail=True)
    assert (state["state"], state["error"]) == ("failed", "the disk is full")


def test_what_a_download_has_refused_is_told_after_a_break_too(empty, monkeypatch):
    """The first link has failed, and the computer goes to sleep during the second one."""
    names = ("a.mov", "b.mov")
    links = [{"link": f"https://x.example/{n}", "name": n, "size": 9, "at": 0} for n in names]
    state = {"options": {"links": links}, "kind": "fetch", "state": "run"}
    (empty.project.folder / "jobs").mkdir()
    say = jobs._Reporter(empty.project, state)
    say(step="downloading")

    def download(found, folder, tick):
        if found["name"] == "a.mov":
            raise fetch.BadLink("There is no room for a.mov.", "no_space")
        say.written = 0  # it has gone on for more than a second: the state is written
        tick(1)
        raise KeyboardInterrupt if asleep else ProjectError("b.mov is damaged.")

    monkeypatch.setattr(fetch, "kept", lambda found, folder: 0)
    monkeypatch.setattr(fetch, "download", download)
    asleep = True
    with pytest.raises(KeyboardInterrupt):
        jobs._fetch(empty.project, state, say)
    asleep = False
    written = jobs._read(empty.project.folder / "jobs" / "state.json")
    done = jobs._fetch(empty.project, written, lambda **news: None)
    assert done["refused"] == ["There is no room for a.mov.", "b.mov is damaged."]
    assert done["code"] == "no_space", "the screen tells the first reason in its own words"


def test_two_reels_are_made_in_turn(slow, root):
    from reelsmaker.project import Project

    other = Project.create(root, by="agent")
    jobs.start(slow.project, "prepare", wait=1)
    until(slow.project, "run")
    jobs.start(other, "prepare", wait=0, steps=2)
    assert until(other, "wait")["state"] == "wait"
    jobs.stop(slow.project)
    assert until(other, "done")["percent"] == 100


def test_the_watcher_ends_with_the_work_and_says_what_to_call(slow):
    jobs.start(slow.project, "prepare", wait=1, steps=60)
    waiter = [sys.executable, str(ROOT / "reelsmaker" / "wait.py"), str(slow.project.folder)]
    began = time.monotonic()
    said = subprocess.run(waiter, capture_output=True, text=True, timeout=30, check=True).stdout
    assert jobs.status(slow.project)["state"] == "done"
    assert f"reelsmaker_open with project={slow.project.id}" in said
    assert time.monotonic() - began < 15


def test_the_state_file_is_never_read_half_written(slow):
    jobs.start(slow.project, "prepare", wait=0)
    file = slow.project.folder / "jobs" / "state.json"
    end = time.monotonic() + 2
    while time.monotonic() < end:
        assert json.loads(jobs._patiently(file.read_bytes))["kind"] == "prepare"


def test_links_of_a_download_that_was_cut_off_wait_when_other_work_begins(slow):
    """The machine went down during the download, and the next message of the person came first."""
    folder = slow.project.folder / "jobs"
    folder.mkdir(exist_ok=True)
    links = [{"link": f"https://disk.example/{name}", "size": 5} for name in "ab"]
    state = {"kind": "fetch", "state": "run", "rev": 1, "options": {"links": links}, "launch": "x"}
    jobs._write(folder / "state.json", {**state, "at": time.time() - 600})
    assert jobs.status(slow.project)["state"] == "cut_off"
    jobs.start(slow.project, "prepare", wait=0, links=links[1:])
    assert jobs.waiting(slow.project) == ["https://disk.example/a"], "the other is being brought"


def test_listening_that_goes_on_does_not_begin_with_other_files(talk, monkeypatch):
    """Killed after the last file had its words, it went on with those heard in another language."""
    from reelsmaker import media

    def unreadable(path):
        raise media.BadFile(f"{path.name} cannot be read.")

    monkeypatch.setattr(media, "probe", unreadable)
    asked = iter([["s2"], ["s1"], ["s1"]])
    monkeypatch.setattr(jobs, "to_hear", lambda *_: [talk.reel.sources[n] for n in next(asked)])
    say = lambda **news: None  # noqa: E731
    state = {"kind": "prepare", "options": {"lang": "ru"}}
    assert len(jobs._prepare(talk.project, state, say)["refused"]) == 1
    assert not jobs._prepare(talk.project, state, say).get("refused"), (
        "s2 is done, and s1 was not meant"
    )

    def refusal(*_):
        raise jobs.CannotHear("s1 cannot be heard anew")

    with monkeypatch.context() as patch:
        patch.setattr(jobs, "to_hear", refusal)
        jobs._prepare(talk.project, state, say)  # s1 is cut from, and was not meant either
        with pytest.raises(jobs.CannotHear):
            jobs._prepare(talk.project, {"kind": "prepare", "options": {"lang": "ru"}}, say)
    fresh = {"kind": "prepare", "options": {"lang": "ru"}}
    assert len(jobs._prepare(talk.project, fresh, say)["refused"]) == 1


def test_a_light_that_could_not_be_measured_is_tried_again_an_hour_later(talk, monkeypatch):
    from reelsmaker import color

    monkeypatch.setattr(jobs, "_drawn", lambda *_: {"drawn": []})
    monkeypatch.setattr(jobs, "_unmeasured", lambda *_: [])
    talk.edit({"op": "set", "color": {"auto": True}})
    note = color._note_path(talk.project, "s1")
    note.parent.mkdir(exist_ok=True)
    failed = {"sha256": talk.reel.sources["s1"]["sha256"], "failed": "the machine was busy"}
    jobs._write(note, failed)
    base = jobs.result_path(talk.project, "base", talk.reel)
    base.parent.mkdir(exist_ok=True)
    base.write_bytes(b"film")
    assert jobs._is_whole(talk.project, talk.reel), "not with every draft"
    long_ago = time.time() - color.AGAIN - 60
    os.utime(note, (long_ago, long_ago))
    assert not jobs._is_whole(talk.project, talk.reel)
    jobs._write(note, {**failed, "times": 2})
    os.utime(note, (long_ago, long_ago))
    assert jobs._is_whole(talk.project, talk.reel), "a film that never opens is not drawn for ever"
    talk.edit({"op": "set", "color": None})
    jobs.result_path(talk.project, "base", talk.reel).write_bytes(b"film")
    assert jobs._is_whole(talk.project, talk.reel), "nobody asks for it here"


def test_links_of_a_download_that_was_cut_off_outlive_a_video_that_is_ready(talk, monkeypatch):
    """ "Just give me the draft" was answered at once, and the files on their way were forgotten."""
    folder = talk.project.folder / "jobs"
    folder.mkdir(exist_ok=True)
    options = {"links": [{"link": "https://disk.example/a", "size": 5}]}
    state = {"kind": "fetch", "state": "run", "rev": 1, "options": options, "launch": "x"}
    jobs._write(folder / "state.json", {**state, "at": time.time() - 600})
    monkeypatch.setattr(jobs, "_is_whole", lambda *_: True)
    for kind in ("draft", "base"):
        ready = jobs.result_path(talk.project, kind, talk.reel)
        ready.parent.mkdir(exist_ok=True)
        ready.write_bytes(b"film")
    assert jobs.start(talk.project, "draft", wait=0)["state"] == "done"
    assert jobs.waiting(talk.project) == ["https://disk.example/a"]
