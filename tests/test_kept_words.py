"""What the person has asked for is not lost: while something else is being made, after a stop,
after a damage, and until every point of the instruction has its mark. Through the tools."""

import functools
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("hermes_sdk", reason="the SDK comes with Hermes")
Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")

from hermes_sdk import ToolError  # noqa: E402
from hermes_sdk.testing import FakeServices, TestHost  # noqa: E402
from test_tools import plugin  # noqa: E402, F401

CLIP = {"op": "add_clip", "src": "s1", "out": 90, "after": "end"}


class Terminal:
    """The terminal of Hermes: it is only written down what was started in it."""

    def __init__(self):
        self.watchers = 0

    def call(self, name, arguments):
        assert name == "terminal" and arguments["notify"]
        self.watchers += 1
        return {"session_id": f"t{self.watchers}"}


class Worker:
    """In place of the worker process: takes its lock and its state file, and ends when told."""

    def __init__(self, jobs):
        self.jobs = jobs
        self.started = []
        self.lock = None

    def __call__(self, project, python, state):
        self.end_lock()
        self.project, self.state = project, state
        self.started.append((state["kind"], state["options"]))
        self.lock = self.jobs.hold(project.folder / "jobs" / "worker.lock")
        assert self.lock.__enter__()
        self.write(state="run", percent=40)

    def write(self, **news):
        self.state = {**self.state, **news, "at": time.time()}
        self.jobs._write(self.project.folder / "jobs" / "state.json", self.state)

    def end_lock(self):
        if self.lock:
            self.lock.__exit__(None, None, None)
            self.lock = None

    def done(self, **news):
        """The work is ready. A video lies where the real worker puts it."""
        if self.state["kind"] in ("draft", "final"):
            reel = self.project.revision(self.state["rev"])
            file = self.jobs.result_path(self.project, self.state["kind"], reel)
            base = self.jobs.result_path(self.project, "base", reel)
            file.parent.mkdir(exist_ok=True)
            for path in (file, base):
                path.write_bytes(b"0")
            self.jobs._write(base.with_suffix(".json"), {"drawn": []})
            news = {"file": str(file), "findings": [], **news}
        self.write(state="done", percent=100, **news)
        self.end_lock()


@pytest.fixture
def terminal():
    return Terminal()


@pytest.fixture
def host(plugin, terminal):  # noqa: F811
    services = FakeServices(session_id="chat", tools=terminal)
    with TestHost(plugin.plugin, services=services) as running:
        yield running


@pytest.fixture
def worker(plugin, monkeypatch):  # noqa: F811
    jobs = sys.modules["reel_plugin.reelsmaker.jobs"]
    worker = Worker(jobs)
    monkeypatch.setattr(jobs, "_spawn", worker)
    monkeypatch.setattr(jobs, "start", functools.partial(jobs.start, wait=0))
    monkeypatch.setattr(jobs, "stop", functools.partial(jobs.stop, wait=0))
    yield worker
    worker.end_lock()


@pytest.fixture
def photo(tmp_path):
    Image.new("RGB", (300, 400), "#305090").save(tmp_path / "a.png")
    return str(tmp_path / "a.png")


def ask(host, **asked) -> dict:
    return host.call_tool("reelsmaker_open", asked)


def make(host, what, **asked) -> dict:
    return host.call_tool("reelsmaker_make", {"what": what, **asked})


def edit(host, *edits, **asked) -> dict:
    asked = {"rev": ask(host, **asked)["rev"], "edits": list(edits), **asked}
    return host.call_tool("reelsmaker_edit", asked)


def folder_of(host, answer) -> Path:
    return Path(host.services.data_dir) / "projects" / answer["project"]


@pytest.fixture
def cut(host, photo):
    """A reel of one photo that is ready for a draft."""
    ask(host, new=True, files=[photo], instruction="Фото первым. Не длиннее 5 секунд. Мне нравится")
    edit(host, CLIP)
    return host


TASKS = (
    {"op": "add_task", "quote": "Фото первым", "check": "look"},
    {"op": "add_task", "quote": "Не длиннее 5 секунд", "check": "code"},
    {"op": "add_task", "quote": "Мне нравится", "check": "person"},
)


# --- the points of the instruction ------------------------------------------------------------


def test_with_a_ready_video_the_first_thing_asked_is_to_mark_the_points(cut, worker):
    edit(cut, *TASKS)
    make(cut, "draft")
    worker.done()
    answer = ask(cut)
    assert [(row["task"], row["state"]) for row in answer["tasks_open"]] == [
        ("b1", "todo"),
        ("b2", "todo"),
        ("b3", "todo"),
    ]
    assert answer["tasks_open"][0]["quote"] == "Фото первым"
    first = answer["next"].split(". ")[0]
    assert "tasks_open" in first and "one reelsmaker_edit" in first and "change_task" in first
    assert "without `waits_for`" in first, "it does not answer for the person"
    assert "Send `work.file`" in answer["next"], "and the video is still sent"


def test_a_point_for_the_person_waits_for_the_person_and_not_for_the_agent(cut, worker):
    edit(cut, *TASKS)
    make(cut, "draft")
    worker.done()
    rows = {row["task"]: row.get("waits_for") for row in ask(cut)["tasks_open"]}
    assert rows == {"b1": None, "b2": None, "b3": "the person"}
    marks = [{"op": "change_task", "task": name, "state": "done"} for name in ("b1", "b2")]
    edit(cut, *marks)
    answer = ask(cut)
    assert [row["task"] for row in answer["tasks_open"]] == ["b3"]
    assert not answer["next"].startswith("First mark"), "the agent has done its part"
    assert "waits_for" in answer["next"], "the person is asked"
    edit(cut, {"op": "change_task", "task": "b3", "state": "done"})
    answer = ask(cut)
    assert "tasks_open" not in answer and "tasks_open" not in answer["next"]


def test_a_mark_that_an_edit_has_put_in_doubt_is_asked_for_again(cut, worker):
    edit(cut, TASKS[1])
    edit(cut, {"op": "change_task", "task": "b1", "state": "done"})
    edit(cut, {"op": "trim", "clip": "c1", "trim": [0, 30]})
    make(cut, "draft")
    worker.done()
    answer = ask(cut)
    assert [(row["task"], row["state"]) for row in answer["tasks_open"]] == [("b1", "recheck")]
    assert "tasks_open" in answer["next"].split(". ")[0]


# --- busy -------------------------------------------------------------------------------------


def test_a_final_asked_for_during_a_draft_is_not_lost(cut, worker):
    make(cut, "draft")
    answer = make(cut, "final")
    assert answer["not_started"] == {"what": "final"}
    assert "has not started" in answer["next"] and "draft" in answer["next"]
    assert "40 %" in answer["next"]
    assert [kind for kind, _ in worker.started] == ["draft"]
    worker.done()
    answer = ask(cut)
    assert answer["asked_meanwhile"] == [{"what": "final"}]
    assert "reelsmaker_make with what=final" in answer["next"]
    make(cut, **answer["asked_meanwhile"][0])
    assert [kind for kind, _ in worker.started] == ["draft", "final"]
    worker.done()
    answer = ask(cut)
    assert "asked_meanwhile" not in answer
    assert "Send `work.file`" in answer["next"]


def test_a_font_agreed_to_during_a_draft_comes_after_it(cut, worker):
    make(cut, "draft")
    answer = make(cut, "setup", font="noto-sans-sc")
    assert answer["not_started"] == {"what": "setup", "font": "noto-sans-sc"}
    worker.done()
    answer = ask(cut)
    assert "what=setup font=noto-sans-sc" in answer["next"]
    make(cut, **answer["asked_meanwhile"][0])
    assert worker.started[-1] == ("font", {"font": "noto-sans-sc"})


def test_a_draft_that_was_cut_off_goes_on_and_the_final_is_still_to_come(cut, worker):
    """The laptop has slept: the draft is taken up again by itself, and that answers no request."""
    make(cut, "draft")
    make(cut, "final")
    worker.end_lock()
    ask(cut)
    assert [kind for kind, _ in worker.started] == ["draft", "draft"]
    worker.done()
    assert ask(cut)["asked_meanwhile"] == [{"what": "final"}]


def test_a_better_draft_first_does_not_take_the_place_of_the_final(cut, worker):
    make(cut, "draft")
    make(cut, "final")
    worker.done()
    edit(cut, {"op": "trim", "clip": "c1", "trim": [0, 30]})
    make(cut, "draft")
    worker.done()
    assert "what=final" in ask(cut)["next"]


def test_requests_to_listen_are_kept_apart_by_file_and_by_consent(cut, worker):
    """Two languages for two files, and a yes to a download that the work going on has not had."""
    make(cut, "prepare", source="s1")
    assert make(cut, "prepare", source="s1").get("not_started") is None
    assert "not_started" in make(cut, "prepare"), "all the files are more than one"
    assert "not_started" in make(cut, "prepare", source="s1", download=True)
    worker.done()
    asked = [{"what": "prepare"}, {"what": "prepare", "source": "s1", "download": True}]
    assert ask(cut)["asked_meanwhile"] == asked
    make(cut, **asked[1])
    assert ask(cut)["asked_meanwhile"] == asked[:1]


def test_a_request_that_cannot_be_fulfilled_is_refused_at_once(cut, worker):
    """Written down, it would be named by `next` and refused, again and again."""
    make(cut, "draft")
    answer = make(cut, "prepare", lang="en", source="s7")
    assert isinstance(answer, ToolError) and "s7" in answer.message
    assert "asked_meanwhile" not in ask(cut)


def test_a_refused_request_does_not_take_another_one_with_it(cut, worker, monkeypatch):
    """Both are about one file, and only the second cannot be done."""
    make(cut, "draft")
    make(cut, "prepare", source="s1")
    real = worker.jobs.to_hear

    def to_hear(project, options):
        if options.get("lang"):
            raise worker.jobs.CannotHear("the reel is cut from its words")
        return real(project, options)

    monkeypatch.setattr(worker.jobs, "to_hear", to_hear)
    assert isinstance(make(cut, "prepare", source="s1", lang="en"), ToolError)
    assert ask(cut)["asked_meanwhile"] == [{"what": "prepare", "source": "s1"}]


def test_a_ready_draft_is_shown_although_files_wait(cut, worker):
    make(cut, "draft")
    project = worker.jobs.Project(folder_of(cut, ask(cut)))
    worker.jobs.keep_waiting(project, add=["https://files.example/b.mov"])
    worker.done()
    said = ask(cut)["next"]
    assert "Send `work.file`" in said
    assert said.index("Send `work.file`") < said.index("files=files_waiting")


def test_a_final_that_could_not_start_is_still_asked_for(cut, worker, monkeypatch):
    make(cut, "draft")
    make(cut, "final")
    worker.done()

    def refuse(*arguments):
        raise OSError("no memory for a new process")

    monkeypatch.setattr(worker.jobs, "_spawn", refuse)
    assert isinstance(make(cut, "final"), ToolError)
    assert ask(cut)["asked_meanwhile"] == [{"what": "final"}]


def test_a_ready_draft_is_shown_although_something_else_was_asked_for(cut, worker):
    make(cut, "draft")
    make(cut, "prepare", source="s1", lang="en")
    worker.done()
    said = ask(cut)["next"]
    assert "Send `work.file`" in said
    assert "what=prepare lang=en source=s1" in said


def test_the_same_draft_asked_for_twice_is_one_draft(cut, worker):
    make(cut, "draft")
    answer = make(cut, "draft")
    assert "not_started" not in answer
    worker.done()
    assert "asked_meanwhile" not in ask(cut)


def test_a_draft_of_a_newer_edit_is_not_the_one_that_is_being_made(cut, worker):
    make(cut, "draft")
    said = edit(cut, {"op": "trim", "clip": "c1", "trim": [0, 30]})
    assert "draft" in said["during"] and "before this edit" in said["during"]
    assert make(cut, "draft")["not_started"] == {"what": "draft"}
    worker.done()
    assert "what=draft" in ask(cut)["next"]


def test_an_undone_edit_repeated_during_a_draft_is_not_called_saved(cut, worker):
    rev = ask(cut)["rev"]
    trim = {"rev": rev, "edits": [{"op": "trim", "clip": "c1", "trim": [0, 30]}]}
    cut.call_tool("reelsmaker_edit", trim)
    edit(cut, {"op": "undo"})
    make(cut, "draft")
    again = cut.call_tool("reelsmaker_edit", trim)
    assert "undone" in again["not_there_now"]
    assert "saved" not in again["during"]
    assert "draft" in again["during"]


def test_a_mark_during_a_draft_changes_no_video(cut, worker):
    edit(cut, TASKS[0])
    make(cut, "draft")
    said = edit(cut, {"op": "change_task", "task": "b1", "state": "done"})
    assert "before this edit" not in said["during"]


def test_the_last_word_about_the_video_counts_and_the_others_stay(cut, worker):
    make(cut, "prepare")
    make(cut, "setup", font="noto-sans-sc")
    make(cut, "draft")
    make(cut, "final")
    worker.done()
    asked = ask(cut)["asked_meanwhile"]
    assert asked == [{"what": "setup", "font": "noto-sans-sc"}, {"what": "final"}]


def test_a_draft_asked_for_during_the_listening_does_not_come_before_the_cut(host, photo, worker):
    ask(host, new=True, files=[photo])
    make(host, "prepare")
    make(host, "draft")
    worker.done()
    assert "Call reelsmaker_read, choose the cut" in ask(host)["next"]
    edit(host, CLIP)
    assert "what=draft" in ask(host)["next"]


def test_what_was_asked_meanwhile_is_told_after_a_failure_too(cut, worker):
    make(cut, "draft")
    make(cut, "setup", font="noto-sans-sc")
    worker.write(state="failed", error="the disk is full")
    worker.end_lock()
    said = ask(cut)["next"]
    assert "Say plainly what failed" in said and "what=setup font=noto-sans-sc" in said


# --- stop -------------------------------------------------------------------------------------


def stop(host, worker) -> dict:
    """The worker ends as the real one does when it is told to."""
    real = worker.jobs.status

    def status(project):
        if worker.lock and (project.folder / "jobs" / "stop").exists():
            worker.write(state="stopped")
            worker.end_lock()
        return real(project)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(worker.jobs, "status", status)
        return make(host, "stop")


def test_after_a_stop_nothing_is_started_again_unasked(cut, worker):
    make(cut, "draft")
    make(cut, "final")
    for answer in (stop(cut, worker), ask(cut)):
        assert answer["work"]["state"] == "stopped"
        assert answer["next"].startswith("The person has stopped this")
        assert "start nothing" in answer["next"]
        assert "asked_meanwhile" not in answer, "a stop is a stop of everything"
    assert len(worker.started) == 1


def test_a_work_that_died_while_it_was_being_stopped_does_not_go_on(cut, worker):
    """Closed programs, a sleeping laptop: the worker is gone before it has seen the request."""
    make(cut, "draft")
    worker.end_lock()  # killed: the state file still says "run"
    assert make(cut, "stop")["work"]["state"] == "stopped"
    assert ask(cut)["work"]["state"] == "stopped"
    assert len(worker.started) == 1
    # The Studio stops it while an answer to the chat is on its way to take it up again.
    project = worker.jobs.Project(folder_of(cut, ask(cut)))
    worker.jobs.start(project, "draft", tries=2, rev=project.load().rev)
    assert len(worker.started) == 1
    make(cut, "draft")
    assert len(worker.started) == 2, "and a new request is a new request"


# --- several reels ----------------------------------------------------------------------------


def test_with_several_reels_an_edit_and_a_draft_need_the_name_of_one(host, photo, worker):
    first = ask(host, new=True, files=[photo], instruction="Про чайник")
    second = ask(host, new=True, files=[photo], instruction="Про лампу")
    before = [(folder_of(host, each) / "reel.json").read_bytes() for each in (first, second)]
    answers = [
        host.call_tool("reelsmaker_edit", {"rev": second["rev"], "edits": [CLIP]}),
        make(host, "draft"),
        make(host, "stop"),
    ]
    for answer in answers:
        assert isinstance(answer, ToolError)
        for each, about in ((first, "Про чайник"), (second, "Про лампу")):
            assert each["project"] in answer.message and about in answer.message
    after = [(folder_of(host, each) / "reel.json").read_bytes() for each in (first, second)]
    assert (after, worker.started) == (before, [])
    assert ask(host)["project"] == second["project"], "looking is free"
    asked = {"rev": first["rev"], "edits": [CLIP], "project": first["project"]}
    assert host.call_tool("reelsmaker_edit", asked)["rev"] == first["rev"] + 1


def test_the_next_step_can_be_done_as_it_is_told_when_there_are_other_reels(cut, photo, worker):
    mine = ask(cut)
    assert "project=" not in mine["next"], "one reel needs no name"
    ask(cut, new=True, files=[photo])
    assert f"project={mine['project']}" in ask(cut, project=mine["project"])["next"]
    make(cut, "draft", project=mine["project"])
    told = make(cut, "final", project=mine["project"])["next"]
    assert f"reelsmaker_open with project={mine['project']}" in told


def test_stop_without_a_name_is_for_the_only_reel_that_is_being_made(cut, photo, worker):
    mine = ask(cut)["project"]
    ask(cut, new=True, files=[photo])
    make(cut, "draft", project=mine)
    answer = stop(cut, worker)
    assert (answer["project"], answer["work"]["state"]) == (mine, "stopped")


# --- the same instruction ---------------------------------------------------------------------


def test_an_instruction_sent_again_is_there_once_and_its_points_can_be_named(host, photo):
    text = "Фото первым.\n\nНе длиннее 5 секунд"
    ask(host, new=True, files=[photo], instruction=text)
    answer = ask(host, instruction=f"  {text}\n")
    assert answer["instruction"] == text
    assert "already" in answer["same_instruction"]
    assert "same_instruction" not in ask(host, instruction="И музыку потише")
    done = edit(host, {"op": "add_task", "quote": "Фото первым", "check": "look"})
    assert done["changes"][0]["task"] == "b1"


# --- damage -----------------------------------------------------------------------------------


def test_a_damaged_reel_is_brought_back_by_opening_it(cut, worker):
    make(cut, "draft")
    worker.done()
    opened = ask(cut)
    folder = folder_of(cut, opened)
    sources = {path.name: path.read_bytes() for path in (folder / "sources").iterdir()}
    history = {path.name: path.read_bytes() for path in (folder / "history").iterdir()}
    (folder / "reel.json").write_bytes(b"")
    assert "reelsmaker_open" in cut.call_tool("reelsmaker_read", {}).message
    answer = ask(cut)
    assert (answer["rev"], answer["length_seconds"]) == (opened["rev"], 3)
    assert "damaged" in answer["recovered"]
    assert {path.name: path.read_bytes() for path in (folder / "sources").iterdir()} == sources
    assert {path.name: path.read_bytes() for path in (folder / "history").iterdir()} == history
    assert "Send `work.file`" in answer["next"], "the video of this very edit is still good"
    assert "recovered" not in ask(cut)


def test_a_reel_opens_when_the_edit_of_its_last_video_is_lost(cut, worker):
    """The last revision is damaged in both places, and the last draft has shown that very one."""
    before = ask(cut)["rev"]
    edit(cut, {"op": "trim", "clip": "c1", "trim": [0, 30]})
    make(cut, "draft")
    worker.done()
    folder = folder_of(cut, ask(cut))
    (folder / "reel.json").write_bytes(b"{")
    (folder / "history" / f"{before + 1:06d}.json").write_bytes(b"{")
    answer = ask(cut)
    assert (answer["rev"], answer["work"]) == (before, None)
    assert f"revision {before}" in answer["recovered"]
    assert "what=draft" in answer["next"]


# --- small ones -------------------------------------------------------------------------------


def test_one_watcher_is_started_for_one_work(cut, worker, terminal):
    """A second one ends at once, and its end is a notice about nothing."""
    make(cut, "draft")
    assert ask(cut)["work"]["notice"] is True
    assert terminal.watchers == 1, "the first is still on its way to its lock"
    worker.done()
    make(cut, "final")
    assert terminal.watchers == 2, "another work needs another notice"


def test_a_watcher_that_never_appeared_is_started_again(cut, worker, terminal, monkeypatch):
    make(cut, "draft")
    now = time.time()
    monkeypatch.setattr(worker.jobs.time, "time", lambda: now + 60)
    ask(cut)
    assert terminal.watchers == 2


def test_a_worker_that_cannot_be_started_is_told_in_words(cut, monkeypatch, plugin):  # noqa: F811
    jobs = sys.modules["reel_plugin.reelsmaker.jobs"]

    def refuse(*arguments, **options):
        raise FileNotFoundError(2, "No such file or directory", "nice")

    monkeypatch.setattr(jobs.subprocess, "Popen", refuse)
    answer = make(cut, "draft")
    assert isinstance(answer, ToolError)
    assert "did not start" in answer.message
    assert ask(cut)["work"]["state"] == "failed"
