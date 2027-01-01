"""What two reviews of the look found. Every test here failed before its fix."""

import json
import os
import struct
import subprocess
import sys
from types import SimpleNamespace

import pytest
from test_brand import branded, folder, home, tiny_font  # noqa: F401
from test_faces import box, saw, shot

from reelsmaker import brand, checks, faces, fonts, framing, jobs, render
from reelsmaker.ops import EditRefused
from reelsmaker.project import _write

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50"><rect fill="{}"/></svg>'


# --- brands ---


def test_a_brand_called_default_is_refused_in_words(home, folder):  # noqa: F811
    """`brands/default` is the file that names the brand of new reels: a folder there broke all."""
    with pytest.raises(brand.BadBrand, match="default"):
        brand.save(home, "default", {"name": "Default"})
    data = json.loads((folder / "brand.json").read_text(encoding="utf-8"))
    (folder / "brand.json").write_text(json.dumps({**data, "slug": "Default"}), encoding="utf-8")
    came = brand.take_folder(home, folder)
    assert came["brand"] != "default"
    assert brand.default(home) == came["brand"]


def link(at, to) -> None:
    at.unlink(missing_ok=True)
    try:
        at.symlink_to(to)
    except OSError:
        pytest.skip("this account may not make symlinks")


@pytest.mark.parametrize("name", ["rules.md", "brand.json", "assets/Manrope.ttf"])
def test_an_import_does_not_follow_links_out_of_its_folder(home, folder, tmp_path, name):  # noqa: F811
    secret = tmp_path / "secret"
    secret.write_bytes(
        {"rules.md": b"TOKEN=1", "brand.json": b'{"name": "TOKEN=1"}'}.get(name, tiny_font("TOKEN"))
    )
    link(folder / name, secret)
    if name == "brand.json":
        with pytest.raises(brand.BadBrand):
            brand.take_folder(home, folder)
        return
    came = brand.take_folder(home, folder)
    assert "TOKEN" not in came.get("rules_waiting_for_a_yes", "")
    assert not came.get("fonts")
    assert came["left_out"]


@pytest.mark.parametrize(
    "drawn", ["<svg>", "<svg xmlns='x'><rect</svg>", "<html><svg></svg></html>"]
)
def test_a_broken_svg_is_refused_when_it_comes(home, tmp_path, drawn):  # noqa: F811
    """Accepted, it would fail every render of the brand after minutes of work."""
    logo = tmp_path / "logo.svg"
    logo.write_text(drawn)
    with pytest.raises(brand.BadBrand, match="SVG"):
        brand.save(home, "kettle", {"logos": {"on_dark": str(logo)}})


def test_a_font_without_its_drawings_is_refused(home, tmp_path):  # noqa: F811
    bare = tmp_path / "bare.ttf"
    bare.write_bytes(tiny_font("abc").replace(b"glyf", b"none"))
    with pytest.raises(brand.BadBrand, match="font"):
        brand.save(home, "kettle", {"fonts": {"heading": str(bare)}})


def test_a_huge_logo_is_refused_before_it_is_opened(home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(brand, "LARGEST", 100)
    logo = tmp_path / "logo.svg"
    logo.write_text(SVG.format("#000") + " " * 100)
    with pytest.raises(brand.BadBrand, match="larger"):
        brand.save(home, "kettle", {"logos": {"on_dark": str(logo)}})


def test_a_logo_for_light_is_not_put_on_dark(home, branded, tmp_path):  # noqa: F811
    logo = tmp_path / "dark.svg"
    logo.write_text(SVG.format("#000"))
    brand.save(home, "kettle", {"logos": {"on_dark": None, "on_light": str(logo)}})
    look = brand.Look(branded.project, "kettle")
    assert look.logo("#FFFFFF") and not look.logo("#101010")


@pytest.mark.parametrize("fields", [{"fonts": "C:/x.ttf"}, {"logos": ["a.png"]}, {"colors": 5}])
def test_odd_types_are_refused_in_words(home, fields):  # noqa: F811
    with pytest.raises(brand.BadBrand):
        brand.save(home, "kettle", fields)


def test_nobody_agrees_to_rules_they_were_not_shown(home, folder):  # noqa: F811
    (folder / "rules.md").write_text("a " * 14_000 + "THE END", encoding="utf-8")
    came = brand.take_folder(home, folder)
    shown = came["rules_waiting_for_a_yes"]
    assert any("rules.md" in line for line in came["left_out"]), "that it was cut is said"
    brand.accept_rules(home, "kettle")
    kept = (home / "brands" / "kettle" / "rules.md").read_text(encoding="utf-8")
    assert "THE END" not in kept and kept.strip() == shown.strip()
    with pytest.raises(brand.BadBrand, match="long"):  # the rest would not reach the agent
        for number in range(30):
            brand.add_rule(home, "kettle", f"{number} " + "x" * 900)


def test_an_import_once_more_does_not_touch_the_files_in_use(home, folder):  # noqa: F811
    brand.take_folder(home, folder)
    (logo,) = (home / "brands" / "kettle" / "assets").iterdir()
    os.utime(logo, (1, 1))
    brand.take_folder(home, folder)
    assert logo.stat().st_mtime == 1, "a broken off copy would have damaged the brand"


def test_the_whole_job_is_drawn_with_one_look(branded, home, monkeypatch):  # noqa: F811
    """The brand is changed while the reel is being made: nothing of the new one gets into a file
    that is named for the old one."""
    seen = {}

    def slow(job, _, out, kind, base, say, cover):
        brand.save(home, "kettle", {"colors": {"accent": "#FFFFFF"}, "layout": "framed"})
        seen.update(job=job, out=out, base=base)
        out.write_bytes(b"")
        base.write_bytes(b"")
        return {"used": [], "texts": [], "title": None}

    monkeypatch.setattr(render, "render", slow)
    monkeypatch.setattr(jobs.color, "find", lambda *_: None)  # there is no film here
    monkeypatch.setattr(
        render, "job_of", lambda project, reel, look: {"look": look, "stage": {"fonts": {}}}
    )
    look = brand.Look(branded.project, "kettle")
    state = {"rev": branded.reel.rev, "kind": "draft", "options": {}}
    made = jobs._render(branded.project, state, lambda **news: None)
    before = jobs.result_path(branded.project, "draft", branded.reel, look)
    assert seen["out"] == before != jobs.result_path(branded.project, "draft", branded.reel)
    assert seen["job"]["look"].colors["accent"] == "#F4C95D"
    assert seen["base"].with_suffix(".json").exists()
    assert "findings" in made


# --- two people ---


def seldom(bench) -> None:
    """The right one is larger and turned away most of the time."""
    left, right = box(0.2, 0.3, wide=0.08), box(0.8, 0.3, wide=0.12)
    looks = [[left] for _ in range(38)]
    for i in range(0, 38, 3):
        looks[i] = [left, right]
    for i in (3, 9):
        looks[i] = [left]
    saw(bench, "s1", looks, size=(1920, 1080))


def test_the_larger_one_is_somebody_who_is_there(talk):
    seldom(talk)
    shown = shot(talk, talk.reel.data["clips"][0])
    assert shown["who"] == 2
    assert shown["only"] == "left"
    assert shown["aim"][0] < 0.2
    offered = framing.offer(talk.project, talk.reel, "full")  # it failed here, and `read` with it
    assert offered[0]["camera"]["focus"] == "left"


def test_a_person_who_was_asked_for_and_is_hardly_there_is_named(talk):
    seldom(talk)
    talk.edit({"op": "look", "clip": "c1", "camera": {"zoom": [1, 1.1], "focus": "right"}})
    assert shot(talk, talk.reel.data["clips"][0])["only"] == ""
    assert "no_face" in {found["code"] for found in checks.written(talk.project, talk.reel)}


def test_two_faces_one_over_another_are_no_sides(talk):
    saw(talk, "s1", [[box(0.5, 0.2, wide=0.5), box(0.5, 0.7, wide=0.5)]] * 38)
    assert shot(talk, talk.reel.data["clips"][0])["only"] == ""


# --- the cover ---


def test_a_named_cover_with_the_other_one_alone_aims_where_his_place_is(talk):
    two = [box(0.2, 0.3, wide=0.1), box(0.8, 0.3, wide=0.12)]
    looks = [two] * 38
    looks[5] = [two[1]]
    saw(talk, "s1", looks, size=(1920, 1080))
    talk.edit({"op": "look", "clip": "c1", "camera": {"zoom": [1, 1.1], "focus": "left"}})
    placed = framing.still(talk.project, talk.reel, talk.reel.data["clips"][0], 5 * faces.STEP)
    assert placed["aim"][0] < 0.2


def test_a_cover_does_not_show_a_frame_that_was_trimmed_off(talk):
    talk.edit({"op": "set", "cover": {"text": "Чай", "at": {"clip": "c1", "frame": 12}}})
    assert render.cover_moment(talk.project, talk.reel)[1] == 12
    talk.edit({"op": "trim", "clip": "c1", "trim": [20, 0]})
    clip, frame = render.cover_moment(talk.project, talk.reel)
    assert frame >= talk.reel.span(clip)[0] >= 20


@pytest.mark.parametrize("cover", [{"text": "  "}, {"text": "слово " * 60}, {"small": "a\nb"}])
def test_a_title_of_the_cover_is_checked_like_any_other(talk, cover):
    with pytest.raises(EditRefused, match="cover"):
        talk.edit({"op": "set", "cover": cover})


# --- old projects ---


def test_a_scene_of_an_older_version_without_words_is_named_not_drawn(talk, monkeypatch):
    talk.edit({"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "Чай"}})
    reel = talk.reel
    reel.data["scenes"][0]["props"] = {}  # was allowed before the look
    assert not render.stage_of(talk.project, reel).get("scenes")
    with pytest.raises(render.NotYet, match="g1"):
        render.job_of(talk.project, reel)


# --- work that was cut off, and what was found ---


@pytest.fixture
def finished(talk, monkeypatch):
    """A draft whose files are all in place; `begun` says whether a worker is started again."""
    begun: list = []
    monkeypatch.setattr(jobs, "_spawn", lambda project, python, state: begun.append(state))
    monkeypatch.setenv("REELSMAKER_FACE_MODEL", str(talk.project.folder / "none.onnx"))
    reel = talk.reel
    for kind in ("draft", "base"):
        file = jobs.result_path(talk.project, kind, reel)
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(b"")
    note = jobs.result_path(talk.project, "base", reel).with_suffix(".json")
    _write(note, {"drawn": []})
    return SimpleNamespace(bench=talk, begun=begun, note=note)


def test_a_finished_draft_is_not_made_twice(finished):
    assert jobs.start(finished.bench.project, "draft", wait=0)["state"] == "done"
    assert not finished.begun


def test_a_draft_that_nobody_has_checked_is_not_finished(finished):
    """The worker was cut off after the video and before the checks."""
    finished.note.unlink()
    jobs.start(finished.bench.project, "draft", wait=0)
    assert finished.begun


def test_faces_are_looked_for_once_there_is_a_model(finished):
    """The finding said "run setup"; after it the old draft came back with the same finding."""
    (finished.bench.project.folder / "none.onnx").write_bytes(b"")
    jobs.start(finished.bench.project, "draft", wait=0)
    assert finished.begun


def test_faces_measured_later_make_another_reel(finished):
    before = jobs.result_path(finished.bench.project, "draft", finished.bench.reel)
    saw(finished.bench, "s1", [[box(0.5, 0.3)]] * 38)
    assert jobs.result_path(finished.bench.project, "draft", finished.bench.reel) != before


def test_the_findings_follow_the_instruction(finished):
    """The picture is the same, but the price is no longer from nowhere."""
    talk = finished.bench
    talk.edit({"op": "set", "cover": {"text": "Чай за 90 бат"}})
    codes = lambda: {f["code"] for f in jobs.found(talk.project, talk.reel)["findings"]}  # noqa: E731
    note = jobs.result_path(talk.project, "base", talk.reel).with_suffix(".json")
    _write(note, {"drawn": []})
    assert "number" in codes()
    talk.edit({"op": "add_brief", "text": "Чай стоит 90 бат"})
    assert "number" not in codes()


# --- measuring ---


@pytest.fixture
def blind(monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("av")
    monkeypatch.setattr(faces, "Finder", lambda model: SimpleNamespace(look=lambda picture: []))


def fake_ffmpeg(monkeypatch, does: str) -> None:
    real = subprocess.Popen
    script = f"import sys,time;w=sys.stdout.buffer;n={faces.SIDE}*{faces.SIDE}*3;{does}"
    monkeypatch.setattr(
        faces.subprocess,
        "Popen",
        lambda command, **how: real([sys.executable, "-c", script], **how),
    )


def film(monkeypatch, frames=80) -> None:
    from reelsmaker import media

    known = SimpleNamespace(width=640, height=360, frames=frames, moves=frames)
    monkeypatch.setattr(media, "probe", lambda path: known)


@pytest.mark.parametrize(
    "does", ["w.write(bytes(n)*3);w.flush();sys.exit(1)", "w.write(bytes(n)*3);w.flush()"]
)
def test_half_a_measurement_is_not_kept_as_a_whole(blind, monkeypatch, tmp_path, does):
    from reelsmaker import media

    film(monkeypatch)
    fake_ffmpeg(monkeypatch, does)
    with pytest.raises(media.BadFile):
        faces.measure(tmp_path / "a.mp4", False, tmp_path / "m.onnx")


def test_a_whole_measurement_is_taken(blind, monkeypatch, tmp_path):
    film(monkeypatch)
    fake_ffmpeg(monkeypatch, "w.write(bytes(n)*10);w.flush()")
    assert len(faces.measure(tmp_path / "a.mp4", False, tmp_path / "m.onnx")["looks"]) == 10


def test_a_hung_decoder_does_not_hold_the_machine(blind, monkeypatch, tmp_path):
    from reelsmaker import media

    film(monkeypatch)
    monkeypatch.setattr(faces, "HUNG", 2, raising=False)
    fake_ffmpeg(monkeypatch, "w.write(bytes(n));w.flush();time.sleep(25)")
    began = os.times().elapsed
    with pytest.raises(media.BadFile):
        faces.measure(tmp_path / "a.mp4", False, tmp_path / "m.onnx")
    assert os.times().elapsed - began < 15


# --- sound that is not there ---


def test_a_photo_over_the_speech_has_no_sound_to_turn_on(talk):
    place = {"clip": "c1", "from": "w1", "to": "w3"}
    photo = {"op": "add_insert", "src": "s3", "in": 0, "out": 60, "at": place}
    with pytest.raises(EditRefused, match="no sound"):
        talk.edit({**photo, "sound": "on"})
    talk.edit(photo)
    with pytest.raises(EditRefused, match="no sound"):
        talk.edit({"op": "change_insert", "insert": "i1", "sound": "on"})


def silent(monkeypatch, talk) -> None:
    video = SimpleNamespace(sound=False, curve="", matrix="", width=1080, height=1920, moves=900)
    monkeypatch.setattr(render.media, "probe", lambda path: video)
    (talk.project.folder / "sources").mkdir(exist_ok=True)
    for source in talk.reel.data["sources"]:
        (talk.project.folder / source["file"]).write_bytes(b"")


def test_a_film_without_sound_is_no_music(talk, monkeypatch):
    silent(monkeypatch, talk)
    talk.edit({"op": "set", "music": {"src": "s2"}})
    with pytest.raises(render.NotYet, match="no sound"):
        render.job_of(talk.project, talk.reel)


def test_a_sound_that_was_asked_for_and_is_not_there_is_named(talk, monkeypatch):
    silent(monkeypatch, talk)
    place = {"clip": "c1", "from": "w1", "to": "w3"}
    row = {"op": "add_insert", "src": "s2", "in": 0, "out": 60, "at": place, "sound": "on"}
    talk.edit(row)
    assert render.job_of(talk.project, talk.reel)["silent"] == ["i1"]
    talk.edit({"op": "look", "clip": "c1", "sound": "on"})
    assert render.job_of(talk.project, talk.reel)["silent"] == ["c1", "i1"]
    found = checks.drawn(talk.project, talk.reel, [], silent=["c1"])
    assert [each["ids"] for each in found if each["code"] == "no_sound"] == [["c1"]]


def test_a_small_line_of_the_cover_does_not_vanish_without_its_title(talk):
    """The cover came without a word, and the agent believed that the date stood there."""
    with pytest.raises(EditRefused, match="text"):
        talk.edit({"op": "set", "cover": {"small": "12 января"}})
    talk.edit({"op": "set", "cover": {"text": "Открытие", "small": "12 января"}})
    talk.edit({"op": "set", "cover": {"small": "13 января"}})
    talk.edit({"op": "set", "cover": {"text": None}})  # asked for in words, and no riddle back
    talk.edit({"op": "set", "cover": {"at": {"clip": "c1", "frame": 10}}})


# --- checks that no test held ---


def codes(talk) -> dict:
    return {found["code"]: found for found in checks.written(talk.project, talk.reel)}


def test_one_of_us_is_not_a_number_from_nowhere(empty):
    film = {"op": "add_source", "file": "sources/a.mp4", "sha256": "a" * 64, "kind": "video"}
    empty.edit({**film, "frames": 90})
    empty.edit({"op": "add_clip", "src": "s1", "in": 0, "out": 90, "after": "end"})
    empty.edit({"op": "set", "cover": {"text": "One of us"}})
    assert "number" not in codes(empty)
    empty.edit({"op": "set", "cover": {"text": "1 cup"}})
    assert codes(empty)["number"]["what"] == "1"


def test_one_jerked_look_does_not_put_a_text_on_a_face(talk):
    looks = [[box(0.5, 0.3)]] * 38
    looks[6] = [box(0.5, 0.75)]
    saw(talk, "s1", looks)
    text = {"id": "g1", "kind": "title", "from": 20, "to": 110, "box": [100, 1300, 900, 1480]}
    text |= {"text": "Чай", "color": "#000000", "under": "#FFFFFF", "size": 90}
    drawn = lambda: {f["code"] for f in checks.drawn(talk.project, talk.reel, [text])}  # noqa: E731
    assert "on_face" not in drawn()
    looks[7] = looks[6]
    saw(talk, "s1", looks)
    assert "on_face" in drawn()


@pytest.mark.parametrize("group", [(97, 0xFFFFFFFF, 1), (99, 97, 1)])
def test_a_font_with_an_impossible_range_of_letters_is_refused(tmp_path, group):
    """Four thousand million letters would have filled the memory."""
    table = struct.pack(">HHLLL", 12, 0, 28, 0, 1) + struct.pack(">LLL", *group)
    cmap = struct.pack(">HHHHL", 0, 1, 3, 10, 12) + table
    tables = [b"cmap", b"glyf", b"head", b"hhea", b"hmtx", b"maxp"]
    start = 12 + 16 * len(tables)
    rows = b"".join(struct.pack(">4sLLL", tag, 0, start, len(cmap)) for tag in tables)
    file = tmp_path / "a.ttf"
    file.write_bytes(b"\x00\x01\x00\x00" + struct.pack(">4H", len(tables), 0, 0, 0) + rows + cmap)
    with pytest.raises(fonts.BadFont, match="damaged"):
        fonts.letters(file)


@pytest.mark.parametrize(("word", "told"), [("и", False), ("цена", True)])
def test_a_little_word_on_both_sides_of_a_joint_is_no_second_take(empty, word, told):
    said = [(text, i * 0.5, i * 0.5 + 0.4) for i, text in enumerate(["чай", word, "м", word, "да"])]
    film = {"op": "add_source", "file": "sources/a.mp4", "sha256": "a" * 64, "kind": "video"}
    empty.edit({**film, "frames": 150, "transcript": empty.project.write_transcript(said)})
    empty.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w2", "after": "end"})
    empty.edit({"op": "add_clip", "src": "s1", "from": "w4", "to": "w5", "after": "end"})
    assert ("twice" in codes(empty)) is told
