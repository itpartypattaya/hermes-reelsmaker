"""A large file on its way from a phone into the reel, through the tools as Hermes calls them."""

import io
import json
import os
import random
import re
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("hermes_sdk", reason="the SDK comes with Hermes")
Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")
psutil = pytest.importorskip("psutil", reason="the tests kill processes through psutil")

from disk import LINK, YANDEX, Disk, close, lead, spawner  # noqa: E402
from hermes_sdk.services import SessionOrigin  # noqa: E402
from hermes_sdk.testing import FakePolicy, FakeServices, TestHost  # noqa: E402
from test_tools import plugin  # noqa: E402, F401

NOISE = random.Random(3).randbytes(900 * 700 * 3)


@pytest.fixture
def host(plugin):  # noqa: F811
    services = FakeServices(session_id="chat", policy=FakePolicy(blocked_hosts={"cloud.mail.ru"}))
    with TestHost(plugin.plugin, services=services) as running:
        yield running


@pytest.fixture
def ours(plugin):  # noqa: F811
    """The modules as the plugin has them."""
    return sys.modules["reel_plugin.reelsmaker.jobs"], sys.modules["reel_plugin.reelsmaker.fetch"]


@pytest.fixture
def disk(ours, monkeypatch):
    jobs, fetch = ours
    out = io.BytesIO()
    Image.frombytes("RGB", (900, 700), NOISE).save(out, "PNG")
    server = Disk(out.getvalue())  # 1.9 MB
    server.name = "Вывеска.png"
    server.started = []
    monkeypatch.setattr(fetch, "dial", lead(server.server_port, fetch.dial))
    monkeypatch.setattr(jobs, "_spawn", spawner(server.server_port, server.started))
    yield server
    server.slow = 0
    close(server.started)
    server.shutdown()
    server.server_close()


def ask(host, **asked) -> dict:
    return host.call_tool("reelsmaker_open", asked)


def until(host, *states, limit=20) -> dict:
    end = time.monotonic() + limit
    while time.monotonic() < end:
        answer = ask(host)
        if (answer["work"] or {}).get("state") in states:
            return answer
        time.sleep(0.05)
    raise AssertionError(answer)


def folder_of(host, answer) -> Path:
    return Path(host.services.data_dir) / "projects" / answer["project"]


# --- a link -----------------------------------------------------------------------------------


def test_a_link_becomes_a_material_of_the_reel(host, disk):
    ask(host, new=True, files=[LINK], instruction="Фото первым")
    answer = until(host, "done")
    assert answer["work"]["taken"] == ["s1"]
    assert [source["kind"] for source in answer["sources"]] == ["photo"]
    assert "files_waiting" not in answer
    assert "reelsmaker_edit" in answer["next"]
    assert list((folder_of(host, answer) / "downloads").iterdir()) == [], "a copy is left"


def test_the_talk_goes_on_while_a_file_comes_and_stop_keeps_what_has_come(host, disk):
    disk.slow = 0.4
    began = time.monotonic()
    answer = ask(host, new=True, files=[LINK])
    assert time.monotonic() - began < 15
    assert answer["work"]["kind"] == "fetch"
    end = time.monotonic() + 20
    while ask(host)["work"]["percent"] < 20 and time.monotonic() < end:
        time.sleep(0.1)
    stopped = host.call_tool("reelsmaker_make", {"what": "stop"})["work"]
    assert (stopped["state"], stopped["percent"] >= 20) == ("stopped", True)
    # What the person has stopped does not begin again by itself, and the link is not lost.
    answer = ask(host)
    assert "files_waiting" not in answer
    assert answer["links_stopped"] == [LINK]
    assert answer["next"].startswith("The person has stopped this")
    assert "files=links_stopped" in answer["next"]
    disk.slow = 0
    disk.asked.clear()
    ask(host, files=[LINK])
    answer = until(host, "done")
    assert answer["work"]["taken"] == ["s1"]
    assert "links_stopped" not in answer
    assert disk.asked[-1][1] > 0, "it began from the beginning"


def test_of_two_links_only_the_one_that_has_not_come_waits_after_a_stop(host, disk):
    second = LINK.replace("a.mov", "b.mov")
    disk.slow = 0.15  # five seconds for each
    ask(host, new=True, files=[LINK, second])
    end = time.monotonic() + 20
    while not ask(host)["sources"] and time.monotonic() < end:
        time.sleep(0.05)
    assert host.call_tool("reelsmaker_make", {"what": "stop"})["work"]["state"] == "stopped"
    assert ask(host)["links_stopped"] == [second]


def test_a_download_that_died_while_it_was_being_stopped_leaves_its_link(host, disk, ours):
    jobs, _ = ours
    disk.slow = 0.4
    answer = ask(host, new=True, files=[LINK])
    until(host, "run")
    psutil.Process(jobs.status(jobs.Project(folder_of(host, answer)))["pid"]).kill()
    stopped = host.call_tool("reelsmaker_make", {"what": "stop"})
    assert (stopped["work"]["state"], stopped["links_stopped"]) == ("stopped", [LINK])
    assert len(disk.started) == 1


def test_a_download_cut_off_goes_on_at_the_next_question(host, disk, ours):
    jobs, _ = ours
    disk.slow = 0.4
    ask(host, new=True, files=[LINK])
    end = time.monotonic() + 20
    while ask(host)["work"]["percent"] < 10 and time.monotonic() < end:
        time.sleep(0.05)
    project = jobs.Project(folder_of(host, ask(host)))
    psutil.Process(jobs.status(project)["pid"]).kill()
    disk.slow = 0
    assert until(host, "done")["work"]["taken"] == ["s1"]
    assert disk.asked[-1][1] > 0
    assert len(disk.started) == 2


def test_an_expired_address_is_checked_again_and_the_file_comes(host, disk):
    """The signed address dies half-way. The worker may not look for another by itself."""
    disk.cuts, disk.cut_at = 1, 700_001
    disk.at_cut = lambda: setattr(disk, "token", disk.token + 5)
    ask(host, new=True, files=[YANDEX])
    answer = until(host, "done")
    assert answer["files_waiting"] == [YANDEX]
    assert "files=files_waiting" in answer["next"]
    ask(host, files=answer["files_waiting"])
    assert until(host, "done")["work"]["taken"] == ["s1"]
    assert disk.sent == len(disk.data)


def test_a_link_sent_during_another_download_waits_for_its_turn(host, disk):
    disk.slow = 0.4
    ask(host, new=True, files=[LINK])
    second = LINK.replace("a.mov", "b.mov")
    assert ask(host, files=[second])["files_waiting"] == [second]
    assert "/b.mov" not in [path for path, _ in disk.asked], "a disk counts the requests"
    disk.slow = 0
    answer = until(host, "done")
    assert "files=files_waiting" in answer["next"]
    ask(host, files=answer["files_waiting"])
    assert "files_waiting" not in until(host, "done")


def test_one_bad_link_does_not_stop_the_other_and_is_named(host, disk):
    bad = "https://cloud.mail.ru/public/Ab1/Cd2"  # forbidden by the owner of this Hermes
    answer = ask(host, new=True, files=[bad, LINK, "http://files.example/a.mov"])
    assert [text.split(": ")[0] for text in answer["refused_files"]] == [
        bad,
        "http://files.example/a.mov",
    ]
    assert "Blocked host" in answer["refused_files"][0]
    answer = until(host, "done")
    assert answer["work"]["taken"] == ["s1"]
    assert "files_waiting" not in answer


def test_a_link_that_gave_nothing_is_remembered_until_it_does(host, disk, ours):
    """The Studio shows it: the agent names it once in the chat and goes on with the next work."""
    jobs, _ = ours
    bad, good = disk.data, LINK.replace("a.mov", "b.mov")
    disk.data = b"not a picture" * 1000
    forbidden = "https://cloud.mail.ru/public/Ab1/Cd2"
    answer = ask(host, new=True, files=[LINK, forbidden])
    until(host, "done")
    project = jobs.Project(folder_of(host, answer))
    lost = {row["name"]: row["code"] for row in jobs.lost(project)}
    assert lost == {forbidden: "address", "Вывеска.png": "bad_file"}
    disk.data = bad
    ask(host, files=[good])
    assert until(host, "done")["work"]["taken"] == ["s1"]
    assert len(jobs.lost(project)) == 2, "another file has come, these have not"
    ask(host, files=[LINK])
    until(host, "done")
    assert [row["name"] for row in jobs.lost(project)] == [forbidden]


def test_a_link_that_gave_nothing_is_kept_without_its_keys(host, ours):
    """Everybody who uses this agent sees the Studio."""
    jobs, _ = ours
    link = "https://guest:pass-1@cloud.mail.ru/public/Ab1/Cd2?sign=pass-2#pass-3"
    project = jobs.Project(folder_of(host, ask(host, new=True, files=[link])))
    assert [row["name"] for row in jobs.lost(project)] == ["https://cloud.mail.ru/public/Ab1/Cd2"]
    assert "pass-" not in (project.folder / "jobs" / "lost.json").read_text("utf-8")


def test_a_file_that_came_and_cannot_be_opened_is_named_as_the_person_knows_it(host, disk):
    disk.data = b"not a picture" * 1000
    ask(host, new=True, files=[LINK])
    answer = until(host, "done")
    said = answer["work"]["refused"][0]
    assert "Вывеска.png" in said
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{8}", said), "a name of ours"
    assert answer["next"].startswith("First tell the person which files did not come")
    assert list((folder_of(host, answer) / "downloads").iterdir()) == []


def test_a_reel_of_another_project_is_not_held_up_by_a_download(host, disk, ours):
    jobs, _ = ours
    disk.slow = 0.4  # twelve seconds for the file, and the call returns after six
    answer = ask(host, new=True, files=[LINK])
    until(host, "run")
    assert not jobs.held(folder_of(host, answer).parent / "heavy.lock")


# --- the folder -------------------------------------------------------------------------------


def picture(path: Path, shade: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (30, 40), (shade, 80, 80)).save(path)
    return path


def test_files_put_into_the_folder_are_taken_when_the_person_says_so(host):
    answer = ask(host, new=True)
    place = Path(answer["inbox"])
    first = picture(place / "IMG_10.png", 10)
    picture(place / "IMG_2.png", 90)
    picture(place / "с телефона" / "IMG_1.png", 200)
    assert ask(host)["sources"] == [], "nobody has said that they are ready"
    answer = ask(host, from_inbox=True)
    assert answer["taken"] == ["s1", "s2", "s3"]
    shades = [
        Image.open(place.parent / "sources" / file.name).getpixel((0, 0))[0]
        for file in sorted((place.parent / "sources").iterdir(), key=os.path.getmtime)
    ]
    assert shades == [90, 10, 200], "2 goes before 10"
    assert first.exists(), "the person's own file is not ours to take away"
    again = ask(host, from_inbox=True)
    assert "taken" not in again
    assert "nothing new" in again["refused_files"][0]


def test_a_replaced_file_is_new(host):
    place = Path(ask(host, new=True)["inbox"])
    picture(place / "a.png", 10)
    ask(host, from_inbox=True)
    picture(place / "a.png", 90)
    os.utime(place / "a.png", (1, 1))
    assert ask(host, from_inbox=True)["taken"] == ["s2"]


def test_uploads_of_the_studio_are_not_touched(host):
    place = Path(ask(host, new=True)["inbox"])
    number = "u-0123456789abcdef"
    for name in (number, f"{number}.json", f"{number}.part", f"{number}.png", ".hidden.png"):
        picture(place / "x.png", 10).replace(place / name)
    before = {path.name: path.read_bytes() for path in place.iterdir()}
    assert "nothing new" in ask(host, from_inbox=True)["refused_files"][0]
    assert {path.name: path.read_bytes() for path in place.iterdir()} == before


def test_a_file_that_still_grows_is_left_for_later(host):
    import threading

    place = Path(ask(host, new=True)["inbox"])
    whole = picture(place.parent / "whole.png", 10).read_bytes()
    picture(place / "b.png", 90)
    growing = place / "a.png"
    growing.write_bytes(whole[:40])

    def copy():
        time.sleep(0.4)
        growing.write_bytes(whole)

    thread = threading.Thread(target=copy)
    thread.start()
    answer = ask(host, from_inbox=True)
    thread.join()
    assert answer["taken"] == ["s1"]
    assert "a.png is still being copied" in answer["refused_files"][0]
    assert ask(host, from_inbox=True)["taken"] == ["s2"]


def test_what_is_no_film_in_the_folder_is_named_once(host):
    """A camera writes small files of its own beside every film."""
    place = Path(ask(host, new=True)["inbox"])
    picture(place / "a.png", 10)
    (place / "GX010042.THM").write_bytes(b"its own")
    answer = ask(host, from_inbox=True)
    assert answer["taken"] == ["s1"]
    assert "GX010042.THM" in answer["refused_files"][0]
    picture(place / "b.png", 90)
    answer = ask(host, from_inbox=True)
    assert answer["taken"] == ["s2"]
    assert "refused_files" not in answer


def test_a_link_to_a_file_in_the_folder_is_named(host, tmp_path):
    """Instead of a copy of four gigabytes. It was passed over, and the answer was "nothing new"."""
    place = Path(ask(host, new=True)["inbox"])
    try:
        (place / "море.mov").symlink_to(picture(tmp_path / "far.png", 10))
    except OSError:
        pytest.skip("this account may not make symlinks")
    picture(place / "a.png", 90)
    answer = ask(host, from_inbox=True)
    assert answer["taken"] == ["s1"]
    (said,) = answer["refused_files"]
    assert "море.mov is a link" in said
    (said,) = ask(host, from_inbox=True)["refused_files"]
    assert "море.mov is a link" in said, "and not that there is nothing new"


def test_a_reel_opens_when_a_small_file_beside_it_is_damaged(host):
    """A disk that failed, or a program that keeps folders the same on two machines."""
    answer = ask(host, new=True)
    place = Path(answer["inbox"])
    picture(place / "a.png", 10)
    ask(host, from_inbox=True)
    folder = place.parent / "jobs"
    for name in ("state.json", "waiting.json", "asked.json", "names.json", "inbox.json"):
        for content in (b"", b'{"kind": "dra', b"\xff\xfe", b"[]"):
            (folder / name).write_bytes(content)
            answer = ask(host, from_inbox=name == "inbox.json")
            assert [source["id"] for source in answer["sources"]] == ["s1"], (name, content)
            assert (folder / f"{name}.broken").read_bytes() == content, "it may tell the reason"
            left = folder / name  # a new one may be there by now
            assert not left.exists() or json.loads(left.read_bytes())


def test_a_file_whose_end_is_missing_is_refused_and_offered_again(host):
    place = Path(ask(host, new=True)["inbox"])
    whole = picture(place / "a.png", 10).read_bytes()
    (place / "a.png").write_bytes(whole[:60])
    assert "a.png" in ask(host, from_inbox=True)["refused_files"][0]
    (place / "a.png").write_bytes(whole)
    assert ask(host, from_inbox=True)["taken"] == ["s1"]


def test_removing_a_reel_leaves_what_the_person_has_put_there(host):
    answer = ask(host, new=True)
    place = Path(answer["inbox"])
    only = picture(place / "папка" / "only copy.png", 10)
    ask(host, from_inbox=True)
    said = ask(host, project=answer["project"], remove=True)
    assert only.exists()
    assert str(place) in said["note"]
    assert [path.name for path in place.parent.iterdir()] == ["inbox"]


def test_nothing_of_the_person_is_deleted_only_because_it_is_not_taken(host):
    """Hidden files, unknown kinds: they are not for the reel, and they may be the only copies."""
    answer = ask(host, new=True)
    place = Path(answer["inbox"])
    kept = [place / ".original.png", place / ".phone" / "a.png", place / "notes.txt"]
    for path in kept:
        picture(path.with_suffix(".png"), 10).replace(path)
    upload = place / "u-0123456789abcdef"
    upload.write_bytes(b"0")
    ask(host, project=answer["project"], remove=True)
    assert [path.exists() for path in kept] == [True] * 3
    assert not upload.exists(), "an upload of the Studio goes with its reel"


# --- names ------------------------------------------------------------------------------------


def named(answer: dict) -> list[tuple[str, list[str]]]:
    return [(source["id"], source["names"]) for source in answer["sources"]]


def test_the_agent_knows_the_files_as_the_person_calls_them(host, disk, tmp_path):
    """“kitchen first, IMG_1234 to the end” has to make sense, also when the talk is resumed."""
    place = Path(ask(host, new=True)["inbox"])
    picture(place / "kitchen.png", 10)
    picture(place / "с телефона" / "IMG_1234.png", 90)
    ask(host, from_inbox=True)
    ask(host, files=[LINK])
    until(host, "done")
    ask(host, files=[str(picture(tmp_path / "Вход.png", 200))])
    assert named(ask(host)) == [
        ("s1", ["kitchen.png"]),
        ("s2", ["с телефона/IMG_1234.png"]),
        ("s3", ["Вывеска.png"]),
        ("s4", ["Вход.png"]),
    ]


def test_one_file_sent_under_two_names_answers_to_both(host, disk):
    place = Path(ask(host, new=True)["inbox"])
    first = picture(place / "a.png", 10)
    ask(host, from_inbox=True)
    (place / "kitchen.png").write_bytes(first.read_bytes())
    ask(host, from_inbox=True)
    ask(host, files=[LINK])
    until(host, "done")
    disk.name = "Другое имя.png"
    ask(host, files=[LINK.replace("a.mov", "b.mov")])
    until(host, "done")
    again = [("s1", ["a.png", "kitchen.png"]), ("s2", ["Вывеска.png", "Другое имя.png"])]
    assert named(ask(host)) == again
    ask(host, files=[str(first)])
    assert named(ask(host)) == again, "the same name is not written twice"


# --- the finished reel ------------------------------------------------------------------------


@pytest.fixture
def finished(host, ours, monkeypatch, tmp_path):
    """A final of 3 MB in a chat that takes 1 MB; the render itself is not wanted here."""
    jobs, _ = ours
    monkeypatch.setattr(jobs, "TELEGRAM", 1 << 20)
    started = []

    def worker(project, python, state):
        started.append(state["options"])
        file = jobs.result_path(project, "final", project.load())
        jobs.light(file).write_bytes(b"0")
        done = {**state, "state": "done", "file": str(file), "at": time.time()}
        jobs._write(project.folder / "jobs" / "state.json", done)

    monkeypatch.setattr(jobs, "_spawn", worker)
    ask(host, new=True, files=[str(picture(tmp_path / "a.png", 10))])
    edits = [{"op": "add_clip", "src": "s1", "out": 90, "after": "end"}]
    host.call_tool("reelsmaker_edit", {"rev": ask(host)["rev"], "edits": edits})
    project = jobs.Project(folder_of(host, ask(host)))
    file = jobs.result_path(project, "final", project.load())
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(b"0" * (3 << 20))
    base = jobs.result_path(project, "base", project.load())
    base.write_bytes(b"0")
    jobs._write(base.with_suffix(".json"), {"drawn": []})
    return file, started


@pytest.fixture
def telegram(host, monkeypatch):
    origin = property(lambda self: SessionOrigin("telegram", "5", user_id="1"))
    monkeypatch.setattr(type(host._session), "origin", origin)


def owned(file: Path) -> None:
    (file.parent.parent / "owner").write_text("telegram:1", encoding="utf-8")


def test_a_large_final_is_sent_as_it_is_where_there_is_no_limit(host, finished):
    file, started = finished
    host.call_tool("reelsmaker_make", {"what": "final"})
    answer = ask(host)
    assert started == []
    assert "Send `work.file` with" in answer["next"]


def test_a_large_final_asked_for_in_telegram_gets_a_lighter_copy(host, finished, ours, telegram):
    file, started = finished
    jobs, _ = ours
    owned(file)
    host.call_tool("reelsmaker_make", {"what": "final"})
    assert started == [{"telegram": True}]
    host.call_tool("reelsmaker_make", {"what": "final"})
    assert len(started) == 1, "the copy is here already"
    answer = ask(host)
    assert answer["work"]["file_for_telegram"] == str(jobs.light(file))
    assert "Send `work.file_for_telegram`" in answer["next"]
    assert "the full file lies at `work.file`" in answer["next"]
    assert file.stat().st_size == 3 << 20
