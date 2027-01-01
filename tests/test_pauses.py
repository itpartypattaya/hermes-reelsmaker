"""Pauses and edges by the sound.

The recogniser hears words up to half a second away from where they sound, so a transcript carries
for every word the frames between which the sound lets it be cut. Here the words stand every 30
frames: word n is heard in [30n, 30n + 20) and sounds in [30n + 4, 30n + 24), and there are
long pauses after w3 and after w6.
"""

import pytest

from reelsmaker.ops import EditRefused
from reelsmaker.project import BrokenTranscript

TEXT = "Привет это пробный ролик про окна Звоните завтра утром".split()
SHIFT = [0, 0, 0, 40, 40, 40, 100, 100, 100]
HEARD = [(30 * i + SHIFT[i], 30 * i + SHIFT[i] + 20) for i in range(9)]


def edges() -> list[tuple[int, int]]:
    """Running words touch at one frame; around a pause both edges stand at the sound."""
    out = []
    for i in range(9):
        first = HEARD[i][0] + 4 if i in (0, 3, 6) else out[-1][1]
        last = HEARD[i][1] + 4 if i in (2, 5, 8) else HEARD[i + 1][0]
        out.append((first, last))
    return out


@pytest.fixture
def spoken(empty):
    words = [
        (text, a / 30, b / 30, *cut) for text, (a, b), cut in zip(TEXT, HEARD, edges(), strict=True)
    ]
    source = {"op": "add_source", "file": "sources/a.mp4", "sha256": "a" * 64, "kind": "video"}
    transcript = empty.project.write_transcript(words)
    empty.edit({**source, "frames": 420, "transcript": transcript})
    empty.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w9", "after": "end"})
    return empty


def spans(bench) -> list[tuple[str, int, int]]:
    return [(clip["id"], *bench.reel.span(clip)) for clip in bench.reel.data["clips"]]


def test_a_clip_begins_and_ends_by_the_sound_not_by_the_recogniser(spoken):
    assert spans(spoken) == [("c1", 4, 364)]


def test_a_cut_beside_a_pause_leaves_the_kept_words_whole(spoken):
    spoken.edit({"op": "cut", "clip": "c1", "from": "w4", "to": "w6"})
    before, after = spans(spoken)
    assert before[1:] == (4, 84)  # w3 sounds until 84, the recogniser says 80
    assert after[1:] == (284, 364)  # w7 sounds from 284


def test_what_was_cut_by_the_sound_comes_back_without_a_trace(spoken):
    before = spoken.content()
    piece = spoken.edit({"op": "cut", "clip": "c1", "from": "w4", "to": "w6"})["changes"][0]
    spoken.edit({"op": "restore", "piece": piece["piece"]})
    assert spoken.content() == before


def test_tighten_takes_the_silence_out_and_not_a_frame_of_speech(spoken):
    answer = spoken.edit({"op": "tighten", "clip": "c1"})
    # Pauses 84..134 and 214..284: six frames of each stay, three on either side.
    assert [span[1:] for span in spans(spoken)] == [(4, 87), (131, 217), (281, 364)]
    assert spoken.clips() == ["c1:w1-w3", "c3:w4-w6", "c2:w7-w9"]
    assert answer["length"] == {"before": 360, "after": 252}
    assert "2 pauses" in answer["changes"][0]["text"]


def test_tighten_leaves_a_natural_pause_alone(spoken):
    spoken.edit({"op": "tighten", "clip": "c1", "over": 55})
    assert [span[1:] for span in spans(spoken)] == [(4, 217), (281, 364)]


def test_tighten_where_there_is_nothing_to_shorten_says_so(spoken):
    answer = spoken.edit({"op": "tighten", "clip": "c1", "over": 90})
    assert answer["unchanged"]
    assert answer["changes"][0]["text"].startswith("No pause")


def test_tighten_only_the_named_words(spoken):
    spoken.edit({"op": "tighten", "clip": "c1", "from": "w5", "to": "w9"})
    assert [span[1:] for span in spans(spoken)] == [(4, 217), (281, 364)]


def note(at: dict) -> dict:
    return {"op": "add_scene", "type": "title", "at": at, "props": {"text": "Цена"}}


def test_a_phrase_over_a_pause_keeps_its_scene(spoken):
    at = {"clip": "c1", "from": "w3", "to": "w4"}
    scene = spoken.edit(note(at))["changes"][0]["scene"]
    spoken.edit({"op": "tighten", "clip": "c1"})
    # w3 is heard from 60: frame 56 of the reel; w4 until 150: 83 frames of c1, then 19 more.
    assert spoken.frames(scene) == (56, 102)


def test_a_shift_by_hand_survives_the_pauses(spoken):
    spoken.edit({"op": "trim", "clip": "c1", "trim": [2, -5]})
    spoken.edit({"op": "tighten", "clip": "c1"})
    assert [span[1:] for span in spans(spoken)] == [(6, 87), (131, 217), (281, 359)]


def test_a_pause_at_the_edge_of_what_is_shown_does_not_stop_the_others(spoken):
    """The last phrase is hidden by a shift by hand: there is no pause left to shorten there."""
    spoken.edit({"op": "trim", "clip": "c1", "trim": [0, -100]})
    spoken.edit({"op": "tighten"})
    assert [span[1:] for span in spans(spoken)] == [(4, 87), (131, 264)]


def test_the_pause_after_the_named_words_is_not_theirs(spoken):
    answer = spoken.edit({"op": "tighten", "clip": "c1", "from": "w1", "to": "w3"})
    assert answer["unchanged"]


def test_a_cover_on_the_breath_after_a_word_stays_in_the_reel(spoken):
    spoken.edit({"op": "set", "cover": {"at": {"clip": "c1", "frame": 85}}})
    answer = spoken.edit({"op": "tighten"})
    assert answer["notes"] == []
    assert spoken.reel.layout()["cover"] == 81


def test_a_word_heard_outside_of_its_sound_keeps_its_caption_and_its_scene(empty):
    """Whisper hears "Я" half a second before it is said; the clip begins with the sound."""
    words = [("Я", 0.5, 0.75, 29, 40), ("открыл", 1.4, 1.9, 40, 60)]
    transcript = empty.project.write_transcript(words)
    source = {"op": "add_source", "file": "sources/a.mp4", "sha256": "a" * 64, "kind": "video"}
    empty.edit({**source, "frames": 90, "transcript": transcript})
    empty.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w2", "after": "end"})
    at = {"clip": "c1", "from": "w1", "to": "w1"}
    scene = empty.edit(note(at))["changes"][0]["scene"]
    assert empty.frames(scene) == (0, 11)


def test_new_names_a_clip_only_after_one_was_added(spoken):
    with pytest.raises(EditRefused, match="no clip was added"):
        spoken.edit({"op": "cut", "clip": "new", "from": "w1", "to": "w1"})


def test_new_is_all_its_pieces_after_the_pauses_of_the_whole_reel_were_shortened(spoken):
    """The speech under somebody else's voice was switched off in its first phrase only."""
    spoken.edit(
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w5", "after": "end"},
        {"op": "tighten"},
        {"op": "look", "clip": "new", "sound": "off"},
    )
    off = [clip.get("sound") == "off" for clip in spoken.reel.data["clips"]]
    assert sum(off) > 1 and off == sorted(off), "the new clip stands last, in several pieces"
    before = len(off) - sum(off)
    assert before and not any(off[:before]), "what was there before is heard as it was"


def test_new_is_the_piece_that_has_the_named_words(spoken):
    """The offered batch with two wishes of the person after it: each cut leaves two pieces, and
    the second wish lies in the later one."""
    spoken.edit(
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w5", "after": "end"},
        {"op": "tighten", "clip": "new"},
        {"op": "cut", "clip": "new", "from": "w2", "to": "w2"},
        {"op": "cut", "clip": "new", "from": "w5", "to": "w5"},
        {"op": "caption", "clip": "new", "words": ["w4"], "text": "Чай"},
    )
    said = [clip.split(":")[1] for clip in spoken.clips()][1:]
    assert said == ["w1-w1", "w3-w3", "w4-w4"]
    assert spoken.reel.data["captions"]["edits"][-1]["words"] == ["w4"]


def test_a_cut_of_new_may_go_over_a_shortened_pause(spoken):
    """The one who names words w2 to w4 does not know that the clip was divided between them."""
    answer = spoken.edit(
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w5", "after": "end"},
        {"op": "tighten", "clip": "new"},
        {"op": "cut", "clip": "new", "from": "w2", "to": "w4", "why": "off topic"},
    )
    said = [clip.split(":")[1] for clip in spoken.clips()][1:]
    assert said == ["w1-w1", "w5-w5"]
    cut = answer["changes"][-1]
    assert len(answer["changes"]) == 3, "one change for one edit: the history counts them"
    for piece in cut["pieces"]:
        spoken.edit({"op": "restore", "piece": piece})
    said = [clip.split(":")[1] for clip in spoken.clips()][1:]
    assert said == ["w1-w3", "w4-w5"]


def test_a_cut_of_new_passes_by_what_is_cut_already(spoken):
    """The offer has cut a repeated take, and the person's "drop the beginning" goes over it."""
    spoken.edit(
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w9", "after": "end"},
        {"op": "cut", "clip": "new", "from": "w3", "to": "w4"},
        {"op": "tighten", "clip": "new"},
        {"op": "cut", "clip": "new", "from": "w3", "to": "w7"},
        {"op": "cut", "clip": "new", "from": "w7", "to": "w8"},
    )
    said = [clip.split(":")[1] for clip in spoken.clips()][1:]
    assert said == ["w1-w2", "w9-w9"]


def test_a_cut_of_new_takes_the_words_and_not_what_stands_between(spoken):
    """The pieces may have been moved in the same batch: a range of words is still those words."""
    spoken.edit(
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w9", "after": "end"},
        {"op": "tighten", "clip": "new"},
        {"op": "move", "clip": "c2", "after": "end"},  # its first piece alone
        {"op": "cut", "clip": "new", "from": "w2", "to": "w5"},
    )
    said = [clip.split(":")[1] for clip in spoken.clips()][1:]
    assert said == ["w6-w6", "w7-w9", "w1-w1"]


def test_new_is_still_known_after_its_pieces_were_joined(spoken):
    spoken.edit(
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w9", "after": "end"},
        {"op": "tighten", "clip": "new"},
        {"op": "join", "clip": "new"},
        {"op": "look", "clip": "new", "sound": "off"},
        {"op": "cut", "clip": "new", "from": "w5", "to": "w7"},
    )
    said = [clip.split(":")[1] for clip in spoken.clips()][1:]
    assert said == ["w1-w4", "w8-w9"]


@pytest.mark.parametrize(
    "edit",
    [
        {"op": "look", "sound": "off", "fit": "contain"},
        {"op": "look", "camera": {"zoom": [1, 1.4]}},
        {"op": "move", "after": "start"},
    ],
    ids=["sound", "zoom", "move"],
)
def test_new_without_words_is_all_that_was_added(spoken, edit):
    """The one who writes the batch sees one clip. That a pause has divided it must not matter:
    half of it would be left with its sound, or in its old place, and nobody would say so."""
    add = {"op": "add_clip", "src": "s1", "from": "w1", "to": "w9", "after": "end"}
    tighten, edit = {"op": "tighten", "clip": "new"}, {**edit, "clip": "new"}
    before = spoken.reel.rev

    def clips():  # ids are never given twice, so they differ
        return [{**clip, "id": None} for clip in spoken.reel.data["clips"]]

    spoken.edit(add, edit, tighten)
    wanted = clips()
    spoken.edit({"op": "undo", "to": before})
    answer = spoken.edit(add, tighten, edit)
    assert clips() == wanted
    assert len(answer["changes"]) == 3, "one change for one edit: the history counts them"


def test_a_move_of_new_takes_along_what_was_cut_from_it(spoken):
    answer = spoken.edit(
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w9", "after": "end"},
        {"op": "cut", "clip": "new", "from": "w5", "to": "w5"},
        {"op": "move", "clip": "new", "after": "start"},
    )
    said = [clip.split(":")[1] for clip in spoken.clips()]
    assert said == ["w1-w4", "w6-w9", "w1-w9"]
    spoken.edit({"op": "restore", "piece": answer["changes"][1]["piece"]})
    assert [clip.split(":")[1] for clip in spoken.clips()] == ["w1-w9", "w1-w9"]


def test_an_edge_of_new_is_not_guessed_when_it_is_in_pieces(spoken):
    """Which of the pieces is to be longer? The batch is refused with the way out."""
    with pytest.raises(EditRefused, match="before the edit that divided it"):
        spoken.edit(
            {"op": "add_clip", "src": "s1", "from": "w1", "to": "w9", "after": "end"},
            {"op": "tighten", "clip": "new"},
            {"op": "trim", "clip": "new", "trim": [0, 5]},
        )


def test_a_cut_of_new_does_not_reach_outside_of_it(spoken):
    """The first word was never added: a part of the range must not be cut as if it were all."""
    with pytest.raises(EditRefused, match="w1"):
        spoken.edit(
            {"op": "add_clip", "src": "s1", "from": "w2", "to": "w9", "after": "end"},
            {"op": "tighten", "clip": "new"},
            {"op": "cut", "clip": "new", "from": "w1", "to": "w5"},
        )


def test_join_gives_the_pause_back(spoken):
    before = spoken.content()
    spoken.edit({"op": "tighten", "clip": "c1"})
    spoken.edit({"op": "join", "clip": "c1"}, {"op": "join", "clip": "c1"})
    assert spoken.content() == before


def test_a_word_cut_after_tightening_comes_back_into_its_clip(spoken):
    spoken.edit({"op": "tighten", "clip": "c1"})
    before = spoken.content()
    piece = spoken.edit({"op": "cut", "clip": "c1", "from": "w3", "to": "w3"})["changes"][0]
    spoken.edit({"op": "restore", "piece": piece["piece"]})
    assert spoken.content() == before


def test_clips_of_different_phrases_do_not_join(spoken):
    spoken.edit({"op": "tighten", "clip": "c1"})
    spoken.edit({"op": "move", "clip": "c2", "after": "start"})
    with pytest.raises(EditRefused, match="does not go on"):
        spoken.edit({"op": "join", "clip": "c2"})


def test_edges_that_run_into_each_other_are_refused(empty):
    with pytest.raises(BrokenTranscript):
        empty.project.write_transcript([("раз", 0, 1, 0, 30), ("два", 1, 2, 20, 60)])
