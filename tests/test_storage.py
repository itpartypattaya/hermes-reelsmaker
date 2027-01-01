"""The project survives crashes, two editors at once and damaged files."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from reelsmaker import project as project_module
from reelsmaker.ops import edit
from reelsmaker.project import (
    BrokenProject,
    BrokenTranscript,
    Busy,
    Conflict,
    NotFound,
    Project,
    UnknownSchema,
)

WORKER = Path(__file__).with_name("worker.py")


def start(mode: str, project: Project, *args: object) -> subprocess.Popen:
    command = [sys.executable, str(WORKER), mode, str(project.folder.parent), project.id]
    return subprocess.Popen(
        [*command, *map(str, args)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )


def brand(name: str) -> list[dict]:
    return [{"op": "set", "brand": name}]


def files(folder: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and path.name != "project.lock"
    }


# --- reading and writing ---


def test_project_is_read_back_by_id_from_a_cyrillic_folder(talk, root):
    talk.edit({"op": "add_brief", "text": "В начале — фото вывески «Ёлка» 🎄"})
    again = Project.open(root, talk.project.id).load()
    assert again.data["brief"]["text"] == "В начале — фото вывески «Ёлка» 🎄"
    assert again.data == talk.reel.data
    # Readable by a person too, not \u0432\u043d.
    assert "вывески" in (talk.project.folder / "reel.json").read_text(encoding="utf-8")


def test_every_edit_is_a_revision_with_its_author(empty):
    empty.edit({"op": "set", "brand": "school"}, by="agent")
    empty.edit({"op": "set", "brand": "camp"}, by="person")
    names = sorted(path.name for path in (empty.project.folder / "history").iterdir())
    assert names == ["000001.json", "000002.json", "000003.json"]
    assert [empty.project.entry(rev)["by"] for rev in (2, 3)] == ["agent", "person"]
    assert [empty.project.revision(rev).data.get("brand") for rev in (1, 2, 3)] == [
        None,
        "school",
        "camp",
    ]


def test_snapshot_for_a_render_does_not_change_with_later_edits(talk):
    rev = talk.reel.rev
    path = talk.project.folder / "history" / f"{rev:06d}.json"
    content, before = path.read_bytes(), talk.project.revision(rev).layout()
    talk.edit({"op": "cut", "clip": "c1", "from": "w3", "to": "w5"})
    talk.undo()
    assert path.read_bytes() == content
    assert talk.project.revision(rev).layout() == before
    with pytest.raises(NotFound):
        talk.project.revision(rev + 100)


@pytest.mark.parametrize("project_id", ["r-0000", "../secrets", "r-7f3a/../..", "", "C:\\"])
def test_only_ids_of_existing_projects_open(root, project_id):
    root.mkdir()
    with pytest.raises(NotFound):
        Project.open(root, project_id)


def test_edit_that_changes_nothing_makes_no_revision(talk):
    talk.edit({"op": "set", "brand": "school"})
    before = files(talk.project.folder)
    assert talk.edit({"op": "set", "brand": "school"})["unchanged"] is True
    assert files(talk.project.folder) == before


# --- the same command twice, two editors at once ---


def test_repeated_command_is_answered_again_and_not_applied_twice(talk):
    rev = talk.reel.rev
    cut = [{"op": "cut", "clip": "c1", "from": "w3", "to": "w4"}]
    first = edit(talk.project, rev, "agent", cut)
    before = files(talk.project.folder)
    second = edit(talk.project, rev, "agent", cut)
    assert (first["repeated"], second["repeated"]) == (False, True)
    assert {**second, "repeated": False} == first
    assert files(talk.project.folder) == before


def test_a_repeated_command_that_was_taken_back_meanwhile_is_not_called_done(talk):
    """The answer was lost, the person has pressed "Undo", and the agent sends the same again."""
    rev = talk.reel.rev
    cut = [{"op": "cut", "clip": "c1", "from": "w3", "to": "w4"}]
    edit(talk.project, rev, "agent", cut)
    talk.edit({"op": "add_brief", "text": "Спасибо"})
    assert "taken_back" not in edit(talk.project, rev, "agent", cut), "only a message came after it"
    undone = talk.undo()["rev"]
    before = files(talk.project.folder)
    answer = edit(talk.project, rev, "agent", cut)
    assert answer["taken_back"] == {"rev": undone, "by": "person"}
    assert files(talk.project.folder) == before, "and it is not made again against their will"
    talk.undo(to=rev + 1)
    assert "taken_back" not in edit(talk.project, rev, "agent", cut), "the edit is there again"


def test_edit_for_an_old_revision_is_refused_with_an_explanation(talk):
    rev = talk.reel.rev
    talk.edit({"op": "set", "brand": "school"}, by="person")
    before = files(talk.project.folder)
    with pytest.raises(Conflict) as refusal:
        edit(talk.project, rev, "agent", brand("camp"))
    assert refusal.value.rev == rev + 1
    assert "Nothing was changed" in str(refusal.value)
    assert f"{rev + 1} by person" in str(refusal.value)
    assert files(talk.project.folder) == before


@pytest.mark.parametrize("base", [0, -1, 999])
def test_revision_that_never_existed_is_a_conflict(talk, base):
    with pytest.raises(Conflict):
        edit(talk.project, base, "agent", brand("camp"))


def test_two_processes_editing_one_revision_only_one_succeeds(empty, tmp_path):
    rev = empty.reel.rev
    slow = start("slow", empty.project, tmp_path, rev)
    deadline = time.monotonic() + 20
    while not (tmp_path / "inside").exists():
        assert time.monotonic() < deadline and slow.poll() is None, slow.stderr.read()
        time.sleep(0.01)
    # The other process is inside its edit now, past the check of the revision.
    (tmp_path / "rival").touch()
    with pytest.raises(Conflict):
        edit(empty.project, rev, "person", brand("rival"))
    output, errors = slow.communicate(timeout=20)
    assert output.strip() == str(rev + 1), errors
    assert empty.reel.data["brand"] == "slow"


def test_no_edit_is_lost_when_two_processes_write_all_the_time(empty):
    count = 15
    rivals = [start("storm", empty.project, name, count) for name in "AB"]
    seen = [empty.reel.rev]
    while any(rival.poll() is None for rival in rivals):
        # The Studio reads all the while and must neither fail nor stop the writers.
        seen.append(empty.project.load().rev)
    for rival in rivals:
        assert rival.returncode == 0, rival.stderr.read()
    assert seen == sorted(seen)
    said = empty.reel.data["brief"]["text"].split("\n\n")
    assert sorted(said) == sorted(f"{name}{i}." for name in "AB" for i in range(count))
    assert empty.reel.rev == 1 + 2 * count
    # Each revision adds exactly one line to the one before: nobody wrote over anybody.
    for rev in range(2, empty.reel.rev + 1):
        text = empty.project.revision(rev).data["brief"]["text"]
        assert text.startswith(empty.project.revision(rev - 1).data["brief"]["text"])


def test_editor_waiting_too_long_is_told_so(empty, monkeypatch):
    monkeypatch.setattr(project_module, "LOCK_TIMEOUT", 0.1)
    with empty.project._lock(), pytest.raises(Busy):
        edit(empty.project, 1, "agent", brand("school"))
    assert edit(empty.project, 1, "agent", brand("school"))["rev"] == 2


# --- crashes ---


@pytest.mark.parametrize("point", ["fsync-1", "replace-1", "fsync-2", "replace-2"])
def test_process_that_dies_while_saving_leaves_the_previous_revision(talk, point):
    before = talk.content()
    rev = talk.reel.rev
    dead = start("die", talk.project, point)
    _, errors = dead.communicate(timeout=20)
    assert dead.returncode == 9, errors
    assert talk.reel.rev == rev
    assert talk.content() == before
    # The dead process holds nothing: the same edit goes through and undoes as usual.
    assert talk.edit({"op": "set", "brand": "new"})["rev"] == rev + 1
    assert talk.project.revision(rev + 1).data["brand"] == "new"
    talk.undo()
    assert talk.content() == before


def test_process_killed_at_a_random_moment_loses_at_most_the_edit_in_progress(empty):
    for pause in (0.0, 0.013, 0.029, 0.041, 0.057):
        victim = start("spin", empty.project)
        victim.stdout.readline()
        time.sleep(pause)
        victim.kill()
        output, _ = victim.communicate(timeout=20)
        saved = max([int(line) for line in output.split()], default=0)
        rev = empty.reel.rev
        assert saved <= rev
        assert empty.reel.data == empty.project.revision(rev).data
        assert empty.edit({"op": "set", "brand": "alive"})["rev"] == rev + 1


# --- damaged files ---


DAMAGED = {
    "empty": b"",
    "half": b'{\n "schema": 1,\n "id": "r-',
    "zeros": b"\0" * 512,
    "other encoding": '{"text": "Привет"}'.encode("cp1251"),
    "not a reel": b"[1, 2, 3]",
    "null": b"null",
}


@pytest.mark.parametrize("content", DAMAGED.values(), ids=DAMAGED.keys())
def test_damaged_project_is_reported_kept_aside_and_recovered(talk, content):
    talk.edit({"op": "cut", "clip": "c1", "from": "w3", "to": "w4"})
    good, rev = talk.content(), talk.reel.rev
    path = talk.project.folder / "reel.json"
    path.write_bytes(content)
    with pytest.raises(BrokenProject):
        talk.project.load()
    with pytest.raises(BrokenProject):
        edit(talk.project, rev, "agent", brand("camp"))
    assert path.read_bytes() == content, "a refused edit must not touch the evidence"

    assert talk.project.recover().rev == rev
    assert talk.content() == good
    assert (talk.project.folder / "reel.broken.json").read_bytes() == content
    assert talk.edit({"op": "set", "brand": "camp"})["rev"] == rev + 1


def test_a_reel_of_a_newer_plugin_is_not_called_damaged_and_not_rolled_back(talk):
    """After an update a Hermes that was not restarted reads new reels with the old code."""
    talk.edit({"op": "cut", "clip": "c1", "from": "w3", "to": "w4"})
    path = talk.project.folder / "reel.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["captions"]["dances"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    written = path.read_bytes()
    for read in (talk.project.load, talk.project.recover):
        with pytest.raises(UnknownSchema, match="restart Hermes"):
            read()
    assert path.read_bytes() == written


def test_missing_reel_file_is_recovered(talk):
    good = talk.content()
    (talk.project.folder / "reel.json").unlink()
    with pytest.raises(BrokenProject):
        talk.project.load()
    talk.project.recover()
    assert talk.content() == good


def test_recovery_skips_a_revision_that_is_damaged_too(talk):
    rev, good = talk.reel.rev, talk.content()
    talk.edit({"op": "set", "brand": "camp"})
    (talk.project.folder / "history" / f"{rev + 1:06d}.json").write_bytes(b"")
    (talk.project.folder / "reel.json").write_bytes(b"")
    assert talk.project.recover().rev == rev
    assert talk.content() == good


def test_recovery_leaves_a_healthy_project_alone(talk):
    before = files(talk.project.folder)
    talk.project.recover()
    assert files(talk.project.folder) == before


def test_project_of_a_newer_plugin_is_not_rolled_back_as_damaged(talk):
    path = talk.project.folder / "reel.json"
    newer = path.read_text(encoding="utf-8").replace('"schema": 1', '"schema": 2').encode()
    path.write_bytes(newer)
    with pytest.raises(UnknownSchema):
        talk.project.load()
    with pytest.raises(UnknownSchema):
        talk.project.recover()
    assert path.read_bytes() == newer


def test_lost_transcript_is_named_and_does_not_roll_the_project_back(talk):
    before = (talk.project.folder / "reel.json").read_bytes()
    (talk.project.folder / "transcripts" / "t1.json").write_bytes(b"")
    fresh = Project(talk.project.folder)
    with pytest.raises(BrokenTranscript, match="t1"):
        fresh.load()
    with pytest.raises(BrokenTranscript):
        fresh.recover()
    assert (talk.project.folder / "reel.json").read_bytes() == before


# --- transcripts ---


def test_transcript_gets_a_new_number_and_is_never_rewritten(empty):
    first = empty.project.write_transcript([("Раз", 0.0, 0.5)])
    content = (empty.project.folder / "transcripts" / "t1.json").read_bytes()
    second = empty.project.write_transcript([("Раз", 0.1, 0.5)])
    assert (first, second) == ("t1", "t2")
    assert (empty.project.folder / "transcripts" / "t1.json").read_bytes() == content


def test_seconds_become_whole_frames(empty):
    name = empty.project.write_transcript(
        [("touching", 0.52, 0.88), ("words", 0.88, 1.24), ("instant", 1.24, 1.24)]
    )
    frames = [(word.start, word.end) for word in empty.project.transcript(name).words]
    assert frames == [(16, 26), (26, 37), (37, 38)]


@pytest.mark.parametrize(
    "words",
    [
        [],
        [("back", 2.0, 1.0)],
        [("later", 5.0, 6.0), ("earlier", 1.0, 2.0)],
        [("endless", 0.0, float("inf"))],
        [("half of an emoji \ud83d", 0.0, 1.0)],
    ],
    ids=["none", "ends before start", "out of order", "infinite", "broken text"],
)
def test_transcript_that_cannot_be_used_is_not_saved(empty, words):
    with pytest.raises(BrokenTranscript):
        empty.project.write_transcript(words)
    assert not list((empty.project.folder / "transcripts").iterdir())
