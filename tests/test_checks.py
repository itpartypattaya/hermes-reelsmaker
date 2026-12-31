"""What is said about a reel before a person sees it."""

import subprocess
import sys
from pathlib import Path

import pytest
from conftest import words
from test_color import filmed
from test_faces import box, saw

from reelsmaker import brand, checks


def codes(bench) -> list[str]:
    return [each["code"] for each in checks.written(bench.project, bench.reel)]


def scene(kind: str, text: str, at="start", **props) -> dict:
    return {"op": "add_scene", "type": kind, "at": at, "props": {"text": text, **props}}


# --- numbers ---


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Аренда 3 000 бат", {"3000"}),
        ("три тысячи бат", {"3000"}),
        ("Первая ошибка, вторая и третья", {"1", "2", "3"}),
        ("a hundred and twenty? 90!", {"120", "90"}),
        ("two thousand five hundred and six", {"2506"}),
        ("the second of twenty five", {"2", "25"}),
        ("в 12:30, скидка 2,5 %", {"12:30", "2.5"}),
        ("ни одной цифры здесь", {"1"}),
        ("просто слова", set()),
    ],
)
def test_numbers_are_the_same_in_digits_and_in_words(text, found):
    assert checks.numbers(text) == found


def test_a_number_from_nowhere_is_named(talk):
    """The speech says "три ошибки", nobody has said 2 000."""
    talk.edit(scene("hook", "3 ошибки за 2 000 бат"))
    only = checks.written(talk.project, talk.reel)
    assert [each["code"] for each in only] == ["number"]
    assert only[0]["what"] == "2000"
    assert "2000" in only[0]["text"] and only[0]["ids"] == ["g1"]
    talk.edit({"op": "add_brief", "text": "На хуке напиши: 3 ошибки за 2000 бат"})
    assert codes(talk) == []


def test_a_number_in_a_corrected_caption_and_on_the_cover_is_checked_too(talk):
    talk.edit(
        {"op": "caption", "clip": "c1", "words": ["w9"], "text": "150"},
        {"op": "set", "cover": {"text": "Скидка 40 %"}},
    )
    found = checks.written(talk.project, talk.reel)
    assert sorted(each["what"] for each in found) == ["150", "40"]


# --- joints ---


def test_words_said_twice_at_a_joint_are_heard(empty):
    said = "Мы открыли школу мы открыли школу английского языка очень очень просто".split()
    transcript = empty.project.write_transcript(
        [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(said)]
    )
    film = {"op": "add_source", "file": "sources/a.mp4", "sha256": "a" * 64, "kind": "video"}
    empty.edit({**film, "frames": 300, "transcript": transcript})
    add = {"op": "add_clip", "src": "s1", "after": "end"}
    empty.edit({**add, "from": "w1", "to": "w3"}, {**add, "from": "w4", "to": "w9"})
    found = checks.written(empty.project, empty.reel)
    assert [(each["code"], each["what"]) for each in found] == [("twice", "мы открыли школу")]
    assert found[0]["at"] == empty.reel.starts["c2"]
    empty.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w3"})
    empty.edit({**add, "from": "w10", "to": "w11"})
    assert codes(empty) == [], "the speaker said it twice, and one word is not a second take"


# --- time, words of the brand, music ---


def test_a_title_that_nobody_can_read_in_time_is_named(talk):
    talk.edit(scene("title", "Важные слова про твой велосипед", words("c1", 3, 4)))
    assert codes(talk) == ["too_short"]
    talk.edit({"op": "change_scene", "scene": "g1", "at": words("c1", 3, 14)})
    assert codes(talk) == []


def test_a_card_has_two_seconds(talk):
    talk.edit(scene("cta", "Приходи в прокат", "end"))
    assert codes(talk) == []
    talk.edit({"op": "change_scene", "scene": "g1", "props": {"small": "Мы работаем каждый день"}})
    assert codes(talk) == ["too_short"]


def test_a_forbidden_word_is_noticed_whole(talk):
    home = talk.project.folder.parent.parent
    brand.save(home, "kettle", {"colors": {}, "forbidden_words": ["гарантия", "топ"]})
    talk.edit({"op": "set", "brand": "kettle"}, scene("hook", "Стоп: наша гарантия"))
    found = checks.written(talk.project, talk.reel)
    assert [each["what"] for each in found] == ["гарантия"]


def test_short_and_late_music_is_told(talk):
    track = {"op": "add_source", "file": "sources/a.mp3", "sha256": "d" * 64, "kind": "music"}
    talk.edit({**track, "frames": 120}, {"op": "set", "music": {"src": "s4"}})
    assert codes(talk) == ["music_again"]
    talk.edit({"op": "set", "music": {"at": 500}})
    assert codes(talk) == ["music_late"]
    talk.edit({"op": "set", "music": {"at": 200}})
    assert codes(talk) == []


def test_a_camera_without_a_face_and_with_two_is_told(talk):
    talk.edit({"op": "look", "clip": "c1", "camera": {"zoom": [1, 1.2]}})
    assert codes(talk) == []
    saw(talk, "s1", [[]] * 30)
    assert codes(talk) == ["no_face"]
    saw(talk, "s1", [[box(0.3, 0.3), box(0.7, 0.3)]] * 30)
    assert codes(talk) == ["people"]


# --- what was drawn ---


def drawn(bench, **text) -> list[dict]:
    given = {"id": "g1", "kind": "hook", "from": 0, "to": 90, "text": "Три ошибки", "size": 96}
    given |= {"box": [60, 300, 800, 500], "color": "#16181D", "under": "#FFFFFF", **text}
    return checks.drawn(bench.project, bench.reel, [given])


def test_a_text_on_a_face_is_found_and_beside_it_is_not(talk):
    saw(talk, "s1", [[box(0.5, 0.3)]] * 30)  # 432..720 to the bottom
    assert [each["code"] for each in drawn(talk)] == ["on_face"]
    assert drawn(talk, box=[60, 200, 800, 400]) == [] or [
        each["code"] for each in drawn(talk, box=[60, 200, 800, 400])
    ] == ["under_buttons"]
    assert drawn(talk, box=[60, 760, 800, 960]) == []


def test_the_camera_that_comes_closer_brings_the_face_under_the_text(talk):
    saw(talk, "s1", [[box(0.5, 0.42)]] * 30)
    below = {"box": [60, 980, 800, 1100], "to": 237}
    assert drawn(talk, **below) == []
    talk.edit({"op": "look", "clip": "c1", "camera": {"zoom": [1, 2]}})
    assert [each["code"] for each in drawn(talk, **below)] == ["on_face"]


def test_nobody_has_looked_for_faces(talk):
    assert [each["code"] for each in drawn(talk)] == ["no_face_model"]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ({"box": [60, 300, 1050, 400]}, "under_buttons"),
        ({"box": [60, 100, 800, 300]}, "under_buttons"),
        ({"kind": "captions", "id": "captions", "box": [60, 1400, 800, 1560]}, "under_buttons"),
        ({"color": "#FFFFFF", "under": "#F4C95D"}, "pale"),
        ({"text": "Привет 😀"}, "no_letter"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_what_a_viewer_could_not_read(talk, text, code):
    saw(talk, "s1", [[]] * 30)
    assert [each["code"] for each in drawn(talk, **text)] == [code]


def test_the_tools_of_the_chat_need_only_what_python_has():
    """The libraries live in an environment of their own, and Hermes loads these before it is made.
    `psutil` and `PIL` are what our own code imports from outside."""
    code = "import sys; sys.modules.update(psutil=None, PIL=None)\n"
    code += (
        "from reelsmaker import brand, checks, cutting, environment, faces, fetch, framing, jobs"
    )
    root = Path(__file__).resolve().parent.parent
    done = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


# --- the light ---


def test_a_dark_or_yellow_film_is_told_of_until_somebody_sets_the_colour(talk):
    filmed(talk, *[(60, 0, 0.18)] * 10)
    found = checks.written(talk.project, talk.reel)
    assert [each["code"] for each in found] == ["dark", "yellow"]
    assert all(each["at"] == 0 and each["ids"] == ["c1"] for each in found)
    assert "Offer once" in found[0]["text"] and '"auto":true' in found[0]["text"]
    talk.edit({"op": "look", "clip": "c1", "color": {"warmth": -5}})
    assert codes(talk) == [], "the person has the colour in hand"


@pytest.mark.parametrize("look", [(8, 5, 0.4), (None, None, 0.5), (0, 0, 0.04)], ids=str)
def test_an_ordinary_film_and_a_night_are_not_told_of(talk, look):
    filmed(talk, *[look] * 10)
    assert codes(talk) == []


def test_a_film_nobody_has_measured_says_nothing(talk):
    assert codes(talk) == []


def test_auto_is_offered_only_where_it_helps(talk):
    """The face is as it should be: the walls are yellow and not the light."""
    filmed(talk, (60, 0, 0.4, 1.5, 0.1, 0.3, 0.2, 0.4, -0.22))
    assert codes(talk) == []


def test_auto_that_finds_nothing_says_so(talk):
    """Otherwise the agent says "done", and the draft is the same."""
    filmed(talk, *[(-60, 0, 0.5)] * 10)
    talk.edit({"op": "set", "color": {"auto": True}})
    found = checks.written(talk.project, talk.reel)
    assert [each["code"] for each in found] == ["auto_nothing"]
    assert "blue" in found[0]["text"]
    filmed(talk, *[(30, 0, 0.5)] * 9)
    assert codes(talk) == []


def test_a_correction_that_could_not_be_made_is_told_of(talk):
    filmed(talk)  # looked at, and nothing was seen
    assert codes(talk) == []
    talk.edit({"op": "set", "color": {"auto": True}})
    assert codes(talk) == ["no_light"]
