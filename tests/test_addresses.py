"""Addresses: the same phrase in two clips, frames of silent clips, joints, the grid of frames."""

from __future__ import annotations

import pytest
from conftest import word_frames, words

from reelsmaker.ops import EditRefused


def hook(at, text="Три ошибки") -> dict:
    kind = "cta" if at == "end" else "hook"
    return {"op": "add_scene", "type": kind, "at": at, "props": {"text": text}}


def test_phrase_plays_at_the_frames_of_its_words(talk):
    talk.edit(hook(words("c1", 8, 10)))
    assert talk.frames("g1") == (word_frames(8)[0], word_frames(10)[1]) == (84, 117)


def test_same_phrase_in_two_clips_is_two_places(twice):
    # c2 is the phrase w8-w10 alone, 33 frames long; c1 with the whole speech follows it.
    twice.edit(hook(words("c2", 8, 10)), hook(words("c1", 8, 10)))
    assert twice.clips() == ["c2:w8-w10", "c1:w1-w20"]
    assert twice.frames("g1") == (0, 33)
    assert twice.frames("g2") == (33 + 84, 33 + 117)


def test_cutting_one_of_two_same_phrases_leaves_the_scene_of_the_other(twice):
    twice.edit(hook(words("c2", 8, 10)), hook(words("c1", 8, 10)))
    answer = twice.edit({"op": "cut", "clip": "c1", "from": "w8", "to": "w10"})
    assert twice.frames("g1") == (0, 33)
    assert twice.frames("g2") is None
    # The person asked to drop the phrase and still hears it at the start: say so.
    assert [(note["code"], note["ids"]) for note in answer["notes"]] == [
        ("also_in", ["c2"]),
        ("left", ["g2"]),
    ]


def test_clips_fill_the_reel_without_gaps_on_whole_frames(twice):
    twice.edit(
        {"op": "add_clip", "src": "s3", "out": 45, "after": "c2"},
        {"op": "cut", "clip": "c1", "from": "w4", "to": "w6"},
        {"op": "trim", "clip": "c2", "trim": [2, -3]},
    )
    layout = twice.reel.layout()
    edges = [(clip["start"], clip["end"]) for clip in layout["clips"]]
    # c2 lost 5 of 33 frames; the photo has 45; w1-w3 have 33; w7-w20 start at 72 and end at 237.
    assert edges == [(0, 28), (28, 73), (73, 106), (106, 271)]
    assert layout["length"] == 271


def test_caption_over_a_photo_is_addressed_by_frames(talk):
    talk.edit(
        {"op": "add_clip", "src": "s3", "out": 90, "after": "start"},
        hook({"clip": "c2", "frame": 10, "to_frame": 40}),
        hook({"clip": "c2", "frame": 60}),
    )
    assert talk.frames("g1") == (10, 40)
    assert talk.frames("g2") == (60, 90)


def test_frame_address_stays_on_its_picture_when_the_start_is_cut(stock):
    stock.edit(
        {"op": "add_clip", "src": "s2", "in": 20, "out": 120, "after": "end"},
        hook({"clip": "c1", "frame": 70, "to_frame": 100}),
        {"op": "cut", "clip": "c1", "frame": 20, "to_frame": 50},
    )
    # Source frame 70 used to be 50 frames in, now it is 20 frames in.
    assert stock.clips() == ["c1:50-120"]
    assert stock.frames("g1") == (20, 50)


def test_reel_without_any_speech(stock):
    stock.edit(
        {"op": "add_clip", "src": "s3", "out": 60, "after": "end", "move": "push"},
        {"op": "add_clip", "src": "s2", "in": 30, "out": 120, "after": "end", "sound": "off"},
        {"op": "set", "music": {"file": "music/тема.mp3", "level": -22}},
        hook("start"),
        hook("end"),
    )
    layout = stock.reel.layout()
    assert [clip["end"] for clip in layout["clips"]] == [60, 150]
    assert layout["length"] == 150 + 60
    # Two words take 1.2 s to read, with the way in and out less than the 2.5 s of any first title.
    assert stock.frames("g1") == (0, 75)
    assert stock.frames("g2") == (150, 210)


def test_final_card_is_shown_for_two_seconds_after_the_last_frame(talk):
    """It never covers the end of the speech; the reel gets longer by it and shorter without it."""
    answer = talk.edit(hook("end"))
    assert talk.frames("g1") == (237, 237 + 60)
    assert answer["length"] == {"before": 237, "after": 297}
    talk.edit({"op": "cut", "clip": "c1", "from": "w11", "to": "w20"})
    assert talk.frames("g1") == (117, 117 + 60)
    assert talk.reel.length == 177
    talk.edit({"op": "remove_scene", "scene": "g1"})
    assert talk.reel.length == 117


def test_reel_with_nothing_but_the_final_card_is_called_empty(talk):
    talk.edit(hook("end"))
    answer = talk.edit({"op": "cut", "clip": "c1"})
    assert "empty" in [note["code"] for note in answer["notes"]]


def test_insert_is_as_long_as_the_shorter_of_phrase_and_source(talk):
    phrase = words("c1", 8, 10)  # 33 frames from frame 84
    talk.edit(
        {"op": "add_insert", "src": "s3", "in": 0, "out": 20, "at": phrase},
        {"op": "add_insert", "src": "s2", "in": 50, "out": 140, "at": phrase},
    )
    assert talk.frames("i1") == (84, 104)
    assert talk.frames("i2") == (84, 117)


def test_insert_runs_over_a_joint_between_clips(twice):
    joint = [words("c2", 9, 10), words("c1", 1, 2)]
    twice.edit({"op": "add_insert", "src": "s3", "in": 0, "out": 90, "at": joint})
    # w9 starts 12 frames into c2; w2 ends 21 frames into c1, which starts at 33.
    assert twice.frames("i1") == (12, 54)


def test_insert_over_a_joint_stops_at_it_when_other_footage_comes_between(twice):
    joint = [words("c2", 9, 10), words("c1", 1, 2)]
    twice.edit({"op": "add_insert", "src": "s3", "in": 0, "out": 90, "at": joint})
    answer = twice.edit({"op": "add_clip", "src": "s2", "in": 0, "out": 60, "after": "c2"})
    assert twice.frames("i1") == (12, 33)
    assert [note["code"] for note in answer["notes"]] == ["shorter"]


@pytest.mark.parametrize(
    "at",
    [
        words("c9", 1, 2),
        words("c2", 7, 8),
        words("c1", 5, 3),
        words("c1", 5, 99),
        {"clip": "c1", "frame": 10},
        {"clip": "c1", "from": "w1"},
        [words("c2", 8, 9), words("c1", 1, 2)],
        [words("c1", 1, 2), words("c2", 8, 9)],
        [],
        "middle",
        None,
    ],
    ids=[
        "no such clip",
        "word of the other clip",
        "backwards",
        "no such word",
        "frame inside speech",
        "half an address",
        "words skipped before the joint",
        "against the order of the reel",
        "empty",
        "unknown edge",
        "nothing",
    ],
)
def test_scene_with_a_wrong_address_is_refused(twice, at):
    before = twice.content()
    with pytest.raises(EditRefused, match="Nothing was changed"):
        twice.edit(hook(at))
    assert twice.content() == before


def test_cover_is_a_frame_of_a_clip(twice):
    twice.edit({"op": "set", "cover": {"at": {"clip": "c1", "frame": 12}, "text": "Обложка"}})
    assert twice.reel.layout()["cover"] == 33 + 12
    answer = twice.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w3"})
    assert twice.reel.layout()["cover"] is None
    assert twice.reel.data["cover"]["text"] == "Обложка"
    assert ("left", ["cover"]) in [(note["code"], note["ids"]) for note in answer["notes"]]
    twice.undo()
    assert twice.reel.layout()["cover"] == 33 + 12
