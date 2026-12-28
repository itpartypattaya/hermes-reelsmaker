"""How a clip looks after it was added, a zoom over a joint, titles and their fields, music."""

import pytest
from conftest import words

from reelsmaker.framing import on_screen, zoom_at
from reelsmaker.ops import EditRefused
from reelsmaker.project import ENTRANCE, EXIT

ZOOM = {"zoom": [1.0, 1.2], "focus": "face"}


def look(clip: str, **fields) -> dict:
    return {"op": "look", "clip": clip, **fields}


def camera(bench, number: int = 0) -> dict:
    return bench.reel.data["clips"][number].get("camera", {})


def closeness(clip: dict, frame: int) -> float:
    over = clip["camera"].get("over", [clip["in"], clip["out"]])
    return zoom_at({"zoom": clip["camera"]["zoom"], "over": over}, frame)


# --- the look of a finished clip ---


def test_the_look_of_a_clip_is_changed_undone_and_taken_back(talk):
    answer = talk.edit(look("c1", camera=ZOOM, sound="off"))
    clip = talk.reel.data["clips"][0]
    assert (clip["camera"], clip["sound"]) == (ZOOM, "off")
    assert "goes from 1 to 1.2" in answer["changes"][0]["text"]
    talk.undo()
    assert not {"camera", "sound"} & set(talk.reel.data["clips"][0])
    talk.edit(look("c1", camera=ZOOM, sound="off"))
    talk.edit(look("c1", camera=None))
    assert "camera" not in talk.reel.data["clips"][0]
    assert talk.reel.data["clips"][0]["sound"] == "off", "what was not named stays"


@pytest.mark.parametrize(
    "bad",
    [
        look("c1"),
        look("c9", sound="off"),
        look("c1", camera={"zoom": [1, 9]}),
        look("c1", camera={"zoom": [0.5, 1]}),
        look("c1", camera={"zoom": [1, 1.1], "focus": "the dog"}),
        look("c1", camera={"zoom": [1, 1.1], "over": [0, 5]}),
        look("c1", fit="stretch"),
    ],
    ids=str,
)
def test_a_look_that_cannot_be_is_refused(talk, bad):
    before = talk.content()
    with pytest.raises(EditRefused):
        talk.edit(bad)
    assert talk.content() == before


def test_a_photo_has_no_sound_to_switch_on(stock):
    stock.edit({"op": "add_clip", "src": "s3", "out": 60, "after": "end"})
    with pytest.raises(EditRefused, match="photo"):
        stock.edit(look("c1", sound="on"))


# --- a zoom over a joint ---


def test_after_a_cut_the_zoom_goes_on_and_does_not_begin_again(talk):
    talk.edit(look("c1", camera=ZOOM))
    whole = talk.reel.data["clips"][0]
    talk.edit({"op": "cut", "clip": "c1", "from": "w8", "to": "w10"})
    left, right = talk.reel.data["clips"]
    for clip in (left, right):
        for frame in (clip["in"], (clip["in"] + clip["out"]) // 2, clip["out"] - 1):
            assert closeness(clip, frame) == pytest.approx(closeness(whole, frame))
    assert closeness(right, right["in"]) > 1.05


def test_a_second_cut_and_a_shift_by_hand_keep_the_same_zoom(talk):
    talk.edit(look("c1", camera=ZOOM), {"op": "trim", "clip": "c1", "trim": [3, -4]})
    talk.edit({"op": "cut", "clip": "c1", "from": "w5", "to": "w6"})
    talk.edit({"op": "cut", "clip": "c3", "from": "w12", "to": "w12"})
    assert {tuple(clip["camera"]["over"]) for clip in talk.reel.data["clips"]} == {(3, 233)}


def test_a_phrase_brought_back_leaves_no_trace_in_the_camera(talk):
    talk.edit(look("c1", camera=ZOOM))
    before = talk.reel.data["clips"]
    piece = talk.edit({"op": "cut", "clip": "c1", "from": "w8", "to": "w10"})["changes"][0]["piece"]
    talk.edit({"op": "restore", "piece": piece})
    assert talk.reel.data["clips"] == before


def test_a_camera_given_to_a_half_is_its_own(talk):
    talk.edit(look("c1", camera=ZOOM), {"op": "cut", "clip": "c1", "from": "w8", "to": "w10"})
    second = talk.reel.data["clips"][1]["id"]
    talk.edit(look(second, camera={"zoom": [1.0, 1.1]}))
    assert "over" not in camera(talk, 1)
    assert "over" in camera(talk, 0)


def test_a_point_of_the_zoom_stays_in_place_and_the_rest_moves_from_it():
    shown = {"fit": "cover", "size": (1080, 1920), "window": (0, 0, 1080, 1920)}
    shown |= {"aim": [0.5, 0.5], "camera": {"zoom": [1, 1.5], "focus": [0.5, 0.5], "over": [0, 31]}}
    assert on_screen((0.5, 0.5, 0.5, 0.5), shown, 30) == (540, 960, 540, 960)
    assert on_screen((0.25, 0.25, 0.75, 0.75), shown, 30) == pytest.approx((135, 240, 945, 1680))
    assert on_screen((0.25, 0.25, 0.75, 0.75), shown, 0) == pytest.approx((270, 480, 810, 1440))


# --- titles ---


def scene(kind: str, at="start", **props) -> dict:
    return {"op": "add_scene", "type": kind, "at": at, "props": props}


@pytest.mark.parametrize(
    ("bad", "said"),
    [
        (scene("hook"), "missing"),
        (scene("hook", text="  "), "empty"),
        (scene("hook", text="Раз\nдва\nтри\nчетыре"), "3 lines"),
        (scene("hook", text="Три ошибки", color="red"), "color"),
        (scene("hook", text=["Три", "ошибки"]), "text"),
        (scene("hook", text="Три ошибки", place="left"), "place"),
        (scene("title", text="Цена", small="бат"), "small"),
        (scene("cta", text="Приходи"), "end"),
        (scene("hook", "end", text="Приходи"), "end"),
        (scene("cta", "end", text="Приходи", logo="yes"), "logo"),
        (scene("sticker", text="Ура"), "no scene 'sticker'"),
    ],
    ids=str,
)
def test_a_scene_with_wrong_fields_is_refused_in_words(talk, bad, said):
    with pytest.raises(EditRefused, match=said):
        talk.edit(bad)


def test_a_changed_scene_is_checked_as_a_whole(talk):
    talk.edit(scene("hook", text="Три ошибки"))
    with pytest.raises(EditRefused, match="missing"):
        talk.edit({"op": "change_scene", "scene": "g1", "props": {"text": None}})
    with pytest.raises(EditRefused, match="end"):
        talk.edit({"op": "change_scene", "scene": "g1", "at": "end"})


def test_an_old_project_with_an_unknown_scene_still_opens(talk):
    import json

    path = talk.project.folder / "reel.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["scenes"].append({"id": "g1", "type": "sticker", "at": "start", "props": {"size": 3}})
    data["ids"]["g"] = 1
    path.write_text(json.dumps(data), encoding="utf-8")
    assert talk.reel.data["scenes"][0]["type"] == "sticker"
    talk.edit({"op": "remove_scene", "scene": "g1"})
    assert talk.reel.data["scenes"] == []


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("Цена", 2.5), ("Раз два три четыре пять шесть семь", 3.1), ("слово " * 17, 5.0)],
)
def test_a_title_at_the_start_stands_as_long_as_it_takes_to_read(talk, text, seconds):
    talk.edit(scene("hook", text=text.strip()))
    first, last = talk.frames("g1")
    assert (first, last / 30) == (0, pytest.approx(seconds, abs=0.05))
    if seconds < 5:
        assert last - ENTRANCE - EXIT >= 9 * len(text.split())


def test_a_title_at_the_start_does_not_outlast_the_film(stock):
    stock.edit({"op": "add_clip", "src": "s3", "out": 40, "after": "end"}, scene("hook", text="Да"))
    assert stock.frames("g1") == (0, 40)


# --- music ---


@pytest.fixture
def song(talk):
    talk.edit(
        {"op": "add_source", "file": "sources/a.mp3", "sha256": "d" * 64, "kind": "music",
         "frames": 900},
        {"op": "add_source", "file": "sources/b.mp3", "sha256": "e" * 64, "kind": "music",
         "frames": 600},
    )  # fmt: skip
    return talk


def music(bench) -> dict:
    return bench.reel.data["music"]


def test_music_is_named_like_any_other_material_and_moved(song):
    song.edit({"op": "set", "music": {"src": "s4", "level": -18, "skip": 90}})
    assert music(song) == {"file": "sources/a.mp3", "level": -18, "skip": 90}
    song.edit({"op": "set", "music": {"at": 45}}, by="person")
    assert music(song) == {"file": "sources/a.mp3", "level": -18, "skip": 90, "at": 45}
    song.undo()
    assert "at" not in music(song)


def test_another_track_starts_from_its_own_beginning(song):
    song.edit({"op": "set", "music": {"src": "s4", "level": -18, "skip": 800, "at": 30}})
    song.edit({"op": "set", "music": {"src": "s5"}})
    assert music(song) == {"file": "sources/b.mp3", "level": -18, "at": 30}


@pytest.mark.parametrize(
    "bad",
    [
        {"src": "s3"},
        {"src": "s9"},
        {"src": "s4", "skip": 900},
        {"src": "s4", "level": 5},
        {"at": 9},
    ],
    ids=str,
)
def test_music_that_cannot_play_is_refused(song, bad):
    with pytest.raises(EditRefused):
        song.edit({"op": "set", "music": bad})


def test_music_is_not_a_picture(song):
    with pytest.raises(EditRefused, match="music"):
        song.edit({"op": "add_clip", "src": "s4", "in": 0, "out": 30, "after": "end"})
    with pytest.raises(EditRefused, match="music"):
        insert = {"op": "add_insert", "src": "s4", "in": 0, "out": 30, "at": words("c1", 1, 2)}
        song.edit(insert)
