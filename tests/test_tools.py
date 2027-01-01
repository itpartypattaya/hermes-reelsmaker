"""The tools as Hermes calls them. Needs the SDK of Hermes: PYTHONPATH=<folder of hermes-agent>."""

import importlib.util
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("hermes_sdk", reason="the SDK comes with Hermes")
Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")

from hermes_sdk import ToolError  # noqa: E402
from hermes_sdk.testing import FakeServices, TestHost  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def plugin():
    """Loaded the way Hermes does it: a package under a name of its own."""
    spec = importlib.util.spec_from_file_location(
        "reel_plugin", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["reel_plugin"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def host(plugin):
    with TestHost(plugin.plugin, services=FakeServices(session_id="chat")) as running:
        yield running


@pytest.fixture
def photo(tmp_path):
    Image.new("RGB", (300, 400), "#305090").save(tmp_path / "Вывеска 1.jpg")
    return str(tmp_path / "Вывеска 1.jpg")


def test_a_photo_and_an_instruction_become_a_reel(host, photo):
    text = "Фото вывески первым, 3 секунды"
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo], "instruction": text})
    assert [(s["number"], s["id"], s["kind"]) for s in opened["sources"]] == [(1, "s1", "photo")]
    assert opened["instruction"] == text
    edits = [{"op": "add_clip", "src": "s1", "out": 90, "after": "end"}]
    done = host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": edits})
    assert done["length_seconds"] == {"before": 0, "after": 3}
    read = host.call_tool("reelsmaker_read", {})
    assert read["parts_of_instruction_without_task"] == [text]
    assert [row["seconds"] for row in read["phrases"]] == [3]
    assert "what=draft" in host.call_tool("reelsmaker_open", {})["next"]


def test_the_next_step_is_told_whole(host, photo):
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    assert "reelsmaker_edit, then reelsmaker_make what=draft." in opened["next"]


def test_one_bad_file_does_not_stop_the_others(host, photo, tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [str(broken), photo]})
    assert [source["id"] for source in opened["sources"]] == ["s1"]
    assert "broken.mp4" in opened["refused_files"][0]


def test_a_file_that_could_not_be_read_for_faces_is_not_one_that_waits(host, photo):
    """ "Not looked for yet" would send the agent to look for them again and again."""
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    assert opened["sources"][0]["faces"] == "not looked for yet"
    (folder,) = (Path(host.services.data_dir) / "projects").glob("r-*")
    reel = json.loads((folder / "reel.json").read_text(encoding="utf-8"))
    note = {"sha256": reel["sources"][0]["sha256"], "failed": "it cannot be read to its end"}
    (folder / "analysis").mkdir(exist_ok=True)
    (folder / "analysis" / "s1-faces.json").write_text(json.dumps(note), encoding="utf-8")
    assert "cannot be read" in host.call_tool("reelsmaker_open", {})["sources"][0]["faces"]


def test_a_colour_that_could_not_be_measured_is_not_promised_for_the_next_draft(host, photo):
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    edits = [{"op": "add_clip", "src": "s1", "out": 90, "after": "end"}]
    edits.append({"op": "set", "color": {"auto": True}})
    host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": edits})
    said = lambda: host.call_tool("reelsmaker_read", {})["phrases"][0]["auto_color"]  # noqa: E731
    assert said() == "measured with the next draft"
    (folder,) = (Path(host.services.data_dir) / "projects").glob("r-*")
    reel = json.loads((folder / "reel.json").read_text(encoding="utf-8"))
    note = {"sha256": reel["sources"][0]["sha256"], "failed": "it cannot be read to its end"}
    (folder / "analysis").mkdir(exist_ok=True)
    (folder / "analysis" / "s1-color.json").write_text(json.dumps(note), encoding="utf-8")
    assert said() == "could not be measured"


def test_music_is_named_by_its_number_and_never_by_a_path(host, photo):
    """A path in the folder of the reel may be a link to somewhere else, and nobody has asked
    Hermes whether that may be read."""
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    edits = [{"op": "set", "music": {"file": "inbox/song.mp3"}}]
    answer = host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": edits})
    assert "src" in answer.message


def test_an_outdated_edit_is_refused_in_words(host, photo):
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    edits = [{"op": "add_clip", "src": "s1", "out": 90, "after": "end"}]
    host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": edits})
    other = [{"op": "set", "style": "none"}]
    answer = host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": other})
    assert isinstance(answer, ToolError)
    assert "Read the project again" in answer.message


def test_an_edit_the_person_has_undone_is_not_reported_as_made(host, photo):
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [str(photo)]})
    clip = {"op": "add_clip", "src": "s1", "out": 90, "after": "end"}
    asked = {"project": opened["project"], "rev": opened["rev"], "edits": [clip]}
    made = host.call_tool("reelsmaker_edit", asked)
    undo = {"rev": made["rev"], "edits": [{"op": "undo"}]}
    last = host.call_tool("reelsmaker_edit", {**asked, **undo})
    again = host.call_tool("reelsmaker_edit", asked)
    assert f"undone in revision {last['rev']}" in again["not_there_now"]


def test_titles_a_card_and_a_cover_are_made_and_seen_by_the_agent(host, photo):
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    edits = [
        {"op": "add_clip", "src": "s1", "out": 150, "after": "end"},
        {"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "Всего 90 бат"}},
        {"op": "add_scene", "type": "cta", "at": "end", "props": {"text": "Заходите"}},
        {"op": "set", "layout": "framed", "cover": {"text": "Чай"}},
    ]
    done = host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": edits})
    assert done["length_seconds"]["after"] == 7
    read = host.call_tool("reelsmaker_read", {})
    assert [(scene["type"], scene["at"]) for scene in read["scenes"]] == [
        ("hook", "0:00.0"),
        ("cta", "0:05.0"),
    ]
    assert (read["layout"], read["cover"]) == ("framed", {"text": "Чай"})
    assert [found["code"] for found in read["findings"]] == ["number"], "nobody has said 90"


def test_a_brand_is_given_once_and_new_reels_have_it(host, photo, tmp_path):
    fields = {"name": "Kettle & Fern", "colors": {"primary": "#1F6F5C"}, "contacts": ["90 бат"]}
    asked = {"what": "save", "brand_name": "kettle", "fields": fields}
    assert host.call_tool("reelsmaker_brand", asked)["default"] is True
    host.call_tool("reelsmaker_brand", {"what": "rule", "rule": "Без восклицаний"})
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    assert opened["brand"] == "kettle"
    read = host.call_tool("reelsmaker_read", {})
    assert read["brand"]["rules"] == "- Без восклицаний\n"
    shown = host.call_tool("reelsmaker_brand", {})
    assert (shown["brand"], shown["brands"]) == ("kettle", ["kettle"])


def test_the_files_of_a_brand_are_read_only_where_hermes_allows(host, photo, tmp_path):
    for asked in (
        {"what": "import", "folder": "brands/mine"},
        {"what": "save", "brand_name": "a", "fields": {"logos": {"on_dark": "logo.png"}}},
    ):
        assert "absolute" in host.call_tool("reelsmaker_brand", asked).message
    logo = {"logos": {"on_dark": photo}}
    made = host.call_tool(
        "reelsmaker_brand", {"what": "save", "brand_name": "kettle", "fields": logo}
    )
    assert made["logos"]["on_dark"].startswith("assets/")


def test_music_is_a_material_with_a_number(host, tmp_path):
    from films import ffmpeg

    ffmpeg("-f", "lavfi", "-i", "sine=duration=2", tmp_path / "song.mp3")
    song = str(tmp_path / "song.mp3")
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [song]})
    assert (opened["sources"][0]["kind"], opened["sources"][0]["id"]) == ("music", "s1")


def test_the_sheet_is_a_picture_in_the_project(host, photo):
    host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    file = Path(host.call_tool("reelsmaker_look", {})["file"])
    assert Image.open(file).format == "JPEG"


def test_nobody_sees_the_reels_of_another_person(plugin, photo):
    from hermes_sdk.services import SessionOrigin

    with TestHost(plugin.plugin, services=FakeServices(session_id="chat")) as host:
        who = {"id": "1"}
        origin = lambda self: SessionOrigin("telegram", "5", user_id=who["id"])  # noqa: E731
        service = type(host._session)
        before = service.origin
        service.origin = property(origin)
        try:
            mine = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})["project"]
            who["id"] = "2"
            for name in ("reelsmaker_open", "reelsmaker_read", "reelsmaker_look"):
                answer = host.call_tool(name, {"project": mine})
                assert isinstance(answer, ToolError), name
            assert "no reels yet" in host.call_tool("reelsmaker_open", {}).message
            who["id"] = "1"
            assert host.call_tool("reelsmaker_open", {})["project"] == mine
        finally:
            service.origin = before


def test_the_reel_remembers_the_chat_of_the_desktop_it_is_talked_about_in(
    plugin, photo, monkeypatch
):
    """The Studio sends there what the person writes in it. A chat of a messenger is not there."""
    from hermes_sdk.services import SessionOrigin

    with TestHost(plugin.plugin, services=FakeServices(session_id="first")) as host:
        service = type(host._session)
        opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
        chat = Path(opened["inbox"]).parent / "chat"
        assert chat.read_text(encoding="utf-8") == "first"
        host._session = replace(host._session, session_id="second")
        edits = [{"op": "add_clip", "src": "s1", "out": 90, "after": "end"}]
        host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": edits})
        assert chat.read_text(encoding="utf-8") == "second"

        for name, asked in (("reelsmaker_read", {}), ("reelsmaker_look", {"what": "sheet"})):
            host._session = replace(host._session, session_id=name)
            host.call_tool(name, asked)
            assert chat.read_text(encoding="utf-8") == name
        monkeypatch.setattr(service, "in_delegated_child", lambda self, **_: True)
        host._session = replace(host._session, session_id="helper")
        host.call_tool("reelsmaker_open", {"project": opened["project"]})
        assert chat.read_text(encoding="utf-8") == "reelsmaker_look"
        monkeypatch.undo()

        host._session = replace(host._session, session_id="messenger")
        before = service.origin
        service.origin = property(lambda self: SessionOrigin("telegram", "5", user_id="1"))
        try:
            mine = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
        finally:
            service.origin = before
        assert mine["project"] != opened["project"]
        assert not (Path(mine["inbox"]).parent / "chat").exists()


def test_the_agent_does_not_speak_for_the_person(host, photo):
    text = "Вывеска первой"
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo], "instruction": text})
    point = {"op": "add_task", "quote": text, "check": "look", "state": "done"}
    asked = {"rev": opened["rev"], "edits": [{**point, "agreed": True}]}
    assert isinstance(host.call_tool("reelsmaker_edit", asked), ToolError)
    assert not isinstance(host.call_tool("reelsmaker_edit", {**asked, "edits": [point]}), ToolError)


def test_removing_a_reel_leaves_the_files_of_the_person(host, photo):
    project = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})["project"]
    assert isinstance(host.call_tool("reelsmaker_open", {"remove": True}), ToolError)
    host.call_tool("reelsmaker_open", {"project": project, "remove": True})
    assert Path(photo).exists()
    assert isinstance(host.call_tool("reelsmaker_open", {"project": project}), ToolError)


@pytest.mark.parametrize("name", ["..", "../secrets", "r-7f3a/..", "."])
def test_a_project_name_is_never_a_path(host, photo, name):
    """The named folders exist and look like projects, and still nothing opens or removes them."""
    import shutil

    mine = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})["project"]
    root = Path(host.services.data_dir) / "projects"
    for place in (root.parent, root.parent / "secrets", root, root / "r-7f3a"):
        shutil.copytree(root / mine, place, dirs_exist_ok=True)
    for asked in ({"project": name}, {"project": name, "remove": True}):
        assert isinstance(host.call_tool("reelsmaker_open", asked), ToolError)
    assert (root / mine / "reel.json").exists()
    assert (root.parent / "secrets" / "reel.json").exists()


def test_a_reel_is_removed_while_its_watcher_still_looks(host, photo):
    from reel_plugin.reelsmaker import jobs

    project = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})["project"]
    root = Path(host.services.data_dir) / "projects"
    import threading
    import time

    ready = threading.Event()

    def watcher():
        with jobs.hold(root / project / "jobs" / "watch.lock"):
            ready.set()
            time.sleep(1)

    thread = threading.Thread(target=watcher)
    thread.start()
    ready.wait()
    host.call_tool("reelsmaker_open", {"project": project, "remove": True})
    thread.join()
    assert list(root.glob("*r-*")) == []


def test_doctor_names_everything_a_reel_needs(host):
    said = str(host.run_command("reelsmaker"))
    for need in ("System", "ffmpeg", "Chromium", "peech", "ace model", "Free disk"):
        assert need in said


def test_hermes_finds_the_tools_by_what_a_person_asks_for(plugin):
    """Hermes shows tools of plugins to the model only when a search by words finds them."""
    for tool in ("open", "edit", "make"):
        said = getattr(plugin, f"reelsmaker_{tool}").__doc__
        assert "vertical video" in said, tool


def test_a_decoder_that_crashes_does_not_take_hermes_with_it(host, photo, monkeypatch, plugin):
    """The process that opens files ends in the middle, as a native crash does."""
    from reel_plugin.reelsmaker import jobs

    host.call_tool("reelsmaker_open", {"new": True})
    real = jobs.subprocess.run

    def crash(command, **options):
        return real([command[0], "-c", "import os; os._exit(139)"], **options)

    monkeypatch.setattr(jobs.subprocess, "run", crash)
    opened = host.call_tool("reelsmaker_open", {"files": [photo]})
    assert opened["sources"] == []
    assert "broke" in opened["refused_files"][0]


def test_the_media_libraries_may_live_in_another_python(plugin, photo, tmp_path):
    named = {"python": str(tmp_path / "no-such-python")}
    with TestHost(plugin.plugin, services=FakeServices(settings=named)) as host:
        opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
        assert "did not start" in opened["refused_files"][0]


def test_files_wait_for_the_libraries_and_nobody_sends_them_again(plugin, photo, monkeypatch):
    from reel_plugin.reelsmaker import environment

    with TestHost(plugin.plugin, services=FakeServices(session_id="chat")) as host:
        monkeypatch.setattr(environment, "NEEDED", ("no_such_module",))
        asked = {"new": True, "files": [photo], "instruction": "Фото первым"}
        opened = host.call_tool("reelsmaker_open", asked)
        assert opened["sources"] == []
        assert "Ask the person" in opened["next"]
        assert isinstance(host.call_tool("reelsmaker_make", {"what": "prepare"}), ToolError)
        monkeypatch.undo()  # the setup is done, and it is another day
        later = host.call_tool("reelsmaker_open", {})
        assert later["instruction"] == "Фото первым"
        assert "files=files_waiting" in later["next"]
        taken = host.call_tool("reelsmaker_open", {"files": later["files_waiting"]})
        assert [source["kind"] for source in taken["sources"]] == ["photo"]
        assert "files_waiting" not in host.call_tool("reelsmaker_open", {})


@pytest.fixture
def without_libraries(plugin, monkeypatch):
    from reel_plugin.reelsmaker import environment

    def switch(on: bool):
        monkeypatch.setattr(environment, "NEEDED", ("no_such_module",) if on else ("json",))

    switch(True)
    return switch


def pictures(folder, *names):
    out = []
    for i, name in enumerate(names):
        Image.new("RGB", (30, 40), (i * 90, 80, 80)).save(folder / f"{name}.png")
        out.append(str(folder / f"{name}.png"))
    return out


def test_files_sent_one_by_one_all_wait_in_their_order(host, tmp_path, without_libraries):
    """A messenger brings them in separate messages, and one of them twice."""
    a, b, c = pictures(tmp_path, "a", "b", "c")
    host.call_tool("reelsmaker_open", {"new": True, "files": [b]})
    host.call_tool("reelsmaker_open", {"files": [a, b]})
    assert host.call_tool("reelsmaker_open", {"files": [c]})["files_waiting"] == [b, a, c]


def test_a_new_file_does_not_make_the_others_forgotten(host, tmp_path, without_libraries):
    a, b, c = pictures(tmp_path, "a", "b", "c")
    host.call_tool("reelsmaker_open", {"new": True, "files": [a, b]})
    without_libraries(False)
    answer = host.call_tool("reelsmaker_open", {"files": [c]})
    assert len(answer["taken"]) == 1
    assert answer["files_waiting"] == [a, b]
    Path(a).write_bytes(b"spoilt")  # refused is an answer too: it does not wait for ever
    answer = host.call_tool("reelsmaker_open", {"files": answer["files_waiting"]})
    assert len(answer["taken"]) == len(answer["refused_files"]) == 1
    assert "files_waiting" not in answer


def test_names_are_told_when_the_speech_is_read_and_when_it_is_cut(host, plugin, photo):
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    root = Path(host.services.data_dir) / "projects"
    project = plugin.Project.open(root, opened["project"])
    words = [("Наш", 0, 0.3), ("ютуб.", 0.4, 0.7), ("Нужен", 0.8, 0.9), ("зум.", 1, 1.3)]
    words += [("Возьми", 1.4, 1.6), ("зум", 1.7, 1.9)]
    file = {"file": "sources/s9.mp4", "sha256": "9" * 64, "kind": "video", "frames": 60}
    add = {"op": "add_source", **file, "transcript": project.write_transcript(words)}
    rev = plugin.edit_now(project, "agent", [add, {"op": "set", "lang": "ru"}])["rev"]
    read = host.call_tool("reelsmaker_read", {"source": "s2"})
    assert read["names"] == [{"words": ["w2"], "heard": "ютуб.", "written": "YouTube."}]
    places = [{"words": ["w4"], "heard": "зум."}, {"words": ["w6"], "heard": "зум"}]
    assert read["names_to_ask"] == [{"name": "Zoom", "places": places}], "one question, not two"
    answer = {"op": "set", "meant": {"Zoom": True}}
    asked = {"rev": rev, "edits": [answer], "project": opened["project"]}
    made = host.call_tool("reelsmaker_edit", asked)
    assert made["unchanged"] is False, str(made)
    read = host.call_tool("reelsmaker_read", {"source": "s2"})
    assert "names_to_ask" not in read
    assert [row["written"] for row in read["names"]] == ["YouTube.", "Zoom.", "Zoom"]
    rev = made["rev"]
    assert "heard_otherwise" not in read
    note = {"sha256": "9" * 64, "words": 4, "unsure": [["w1", 0.3]], "other": [["w1", 1, "Ваш"]]}
    folder = project.folder / "analysis"
    folder.mkdir(exist_ok=True)
    (folder / "s2.json").write_text(json.dumps(note), encoding="utf-8")
    read = host.call_tool("reelsmaker_read", {"source": "s2"})
    assert read["heard_otherwise"] == [{"words": ["w1"], "heard": "Наш", "other": "Ваш"}]
    clip = {"op": "add_clip", "src": "s2", "from": "w1", "to": "w4", "after": "end"}
    answer = host.call_tool("reelsmaker_edit", {"rev": rev, "edits": [clip]})
    assert any("“ютуб.” → “YouTube.”" in note["text"] for note in answer["notes"])


def test_a_font_comes_only_by_its_name_after_a_yes(host, photo, plugin, monkeypatch):
    """The setup of the libraries is another question, and another yes."""
    from reel_plugin.reelsmaker import jobs, noto

    started = []

    def start(project, kind, python="", **options):
        started.append((kind, options))
        return {}

    monkeypatch.setattr(jobs, "start", start)
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    clip = {"op": "add_clip", "src": "s1", "out": 90, "after": "end"}
    cover = {"op": "set", "cover": {"text": "水壶"}}
    host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": [clip, cover]})
    made = host.call_tool("reelsmaker_make", {"what": "draft"})
    offer = next(each for each in made["findings"] if each["code"] == "other_writing")
    assert "what=setup font=noto-sans-sc" in offer["text"]
    host.call_tool("reelsmaker_make", {"what": "setup"})
    assert [kind for kind, _ in started] == ["draft", "setup"]
    assert "font" not in started[1][1]
    host.call_tool("reelsmaker_make", {"what": "setup", "font": "noto-sans-sc"})
    assert started[2] == ("font", {"font": "noto-sans-sc"})
    for wrong in ({"what": "setup", "font": "../x"}, {"what": "draft", "font": "noto-sans-sc"}):
        assert isinstance(host.call_tool("reelsmaker_make", wrong), ToolError)
    assert len(started) == 3
    assert not noto.folder(Path(host.services.data_dir)).exists()


def test_a_file_for_a_reel_that_is_not_named_is_not_put_into_the_last_one(host, photo):
    """An instruction cannot be taken back: undo leaves it alone."""
    bikes = host.call_tool("reelsmaker_open", {"new": True, "instruction": "Про велосипеды"})
    tea = host.call_tool("reelsmaker_open", {"new": True, "instruction": "Про чай"})
    for given in ({"files": [photo]}, {"instruction": "Добавь фото"}, {"from_inbox": True}):
        answer = host.call_tool("reelsmaker_open", given)
        assert isinstance(answer, ToolError) and bikes["project"] in answer.message, given
    now = host.call_tool("reelsmaker_open", {"project": tea["project"]})
    assert (now["sources"], now["instruction"]) == ([], "Про чай")
    assert host.call_tool("reelsmaker_open", {})["project"] == tea["project"], "a look is free"
    named = {"project": bikes["project"], "files": [photo]}
    assert host.call_tool("reelsmaker_open", named)["taken"] == ["s1"]


def test_a_setup_that_failed_is_told_though_files_wait(host, photo, monkeypatch):
    """The answer was the same question once more, and nobody heard why it had not worked."""
    from reel_plugin.reelsmaker import environment, jobs

    monkeypatch.setattr(environment, "NEEDED", ("no_such_module",))
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    project = Path(host.services.data_dir) / "projects" / opened["project"]
    state = {"kind": "setup", "state": "failed", "error": "No route to pypi.org", "launch": "x"}
    state |= {"rev": opened["rev"], "options": {}, "code": "error"}
    jobs._write(project / "jobs" / "state.json", state)
    answer = host.call_tool("reelsmaker_open", {})
    assert answer["work"]["error"] == "No route to pypi.org"
    told, asked = answer["next"].index("what failed"), answer["next"].index("Ask the person")
    assert told < asked


def test_what_is_wrong_now_is_what_the_next_step_speaks_of(host, photo, plugin, monkeypatch):
    """The instruction came after the draft, and the draft was sent without a word about it."""
    opened = host.call_tool("reelsmaker_open", {"new": True, "files": [photo]})
    edits = [
        {"op": "add_clip", "src": "s1", "out": 150, "after": "end"},
        {"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "Всего 90 бат"}},
    ]
    rev = host.call_tool("reelsmaker_edit", {"rev": opened["rev"], "edits": edits})["rev"]
    (folder,) = (Path(host.services.data_dir) / "projects").glob("r-*")
    (folder / "jobs").mkdir(exist_ok=True)
    state = {"kind": "draft", "state": "done", "rev": rev, "options": {}, "percent": 100}
    state |= {"at": time.time(), "file": str(folder / "draft.mp4"), "findings": []}
    (folder / "jobs" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(plugin.jobs, "is_current", lambda *_: True)
    answer = host.call_tool("reelsmaker_open", {})
    assert [found["code"] for found in answer["work"]["findings"]] == ["number"]
    assert "work.findings" in answer["next"]
