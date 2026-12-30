"""The word that is said now and the accented word of a hook: what is kept, and when, and in what
colours. How they are drawn is in test_render_words."""

import json
import random

import pytest
from conftest import words

from reelsmaker import brand, render, schema
from reelsmaker.ops import EditRefused


def times(bench, first: int, last: int, text: str) -> list[tuple[str, float, float]]:
    """The captions of the words first..last after the person has written `text` for them. Word n
    of the bench sounds from 0.4 * (n - 1) s for 0.3 s."""
    ids = [f"w{n}" for n in range(first, last + 1)]
    bench.edit({"op": "caption", "clip": "c1", "words": ids, "text": text})
    pieces = render.caption_words(bench.reel)[first - 1 :]
    return [(w["text"], round(w["start"], 2), round(w["end"], 2)) for w in pieces][
        : len(text.split())
    ]


# --- the time of words the person has corrected ---


@pytest.mark.parametrize(
    ("text", "want"),
    [
        # w2 "сегодня" 0.4, w3 "три" 0.8, w4 "ошибки" 1.2, w5 "при" 1.6
        ("сегодня 3 ошибки при", [0.4, 0.8, 1.2, 1.6]),
        ("Сегодня, три ошибки — при", [0.4, 0.8, 1.2, 1.5, 1.6]),
        ("сегодня ошибки при", [0.4, 1.2, 1.6]),
        ("сегодня три-ошибки при", [0.4, 0.8, 1.6]),
        ("сегодня три ошиб ки при", [0.4, 0.8, 1.2, 1.4, 1.6]),
        ("вот сегодня три ошибки при", [0.4, 0.49, 0.8, 1.2, 1.6]),
        ("сегодня три главные ошибки при", [0.4, 0.8, 0.89, 1.2, 1.6]),
        ("сегодня три ошибки при том", [0.4, 0.8, 1.2, 1.6, 1.75]),
    ],
    ids=["another", "marks", "taken out", "joined", "divided", "before", "between", "after"],
)
def test_a_word_the_person_did_not_touch_keeps_its_time(talk, text, want):
    assert [start for _, start, _ in times(talk, 2, 5, text)] == want


def test_a_joined_word_sounds_as_long_as_both_and_a_dash_not_at_all(talk):
    made = {
        text: (start, end) for text, start, end in times(talk, 2, 5, "сегодня три-ошибки — при")
    }
    assert made["три-ошибки"] == (0.8, 1.5)
    assert made["—"] == (1.5, 1.5)


def test_words_written_anew_share_the_time_by_their_letters(talk):
    assert times(talk, 3, 4, "я опоздал — ого") == [
        ("я", 0.8, 0.86),
        ("опоздал", 0.86, 1.31),
        ("—", 1.31, 1.31),
        ("ого", 1.31, 1.5),
    ]


def test_marks_alone_in_place_of_a_word_do_not_break_the_captions(talk):
    assert times(talk, 3, 3, "…") == [("…", 0.8, 1.1)]


def test_a_dash_is_said_by_nobody_and_a_percent_is(talk):
    talk.edit({"op": "caption", "clip": "c1", "words": ["w3", "w4"], "text": "60 % — «да»"})
    made = {word["text"]: word.get("mute", False) for word in render.caption_words(talk.reel)}
    assert (made["60"], made["%"], made["—"], made["«да»"]) == (False, False, True, False)


# --- on and off ---


def highlighted(bench) -> bool:
    return render.stage_of(bench.project, bench.reel)["captions"].get("highlight", False)


def test_a_new_reel_marks_the_word_that_is_said_until_somebody_minds(talk):
    assert highlighted(talk)
    talk.edit({"op": "set", "highlight": False})
    assert not highlighted(talk)
    talk.undo()
    assert highlighted(talk)
    talk.edit({"op": "set", "highlight": False})
    talk.edit({"op": "set", "highlight": None})
    assert highlighted(talk), "null is the ordinary"
    with pytest.raises(EditRefused):
        talk.edit({"op": "set", "highlight": "red"})


def test_a_reel_made_before_looks_as_it_did_until_it_is_asked_for(talk):
    """A finished file of it is still the reel: an update of the plugin changes nobody's work."""
    for path in [talk.project.folder / "reel.json", *talk.project.folder.glob("history/*.json")]:
        data = json.loads(path.read_text(encoding="utf-8"))
        data.get("reel", data)["captions"].pop("highlight", None)
        path.write_text(json.dumps(data), encoding="utf-8")
    assert not highlighted(talk)
    talk.edit({"op": "set", "style": "plate"})
    assert not highlighted(talk)
    talk.edit({"op": "set", "highlight": True})
    assert highlighted(talk)


@pytest.mark.parametrize("what", ["captions", "c1"])
def test_a_task_that_somebody_looked_at_is_looked_at_again(talk, what):
    talk.edit({"op": "add_brief", "text": "подсвети слова"})
    task = {"op": "add_task", "quote": "подсвети слова", "check": "look", "by": [what]}
    talk.edit(task)
    talk.edit({"op": "change_task", "task": "b1", "state": "done"})
    assert talk.edit({"op": "set", "highlight": False})["recheck"] == ["b1"]


# --- colours ---


def test_the_mark_is_of_the_brand_when_it_can_be_seen():
    colors = brand.complete({"primary": "#1F6F5C", "accent": "#F4C95D"})
    assert brand.mark_of(colors) == ("#1F6F5C", colors["text_on_primary"])
    assert brand.mark_of(brand.complete({})) == ("#16181D", "#FFFFFF")


@pytest.mark.parametrize(
    "given",
    [
        {"primary": "#1B1B1B", "accent": "#222222"},
        {"primary": "#F4C95D", "accent": "#FFFFFF"},
        {"primary": "#777777", "accent": "#F0F0F0", "text_on_primary": "#888888"},
        {"primary": "#FFFFFF", "accent": "#FFFFFF", "text_on_primary": "#FFFFFF"},
    ],
    ids=["both dark", "both light", "pale letters", "all white"],
)
def test_a_brand_whose_mark_would_not_be_seen_gets_another_one(given):
    colors = brand.complete(given)
    field, ink = brand.mark_of(colors)
    assert field != colors["primary"]
    assert brand.contrast(field, ink) >= 4.5
    assert brand.contrast(field, colors["accent"]) >= 2


def test_the_marked_word_can_be_read_in_any_brand():
    dice = random.Random(7)
    for _ in range(3000):
        given = {
            name: f"#{dice.randrange(1 << 24):06X}" for name in brand.PLAIN if dice.random() < 0.7
        }
        colors = brand.complete(given)
        field, ink = brand.mark_of(colors)
        assert brand.contrast(field, ink) >= 4.5, given
        assert brand.contrast(field, colors["accent"]) >= 2, given


# --- the accented word of a hook ---


def hook(text: str, **props) -> dict:
    return {"op": "add_scene", "type": "hook", "at": "start", "props": {"text": text, **props}}


def accents(bench) -> list[int | None]:
    stage = render.stage_of(bench.project, bench.reel)
    return [scene.get("accent") for scene in stage["scenes"]]


@pytest.mark.parametrize(
    ("text", "accent", "place"),
    [
        ("Три ошибки\nв одном объявлении", "ошибки", 1),
        ("ТРИ ОШИБКИ, которые дорого стоят", "ошибки", 1),
        ("Почему всё дорого?", "все", 1),
        ("Онлайн-школа за «60 %» цены", "онлайн-школа", 0),
        ("Онлайн-школа за 60% цены", "60%", 2),
        ("Скидка 1.5 или 15 процентов", "15", 3),
        ("Don’t do it", "don't", 0),
        ("Сам себе сам", "сам", 0),
    ],
)
def test_the_accent_is_found_as_the_person_says_it(talk, text, accent, place):
    talk.edit(hook(text, accent=accent))
    assert accents(talk) == [place]


@pytest.mark.parametrize("accent", ["цена", "три ошибки", "ошиб", "", "—", 3])
def test_an_accent_is_one_word_of_the_hook_itself(talk, accent):
    with pytest.raises(EditRefused, match="accent"):
        talk.edit(hook("Три ошибки — и всё", accent=accent))
    assert talk.reel.data["scenes"] == []


def test_a_hook_without_an_accent_is_as_before(talk):
    talk.edit(hook("Три ошибки"))
    assert accents(talk) == [None]


def test_the_accent_stays_with_its_word_and_leaves_with_it(talk):
    talk.edit(hook("Три ошибки", accent="ошибки"))
    change = {"op": "change_scene", "scene": "g1"}
    answer = talk.edit({**change, "props": {"text": "Две главные ошибки"}})
    assert (accents(talk), answer["notes"]) == ([2], [])
    answer = talk.edit({**change, "props": {"text": "Две неудачи"}})
    assert accents(talk) == [None]
    assert "accent" not in talk.reel.data["scenes"][0]["props"]
    assert [note["code"] for note in answer["notes"]] == ["accent_lost"]
    assert "ошибки" in answer["notes"][0]["text"]
    talk.undo()
    assert accents(talk) == [2]
    with pytest.raises(EditRefused, match="accent"):  # named together with the text: a mistake
        talk.edit({**change, "props": {"text": "Две неудачи", "accent": "ошибки"}})
    answer = talk.edit({**change, "props": {"accent": None}})
    assert (accents(talk), answer["notes"]) == ([None], [])


def test_a_text_that_is_no_text_is_refused_in_words(talk):
    talk.edit(hook("Три ошибки", accent="ошибки"))
    with pytest.raises(EditRefused, match="expected text"):
        talk.edit({"op": "change_scene", "scene": "g1", "props": {"text": 5}})
    assert accents(talk) == [1]


def test_an_accent_of_a_file_that_makes_no_sense_does_not_stop_the_work(talk):
    """Scenes of a file are not checked, a project of another version has to open."""
    talk.edit(hook("Три ошибки", accent="ошибки"), {"op": "set", "cover": {"text": "Чай 5"}})
    path = talk.project.folder / "reel.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["scenes"][0]["props"]["accent"] = 5
    path.write_text(json.dumps(data), encoding="utf-8")
    talk.edit({"op": "set", "layout": "framed"})
    talk.edit({"op": "change_scene", "scene": "g1", "props": {"accent": "три"}})
    assert accents(talk) == [0]


def cover_accent(bench) -> int | None:
    return schema.cover_accent(bench.reel.data)


def test_the_cover_accents_the_word_of_the_hook(talk):
    talk.edit(
        hook("Три ошибки", accent="ошибки"), {"op": "set", "cover": {"text": "Ошибки новичка"}}
    )
    assert cover_accent(talk) == 0
    talk.edit({"op": "set", "cover": {"accent": "новичка"}})
    assert cover_accent(talk) == 1, "its own word goes first"
    talk.edit({"op": "set", "cover": {"accent": None}})
    assert cover_accent(talk) == 0
    with pytest.raises(EditRefused, match="accent"):
        talk.edit({"op": "set", "cover": {"accent": "цена"}})


def test_a_cover_that_lost_its_accent_says_so(talk):
    cover = {"text": "Ошибки новичка", "accent": "новичка"}
    talk.edit({"op": "set", "cover": cover})
    answer = talk.edit({"op": "set", "cover": {"text": "Главное"}})
    assert cover_accent(talk) is None
    assert talk.reel.data["cover"] == {"text": "Главное"}
    assert [(note["code"], note["ids"]) for note in answer["notes"]] == [("accent_lost", ["cover"])]


def test_a_cover_whose_word_left_the_hook_says_so(talk):
    talk.edit(hook("Три ошибки", accent="ошибки"), {"op": "set", "cover": {"text": "Мои ошибки"}})
    props = {"text": "Две неудачи"}
    answer = talk.edit({"op": "change_scene", "scene": "g1", "props": props})
    assert [note["ids"] for note in answer["notes"]] == [["g1"], ["cover"]]


def test_a_title_has_no_accent(talk):
    with pytest.raises(EditRefused, match="accent"):
        talk.edit(
            {
                "op": "add_scene",
                "type": "title",
                "at": words("c1", 1, 3),
                "props": {"text": "Анна", "accent": "Анна"},
            }
        )


def test_accents_are_turned_off_for_the_reel_and_the_word_is_remembered(talk):
    talk.edit(hook("Три ошибки", accent="ошибки"), {"op": "set", "cover": {"text": "Мои ошибки"}})
    assert (accents(talk), cover_accent(talk)) == ([1], 1)
    answer = talk.edit({"op": "set", "accent": False})
    assert (accents(talk), cover_accent(talk)) == ([None], None)
    assert answer["notes"] == [], "it was asked for, nothing was lost"
    talk.edit({"op": "set", "cover": {"accent": "мои"}})
    assert cover_accent(talk) is None, "a word chosen meanwhile does not turn them on"
    talk.edit({"op": "set", "accent": True})
    assert (accents(talk), cover_accent(talk)) == ([1], 0)
    talk.edit({"op": "set", "accent": False})
    talk.edit({"op": "set", "accent": None})
    assert accents(talk) == [1], "null is the ordinary"
    with pytest.raises(EditRefused):
        talk.edit({"op": "set", "accent": "ошибки"})


def test_while_accents_are_off_nobody_is_asked_to_choose_another_word(talk):
    talk.edit(hook("Три ошибки", accent="ошибки"), {"op": "set", "cover": {"text": "Мои ошибки"}})
    talk.edit({"op": "set", "accent": False})
    props = {"text": "Две неудачи"}
    assert talk.edit({"op": "change_scene", "scene": "g1", "props": props})["notes"] == []
    talk.edit({"op": "set", "accent": True})
    assert accents(talk) == [None]


@pytest.mark.parametrize(
    "edit",
    [
        {"op": "set", "accent": False},
        {"op": "change_scene", "scene": "g1", "props": {"accent": "три"}},
    ],
    ids=["turned off", "another word of the hook"],
)
def test_a_cover_somebody_looked_at_is_looked_at_again_when_its_accent_changes(talk, edit):
    talk.edit(hook("Три ошибки", accent="ошибки"), {"op": "set", "cover": {"text": "Мои ошибки"}})
    talk.edit({"op": "add_brief", "text": "выдели слово на обложке"})
    task = {"op": "add_task", "quote": "слово на обложке", "check": "look", "by": ["cover"]}
    talk.edit(task)
    talk.edit({"op": "change_task", "task": "b1", "state": "done"})
    assert talk.edit(edit)["recheck"] == ["b1"]
