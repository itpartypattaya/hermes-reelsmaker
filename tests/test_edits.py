"""Cutting, restoring, moving, trimming, captions, scenes, undo: what the person asks for."""

from __future__ import annotations

import random

import pytest
from conftest import word_frames, words

from reelsmaker.ops import EditRefused


def scene(at, text="Список") -> dict:
    return {"op": "add_scene", "type": "hook", "at": at, "props": {"text": text}}


def cut(clip: str, first: int, last: int, **more) -> dict:
    return {"op": "cut", "clip": clip, "from": f"w{first}", "to": f"w{last}", **more}


def codes(answer: dict) -> list[tuple[str, list[str]]]:
    return [(note["code"], note["ids"]) for note in answer["notes"]]


# --- cutting ---


def test_words_cut_from_the_middle_divide_the_clip(talk):
    answer = talk.edit(cut("c1", 8, 10, why="retake"))
    assert talk.clips() == ["c1:w1-w7", "c3:w11-w20"]
    left, right = talk.reel.data["clips"]
    # Kept words are whole; the silence around the cut words is gone with them.
    assert (left["in"], left["out"]) == (0, word_frames(7)[1])
    assert (right["in"], right["out"]) == (word_frames(11)[0], word_frames(20)[1])
    piece = talk.reel.data["dropped"][0]
    assert (piece["from"], piece["to"], piece["why"]) == ("w8", "w10", "retake")
    assert answer["changes"][0]["text"] == "Cut “Первая ошибка цена”"
    assert answer["length"] == {"before": 237, "after": 81 + 117}


@pytest.mark.parametrize(
    ("first", "last", "left"),
    [(1, 4, ["c1:w5-w20"]), (18, 20, ["c1:w1-w17"]), (1, 20, [])],
    ids=["start", "end", "everything"],
)
def test_words_cut_from_an_edge_do_not_divide_the_clip(talk, first, last, left):
    talk.edit(cut("c1", first, last))
    assert talk.clips() == left


def test_reel_cut_to_nothing_is_said_aloud(talk):
    assert ("empty", []) in codes(talk.edit({"op": "cut", "clip": "c1"}))
    assert talk.reel.length == 0


def test_silent_video_is_cut_by_frames(stock):
    stock.edit({"op": "add_clip", "src": "s2", "in": 0, "out": 150, "after": "end"})
    stock.edit({"op": "cut", "clip": "c1", "frame": 40, "to_frame": 100})
    assert stock.clips() == ["c1:0-40", "c3:100-150"]


def test_edges_moved_by_hand_survive_a_cut_in_the_middle(talk):
    talk.edit({"op": "trim", "clip": "c1", "trim": [2, -3]}, cut("c1", 8, 10))
    left, right = talk.reel.data["clips"]
    assert (left["trim"], right["trim"]) == ([2, 0], [0, -3])
    assert talk.reel.length == 237 - 5 - (120 - 81)


def test_words_that_overlap_in_time_can_be_cut(empty):
    # The recogniser lets w1 run into w3 over an instant word between them.
    name = empty.project.write_transcript([("раз", 0, 1.2), ("э", 0.9, 0.9), ("два", 1.0, 2.0)])
    empty.edit(
        {
            "op": "add_source",
            "file": "sources/s1.mp4",
            "sha256": "a" * 64,
            "kind": "video",
            "frames": 60,
            "transcript": name,
        },
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"},
        cut("c1", 2, 2),
    )
    left, right = empty.reel.data["clips"]
    assert (left["in"], left["out"], right["in"], right["out"]) == (0, 33, 33, 60)


# --- scenes on a cut place ---


def test_scene_leaves_with_its_phrase_and_returns_with_undo(talk):
    talk.edit(scene(words("c1", 8, 10)))
    before = talk.content()
    answer = talk.edit(cut("c1", 8, 10))
    assert talk.frames("g1") is None
    assert codes(answer) == [("left", ["g1"])]
    assert "“Список”" in answer["notes"][0]["text"]
    assert "undone" in answer["notes"][0]["text"]
    assert ("returned", ["g1"]) in codes(talk.undo())
    assert talk.content() == before


def test_scene_returns_when_its_phrase_is_restored_many_edits_later(talk):
    talk.edit(scene(words("c1", 8, 10)))
    piece = talk.edit(cut("c1", 8, 10))["changes"][0]["piece"]
    talk.edit({"op": "set", "brand": "school"})
    talk.edit(cut("c1", 1, 2))
    answer = talk.edit({"op": "restore", "piece": piece})
    assert codes(answer) == [("returned", ["g1"])]
    # Two words of 12 frames each are gone from the start.
    assert talk.frames("g1") == (84 - 24, 117 - 24)


def test_scene_shrinks_to_what_is_left_of_its_phrase(talk):
    talk.edit(scene(words("c1", 6, 9)))
    assert codes(talk.edit(cut("c1", 8, 10))) == [("shorter", ["g1"])]
    assert talk.frames("g1") == (word_frames(6)[0], word_frames(7)[1])


def test_insert_shrinks_around_a_cut_inside_its_phrase(talk):
    at = words("c1", 6, 12)
    talk.edit({"op": "add_insert", "src": "s2", "in": 0, "out": 150, "at": at})
    assert talk.frames("i1") == (60, 141)
    assert codes(talk.edit(cut("c1", 8, 10))) == [("shorter", ["i1"])]
    # w6-w7 up to the joint at 81, then w11-w12: 21 frames.
    assert talk.frames("i1") == (60, 81 + 21)
    talk.edit({"op": "restore", "piece": "c2"})
    assert talk.frames("i1") == (60, 141)


def test_scene_does_not_follow_half_of_its_phrase_over_foreign_words(talk):
    talk.edit(scene(words("c1", 6, 12)), cut("c1", 8, 10))
    answer = talk.edit({"op": "move", "clip": "c3", "after": "start"})
    # Now: w11-w20, then w1-w7. The scene keeps the first half of its phrase only.
    assert talk.clips() == ["c3:w11-w20", "c1:w1-w7"]
    assert talk.frames("g1") == (117 + 60, 117 + 81)
    assert codes(answer) == [("shorter", ["g1"])]


def test_scene_hidden_by_a_manual_shift_is_said_to_leave(talk):
    talk.edit(scene(words("c1", 20, 20)))
    answer = talk.edit({"op": "trim", "clip": "c1", "trim": [0, -9]})
    assert talk.frames("g1") is None
    assert ("left", ["g1"]) in codes(answer)


# --- restoring ---


@pytest.mark.parametrize(("first", "last"), [(8, 10), (1, 3), (18, 20), (1, 20)])
def test_restoring_brings_back_exactly_what_was_cut(talk, first, last):
    talk.edit(
        scene(words("c1", 2, 19)),
        {"op": "caption", "clip": "c1", "words": ["w9"], "text": "ОШИБКА"},
        {"op": "trim", "clip": "c1", "trim": [1, -2]},
        {"op": "set", "cover": {"at": {"clip": "c1", "frame": 100}}},
    )
    before = talk.content()
    piece = talk.edit(cut("c1", first, last))["changes"][0]["piece"]
    talk.edit({"op": "restore", "piece": piece})
    assert talk.content() == before


def test_pieces_cut_in_a_row_return_in_any_order(talk):
    before = talk.content()
    pieces = [
        talk.edit(cut("c1", first, last))["changes"][0]["piece"]
        for first, last in [(9, 10), (7, 8), (5, 6)]
    ]
    for order in ([0, 1, 2], [2, 1, 0], [1, 0, 2], [1, 2, 0]):
        rev = talk.reel.rev
        for i in order:
            talk.edit({"op": "restore", "piece": pieces[i]})
        assert talk.content() == before, order
        talk.undo(to=rev)


def test_part_of_a_cut_piece_can_be_restored(talk):
    piece = talk.edit(cut("c1", 8, 13))["changes"][0]["piece"]
    talk.edit({"op": "restore", "piece": piece, "from": "w11", "to": "w13"})
    assert talk.clips() == ["c1:w1-w7", "c3:w11-w20"]
    assert [(p["from"], p["to"]) for p in talk.reel.data["dropped"]] == [("w8", "w10")]


def test_cut_piece_belongs_to_the_clip_it_was_cut_from(twice):
    """The phrase is said in c2 and in c1; what was cut from c1 never returns into c2."""
    piece = twice.edit(cut("c1", 9, 9))["changes"][0]["piece"]
    twice.edit({"op": "move", "clip": "c2", "after": "end"})
    twice.edit({"op": "restore", "piece": piece})
    assert twice.clips() == ["c1:w1-w20", "c2:w8-w10"]


def test_cut_edge_travels_with_the_clip(twice):
    piece = twice.edit(cut("c1", 1, 7))["changes"][0]["piece"]
    twice.edit({"op": "move", "clip": "c1", "after": "start"})
    twice.edit({"op": "restore", "piece": piece})
    assert twice.clips() == ["c1:w1-w20", "c2:w8-w10"]


def test_whole_clip_returns_with_its_look(talk):
    talk.edit({"op": "add_clip", "src": "s3", "out": 60, "after": "start", "fit": "contain"})
    before = talk.content()
    talk.edit({"op": "cut", "clip": "c2"})
    assert talk.clips() == ["c1:w1-w20"]
    talk.edit({"op": "restore", "piece": "c2"})
    assert talk.content() == before


# --- moving and trimming ---


def test_moved_clip_takes_its_scenes_along(twice):
    twice.edit({"op": "add_clip", "src": "s3", "out": 45, "after": "end"})
    twice.edit(scene(words("c1", 1, 2)), scene({"clip": "c3", "frame": 5, "to_frame": 25}))
    answer = twice.edit({"op": "move", "clip": "c3", "after": "start"})
    assert [clip.split(":")[0] for clip in twice.clips()] == ["c3", "c2", "c1"]
    assert twice.frames("g2") == (5, 25)
    assert twice.frames("g1") == (45 + 33, 45 + 33 + 21)
    assert answer["notes"] == []
    twice.edit({"op": "move", "clip": "c3", "after": "c2"})
    assert [clip.split(":")[0] for clip in twice.clips()] == ["c2", "c3", "c1"]


def test_manual_shift_is_kept_apart_from_the_computed_edges(talk):
    answer = talk.edit({"op": "trim", "clip": "c1", "trim": [3, -4]})
    clip = talk.reel.data["clips"][0]
    assert (clip["in"], clip["out"], clip["trim"]) == (0, 237, [3, -4])
    assert talk.reel.length == 230
    assert codes(answer) == [("word_clipped", ["c1"])]
    assert "Привет" in answer["notes"][0]["text"] and "прокат" in answer["notes"][0]["text"]
    # The value is the shift itself, not one more shift: saying it twice changes nothing.
    assert talk.edit({"op": "trim", "clip": "c1", "trim": [3, -4]})["unchanged"]


def test_shift_that_lets_a_cut_word_back_in_is_said_aloud(talk):
    talk.edit(cut("c1", 11, 20))
    assert talk.edit({"op": "trim", "clip": "c1", "trim": [0, 2]})["notes"] == []
    answer = talk.edit({"op": "trim", "clip": "c1", "trim": [0, 6]})
    assert codes(answer) == [("word_let_in", ["c1"])]
    assert "Вторая" in answer["notes"][0]["text"]


def test_photo_stays_longer_or_shorter_by_a_shift(stock):
    stock.edit({"op": "add_clip", "src": "s3", "out": 60, "after": "end"})
    stock.edit({"op": "trim", "clip": "c1", "trim": [0, 30]})
    assert stock.reel.length == 90


# --- captions ---


def test_caption_fix_belongs_to_one_clip(twice):
    answer = twice.edit({"op": "caption", "clip": "c1", "words": ["w9", "w10"], "text": "цены"})
    assert twice.reel.data["captions"]["edits"] == [
        {"clip": "c1", "words": ["w9", "w10"], "text": "цены"}
    ]
    assert codes(answer) == [("also_in", ["c2"])]


def test_caption_fix_follows_its_word_through_a_cut(talk):
    talk.edit({"op": "caption", "clip": "c1", "words": ["w15"], "text": "Третья,"})
    talk.edit(cut("c1", 8, 10))
    assert talk.reel.data["captions"]["edits"] == [
        {"clip": "c3", "words": ["w15"], "text": "Третья,"}
    ]


def test_caption_fix_cut_in_half_is_dropped_and_said_aloud(talk):
    talk.edit({"op": "caption", "clip": "c1", "words": ["w9", "w10"], "text": "цены"})
    answer = talk.edit(cut("c1", 10, 12))
    assert talk.reel.data["captions"]["edits"] == []
    assert codes(answer) == [("caption_lost", ["c1"])]
    assert "“цены”" in answer["notes"][0]["text"]


def test_new_caption_fix_replaces_the_one_it_overlaps(talk):
    talk.edit({"op": "caption", "clip": "c1", "words": ["w9", "w10"], "text": "цены"})
    answer = talk.edit({"op": "caption", "clip": "c1", "words": ["w10"], "text": "ЦЕНА"})
    assert talk.reel.data["captions"]["edits"] == [{"clip": "c1", "words": ["w10"], "text": "ЦЕНА"}]
    assert codes(answer) == [("caption_lost", ["c1"])]
    talk.edit({"op": "caption", "clip": "c1", "words": ["w10"], "text": None})
    assert talk.reel.data["captions"]["edits"] == []


# --- scenes and inserts as such, fields of the reel ---


def test_scene_is_changed_and_removed(talk):
    talk.edit(scene(words("c1", 1, 3), "Три ошибки"))
    talk.edit({"op": "change_scene", "scene": "g1", "props": {"small": "и цена"}})
    assert talk.reel.data["scenes"][0]["props"] == {"text": "Три ошибки", "small": "и цена"}
    talk.edit(
        {"op": "change_scene", "scene": "g1", "at": words("c1", 8, 10), "props": {"small": None}}
    )
    assert talk.reel.data["scenes"][0]["props"] == {"text": "Три ошибки"}
    assert talk.frames("g1") == (84, 117)
    talk.edit({"op": "remove_scene", "scene": "g1"})
    assert talk.reel.data["scenes"] == []


def test_insert_is_changed_and_removed(talk):
    at = words("c1", 8, 10)
    talk.edit({"op": "add_insert", "src": "s3", "in": 0, "out": 90, "at": at, "fit": "cover"})
    talk.edit({"op": "change_insert", "insert": "i1", "src": "s2", "in": 30, "out": 40})
    insert = talk.reel.data["inserts"][0]
    assert (insert["src"], insert["fit"], talk.frames("i1")) == ("s2", "cover", (84, 94))
    talk.edit({"op": "remove_insert", "insert": "i1"})
    assert talk.reel.data["inserts"] == []


def test_field_of_the_reel_overrides_the_brand_until_it_is_cleared(talk):
    talk.edit({"op": "set", "layout": "framed", "style": "plate", "max_frames": 1200})
    data = talk.reel.data
    assert (data["layout"], data["captions"]["style"], data["max_frames"]) == (
        "framed",
        "plate",
        1200,
    )
    talk.edit({"op": "set", "layout": None, "style": None})
    assert "layout" not in talk.reel.data and "style" not in talk.reel.data["captions"]
    assert talk.reel.data["max_frames"] == 1200


# --- batches and refusals ---


def test_batch_is_one_revision_and_later_edits_see_earlier_ones(talk):
    rev = talk.reel.rev
    talk.edit(cut("c1", 8, 10), {"op": "move", "clip": "c3", "after": "start"})
    assert talk.reel.rev == rev + 1
    assert talk.clips() == ["c3:w11-w20", "c1:w1-w7"]


def test_batch_with_one_bad_edit_changes_nothing(talk):
    before, rev = talk.content(), talk.reel.rev
    with pytest.raises(EditRefused, match=r"Edit 2 \(cut\).*c9.*Nothing was changed"):
        talk.edit(cut("c1", 8, 10), {"op": "cut", "clip": "c9"})
    assert (talk.content(), talk.reel.rev) == (before, rev)


@pytest.mark.parametrize(
    "bad",
    [
        {"op": "explode"},
        {"op": ["cut"]},
        {},
        "cut",
        {"op": "cut", "clip": "c1", "form": "w3", "to": "w4"},
        {"op": "cut", "clip": "c1", "from": "w3"},
        {"op": "cut", "clip": "c1", "frame": 3, "to_frame": 9},
        {"op": "restore", "piece": "c1"},
        {"op": "move", "clip": "c1", "after": "c1"},
        {"op": "move", "clip": "c1", "after": "c7"},
        {"op": "trim", "clip": "c1", "trim": [200, -100]},
        {"op": "trim", "clip": "c1", "trim": [-1, 0]},
        {"op": "trim", "clip": "c1", "trim": [0, 64]},
        {"op": "trim", "clip": "c1", "trim": [0.5, 0]},
        {"op": "caption", "clip": "c1", "words": ["w3", "w5"], "text": "x"},
        {"op": "caption", "clip": "c1", "words": [], "text": "x"},
        {"op": "caption", "clip": "c1", "words": ["w3"], "text": "half of an emoji \ud83d"},
        {"op": "add_clip", "src": "s1", "after": "end"},
        {"op": "add_clip", "src": "s2", "in": 100, "out": 151, "after": "end"},
        {"op": "add_clip", "src": "s3", "from": "w1", "to": "w2", "after": "end"},
        {"op": "add_insert", "src": "s2", "in": 9, "out": 9, "at": words("c1", 1, 2)},
        {"op": "add_insert", "src": "s2", "in": 0, "out": 151, "at": words("c1", 1, 2)},
        {"op": "set", "music": {"file": "../../secret.mp3"}},
        {"op": "set", "music": {"file": "C:/secret.mp3"}},
        {"op": "set", "cover": {"at": {"clip": "c1", "frame": 237}}},
        {"op": "set"},
        {"op": "add_scene", "type": "hook", "at": "end", "props": {"size": float("nan")}},
        {"op": "set_transcript", "src": "s1", "transcript": "t1"},
    ],
    ids=lambda bad: str(bad)[:60],
)
def test_impossible_edit_is_refused_and_changes_nothing(talk, bad):
    before, rev = talk.content(), talk.reel.rev
    with pytest.raises(EditRefused):
        talk.edit(bad)
    assert (talk.content(), talk.reel.rev) == (before, rev)


# --- undo ---


def test_undo_is_a_new_revision_with_the_previous_content(talk):
    before, rev = talk.content(), talk.reel.rev
    talk.edit(cut("c1", 8, 10), by="agent")
    answer = talk.undo()
    assert (answer["rev"], talk.reel.rev) == (rev + 2, rev + 2)
    assert answer["changes"][0]["text"] == (
        f"Undid revision {rev + 1}, made by agent: Cut “Первая ошибка цена”"
    )
    assert talk.content() == before
    assert talk.project.entry(rev + 2)["by"] == "person"


def test_undo_after_undo_goes_further_back(talk):
    states = [talk.content()]
    for brand in ("one", "two", "three"):
        talk.edit({"op": "set", "brand": brand})
        states.append(talk.content())
    talk.undo()
    assert talk.content() == states[2]
    talk.undo()
    assert talk.content() == states[1]
    talk.edit({"op": "set", "brand": "four"})
    talk.undo()
    assert talk.content() == states[1]
    talk.undo()
    assert talk.content() == states[0]


def test_undo_itself_can_be_taken_back(talk):
    talk.edit(cut("c1", 8, 10))
    after, rev = talk.content(), talk.reel.rev
    talk.undo()
    talk.undo(to=rev)
    assert talk.content() == after


def test_new_project_has_nothing_to_undo(empty):
    with pytest.raises(EditRefused, match="nothing"):
        empty.undo()
    with pytest.raises(EditRefused):
        empty.edit({"op": "undo"}, {"op": "set", "brand": "x"})


# --- the promise that matters most ---


@pytest.mark.parametrize("seed", range(12))
def test_scene_never_covers_a_foreign_word_whatever_is_done(twice, seed):
    """Random cuts, returns and moves; after each one look at every frame under every scene."""
    dice = random.Random(seed)
    phrases = {"g1": ("c2", range(8, 11)), "g2": ("c1", range(6, 13)), "g3": ("c1", range(2, 4))}
    twice.edit(*(scene(words(clip, own[0], own[-1])) for clip, own in phrases.values()))
    seen = {name: 0 for name in phrases}
    for _ in range(25):
        data = twice.reel.data
        choice = dice.random()
        if choice < 0.45 and data["clips"]:
            clip = dice.choice(data["clips"])
            first, last = int(clip["from"][1:]), int(clip["to"][1:])
            start = dice.randint(first, last)
            twice.edit(cut(clip["id"], start, dice.randint(start, min(last, start + 3))))
        elif choice < 0.8 and data["dropped"]:
            twice.edit({"op": "restore", "piece": dice.choice(data["dropped"])["id"]})
        elif len(data["clips"]) > 1:
            clip, other = dice.sample([clip["id"] for clip in data["clips"]], 2)
            after = dice.choice(["start", "end", other])
            twice.edit({"op": "move", "clip": clip, "after": after})

        said = {}  # frame of the reel -> the word heard there, worked out from the clips alone
        frame = 0
        for clip in twice.reel.data["clips"]:
            for source_frame in range(clip["in"], clip["out"]):
                if source_frame % 12 < 9:
                    said[frame] = source_frame // 12 + 1
                frame += 1
        for name, (_, own) in phrases.items():
            place = twice.frames(name)
            if place:
                heard = {said[frame] for frame in range(*place) if frame in said}
                assert heard and heard <= set(own), (name, heard)
                seen[name] += 1
    assert all(seen.values()), "the scenes were off the reel all the time, nothing was tested"

    # Everything returned: the whole of both clips is in the reel again, each word once per clip.
    while twice.reel.data["dropped"]:
        twice.edit({"op": "restore", "piece": twice.reel.data["dropped"][0]["id"]})
    total = sorted(
        n
        for clip in twice.reel.data["clips"]
        for n in range(int(clip["from"][1:]), int(clip["to"][1:]) + 1)
    )
    assert total == sorted([*range(1, 21), *range(8, 11)])
