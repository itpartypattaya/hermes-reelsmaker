"""The instruction of the person: kept word for word, split into tasks, checked again."""

from __future__ import annotations

import pytest
from conftest import words

from reelsmaker.ops import EditRefused

TEXT = "В начале фото вывески. Не длиннее 40 секунд!\nВ конце — «адрес», Пляжная 12 📍"


def task(quote: str, check: str = "look", **more) -> dict:
    return {"op": "add_task", "quote": quote, "check": check, **more}


def states(bench) -> dict[str, str]:
    return {item["id"]: item["state"] for item in bench.reel.data["brief"]["tasks"]}


def test_instruction_is_kept_word_for_word_and_grows(empty):
    empty.edit({"op": "add_brief", "text": TEXT})
    empty.edit({"op": "add_brief", "text": "  И музыку потише  "})
    assert empty.reel.data["brief"]["text"] == f"{TEXT}\n\n  И музыку потише  "


def test_pieces_of_the_instruction_without_a_task_are_visible(empty):
    assert empty.reel.brief_gaps() == []
    empty.edit({"op": "add_brief", "text": TEXT})
    assert empty.reel.brief_gaps() == [TEXT]
    empty.edit(task("В начале фото вывески"), task("«адрес», Пляжная 12"))
    # The dot, the pin and the line break between quotes are not instructions.
    assert empty.reel.brief_gaps() == [". Не длиннее 40 секунд!\nВ конце —"]
    empty.edit(task("Не длиннее 40 секунд", "code"), task("В конце"))
    assert empty.reel.brief_gaps() == []
    empty.edit({"op": "add_brief", "text": "Музыку потише"})
    # A piece is shown as it was written, with whatever stands next to it.
    assert empty.reel.brief_gaps() == ["📍\n\nМузыку потише"]
    empty.edit({"op": "remove_task", "task": "b1"})
    assert empty.reel.brief_gaps() == ["В начале фото вывески.", "📍\n\nМузыку потише"]


@pytest.mark.parametrize(
    ("text", "quotes", "left"),
    [
        # An agent quotes what is asked for, and the number of the point stays outside.
        (
            "По порядку: 1. В начале вывеска. 2. Паузы короче. 3. В конце адрес",
            ["В начале вывеска.", "Паузы короче.", "В конце адрес"],
            ["По порядку:"],
        ),
        (
            "1. В начале вывеска\n2. Паузы короче\n3. В конце адрес",
            ["В начале вывеска", "Паузы короче"],
            ["В конце адрес"],
        ),
        (
            "1) вывеска; 2) паузы короче; 3) адрес",
            ["вывеска", "паузы короче", "адрес"],
            [],
        ),
        ("а) вывеска\nб) паузы короче", ["вывеска", "паузы короче"], []),
        ("1️⃣ Вывеска 2️⃣ Паузы короче", ["Вывеска", "Паузы короче"], []),
        ("Сделай так.\n1. Вывеска первой", ["Сделай так", "Вывеска первой"], []),
        ("- 1. Вывеска\n- 2. Паузы короче", ["Вывеска", "Паузы короче"], []),
        ("1.Вывеска\n2.Паузы короче", ["Вывеска", "Паузы короче"], []),
        # The list goes on in the next message.
        ("1. Вывеска\n\n2. Паузы короче", ["Вывеска", "Паузы короче"], []),
        ("По порядку 1) вывеска 2) паузы короче", ["По порядку", "вывеска", "паузы короче"], []),
        ("1. Можно титр? 2. Паузы короче", ["Можно титр?", "Паузы короче"], []),
        # Between words that nobody has taken up a number stays: the piece is as it was written.
        ("Начни. 1. Вывеска. 2. Паузы короче", ["Начни"], ["Вывеска. 2. Паузы короче"]),
        # A number that says something is no marker, whatever stands behind it.
        ("Не длиннее 40. Музыку тише", ["Не длиннее", "Музыку тише"], ["40."]),
        ("Длина: 40. Музыку тише", ["Длина", "Музыку тише"], [": 40."]),
        ("Сцен: 1. Людей: 2. Музыку тише", ["Сцен", "Людей", "Музыку тише"], [": 1.", ": 2."]),
        ("Сколько сцен? 3. Сколько людей? 4.", ["Сколько сцен", "Сколько людей"], ["? 3.", "? 4."]),
        (
            "Сколько сцен?\n3.\nА людей?\n4. Тише",
            ["Сколько сцен", "А людей"],
            ["?\n3.", "?\n4. Тише"],
        ),
        ("Титр (кадр 1) и (кадр 2) тише", ["Титр (кадр", "и (кадр", "тише"], ["1)", "2)"]),
        # A list stands before it, and still this is an answer, not the third point.
        (
            "1. Титр\n2. Паузы короче\nГромкость: 3. Голос оставь",
            ["Титр", "Паузы короче", "Громкость", "Голос оставь"],
            [": 3."],
        ),
        (
            "1. Titles\n2. Shorter pauses\nHow many scenes? 3. Keep the voice",
            ["Titles", "Shorter pauses", "How many scenes", "Keep the voice"],
            ["? 3."],
        ),
        (
            "1. Оставь дубли 1, 2. Остальные убери\n2. Музыку тише",
            ["Оставь дубли", "Остальные убери", "Музыку тише"],
            ["1, 2."],
        ),
        (
            "1. Вывеска\n2. Титр: 3. 2. 1. Поехали",
            ["Вывеска", "Титр", "Поехали"],
            [": 3. 2. 1."],
        ),
        # Of another list, in the middle of a sentence.
        (
            "Как в пункте 2) тогда, а 3) не надо",
            ["Как в пункте", "тогда, а", "не надо"],
            ["2)", "3)"],
        ),
        ("Вариант а) сюда и б) туда", ["Вариант", "сюда и", "туда"], ["а)", "б)"]),
        ("1.mp4 в начало, 2.mp4 в конец", ["в начало", "в конец"], ["1.mp4", ", 2.mp4"]),
        ("1.MOV в начало, 2.MOV в конец", ["в начало", "в конец"], ["1.MOV", ", 2.MOV"]),
        ("İ) Titles\nB) Pauses", ["Titles", "Pauses"], ["İ)", "B)"]),
        ("Титр: 2027\nМузыку тише", ["Титр", "Музыку тише"], [": 2027"]),
        ("Ускорь в\n1.5 раза", ["Ускорь в"], ["1.5 раза"]),
        ("Какой длины?\n40. Музыку тише", ["Какой длины", "Музыку тише"], ["?\n40."]),
    ],
)
def test_the_number_of_a_point_is_not_an_instruction(empty, text, quotes, left):
    empty.edit({"op": "add_brief", "text": text}, *(task(quote) for quote in quotes))
    assert empty.reel.brief_gaps() == left


def test_the_place_of_a_piece_is_its_own_when_the_same_word_stands_earlier(empty):
    text = "1. Оставь логотип 📍\n2. логотип"
    empty.edit({"op": "add_brief", "text": text}, task("Оставь логотип"))
    assert empty.reel.brief_gaps() == ["логотип"]
    start, end = empty.reel.gap_places()[0]
    assert (text[start:end], start) == ("логотип", text.rindex("логотип"))


@pytest.mark.parametrize("quote", ["фото вывесок", "в начале", "", "  ", "начал" + "ь"])
def test_quote_that_is_not_in_the_instruction_is_refused(empty, quote):
    empty.edit({"op": "add_brief", "text": TEXT})
    with pytest.raises(EditRefused, match="exactly"):
        empty.edit(task(quote))


def test_quote_that_fits_two_places_is_refused(empty):
    empty.edit({"op": "add_brief", "text": "добавь фото, потом ещё раз добавь фото"})
    with pytest.raises(EditRefused, match="more than once"):
        empty.edit(task("добавь фото"))
    empty.edit(task("добавь фото, потом"))
    assert empty.reel.brief_gaps() == ["ещё раз добавь фото"]


def test_the_same_message_is_kept_once(empty):
    """An agent that opens the reel again sends the instruction again. Two of it would leave no
    quote that stands in one place."""
    empty.edit({"op": "add_brief", "text": TEXT})
    empty.edit({"op": "add_brief", "text": "Музыку потише"})
    for again in (TEXT, f" {TEXT}\n", "Музыку потише"):
        assert empty.edit({"op": "add_brief", "text": again})["unchanged"]
    assert empty.reel.data["brief"]["text"] == f"{TEXT}\n\nМузыку потише"
    empty.edit({"op": "add_brief", "text": "Музыку"})
    assert empty.reel.data["brief"]["text"].endswith("\n\nМузыку"), "a part is another message"


def test_a_name_that_does_not_exist_is_left_out_and_the_marks_stay(talk):
    """Live agents point at a source, "s2". One such name refused the marks of all the points."""
    talk.edit(
        {"op": "add_brief", "text": TEXT},
        task("В начале фото вывески", by=["s3", "c1"]),
        task("Не длиннее 40 секунд", "code"),
    )
    answer = talk.edit(
        {"op": "change_task", "task": "b1", "state": "done", "by": ["s2", "c1", "c77"]},
        {"op": "change_task", "task": "b2", "state": "done"},
    )
    assert states(talk) == {"b1": "done", "b2": "done"}
    assert talk.reel.data["brief"]["tasks"][0]["by"] == ["c1"]
    assert "s2, c77" in answer["changes"][0]["text"]


def test_the_music_named_by_its_file_is_the_music_of_the_reel(talk):
    """An agent pointed at "s4", as it names every file, and the mark pointed at nothing then: any
    cut sent the point about the music back for a look."""
    song = {"op": "add_source", "kind": "music", "file": "sources/a.mp3", "sha256": "d" * 64}
    talk.edit(
        {**song, "frames": 900},
        {**song, "file": "sources/b.mp3", "sha256": "e" * 64, "frames": 900},
        {"op": "set", "music": {"src": "s4"}},
        {"op": "add_brief", "text": "Тихая музыка"},
        task("Тихая музыка", by=["s4"], state="done"),
    )
    assert talk.reel.data["brief"]["tasks"][0]["by"] == ["music"]
    cut = {"op": "cut", "clip": "c1", "from": "w1", "to": "w2"}
    assert "b1" not in talk.edit(cut).get("recheck", []), "a cut does not touch the music"
    assert "b1" in talk.edit({"op": "set", "music": {"src": "s5"}})["recheck"]
    mark = {"op": "change_task", "task": "b1", "state": "done", "by": ["s4"]}
    assert "s4" in talk.edit(mark)["changes"][0]["text"], "another song plays now"
    assert talk.reel.data["brief"]["tasks"][0]["by"] == []


def test_a_film_whose_sound_is_the_music_is_the_music_only_while_nobody_sees_it(talk):
    talk.edit(
        {"op": "set", "music": {"src": "s2"}},
        {"op": "add_brief", "text": "Тихая музыка"},
        task("Тихая музыка", by=["s2"], state="done"),
    )
    assert talk.reel.data["brief"]["tasks"][0]["by"] == ["music"]
    talk.edit({"op": "add_clip", "src": "s2", "in": 0, "out": 60, "after": "start"})
    talk.edit({"op": "change_task", "task": "b1", "state": "done", "by": ["s2"]})
    assert talk.reel.data["brief"]["tasks"][0]["by"] == [], "the picture or the sound?"
    (seen,) = [each["id"] for each in talk.reel.data["clips"] if each["src"] == "s2"]
    mark = {"op": "change_task", "task": "b1", "state": "done", "by": ["s2"]}
    talk.edit({"op": "cut", "clip": seen}, mark)
    assert talk.reel.data["brief"]["tasks"][0]["by"] == ["music"], "its picture is cut out"


def test_a_film_seen_only_over_words_that_are_cut_out_is_the_music_again(talk):
    talk.edit(
        {"op": "set", "music": {"src": "s2"}},
        {"op": "add_insert", "src": "s2", "in": 0, "out": 30, "at": words("c1", 8, 10)},
        {"op": "add_brief", "text": "Тихая музыка"},
        task("Тихая музыка", by=["s2"], state="done"),
    )
    assert talk.reel.data["brief"]["tasks"][0]["by"] == [], "the picture or the sound?"
    talk.edit({"op": "cut", "clip": "c1", "from": "w8", "to": "w10"})
    talk.edit({"op": "change_task", "task": "b1", "state": "done", "by": ["s2"]})
    assert talk.reel.data["brief"]["tasks"][0]["by"] == ["music"]


def test_failed_task_needs_a_reason_and_a_task_points_at_real_things(talk):
    talk.edit({"op": "add_brief", "text": TEXT}, task("В начале фото вывески"))
    with pytest.raises(EditRefused, match="reason"):
        talk.edit({"op": "change_task", "task": "b1", "state": "failed"})
    talk.edit({"op": "change_task", "task": "b1", "state": "failed", "why": "фото не дошло"})
    talk.edit({"op": "change_task", "task": "b1", "state": "done", "by": ["c1", "music"]})
    assert "why" not in talk.reel.data["brief"]["tasks"][0]


@pytest.fixture
def briefed(talk):
    """A photo first, a scene on w8-w10, an address at the end; every task is done."""
    talk.edit(
        {"op": "add_clip", "src": "s3", "out": 60, "after": "start"},
        {"op": "add_scene", "type": "hook", "at": words("c1", 8, 10), "props": {"text": "Цена"}},
        {"op": "add_scene", "type": "cta", "at": "end", "props": {"text": "Приходи"}},
        {"op": "add_brief", "text": "Фото первым. Не длиннее 40 с. Список про цену. Адрес в конце"},
        task("Фото первым", by=["c2"], state="done"),
        task("Не длиннее 40 с", "code", state="done"),
        task("Список про цену", "person", by=["g1"], state="done"),
        task("Адрес в конце", by=["g2"], state="done"),
    )
    assert set(states(talk).values()) == {"done"}
    return talk


@pytest.mark.parametrize(
    ("change", "again"),
    [
        # The length (b2) is checked by code, for free, after any change. The others only when
        # their own clip or scene changed or got other neighbours. The first cut divides the last
        # clip, so the card at the end (b4) follows another one.
        ({"op": "cut", "clip": "c1", "from": "w8", "to": "w9"}, ["b2", "b3", "b4"]),
        ({"op": "cut", "clip": "c1", "from": "w1", "to": "w2"}, ["b2"]),
        ({"op": "move", "clip": "c2", "after": "end"}, ["b1", "b2", "b4"]),
        ({"op": "change_scene", "scene": "g2", "props": {"text": "Пляжная"}}, ["b2", "b4"]),
        ({"op": "remove_scene", "scene": "g1"}, ["b2", "b3"]),
        ({"op": "set", "music": {"file": "music/a.mp3"}}, ["b2"]),
        ({"op": "set", "layout": "framed"}, ["b1", "b2", "b3", "b4"]),
        ({"op": "add_brief", "text": "Спасибо"}, []),
    ],
    ids=lambda value: value["op"] if isinstance(value, dict) else None,
)
def test_edit_sends_the_tasks_it_touches_back_for_a_check(briefed, change, again):
    answer = briefed.edit(change)
    marked = [name for name, state in states(briefed).items() if state == "recheck"]
    assert marked == again
    assert sorted(answer["recheck"]) == again


def test_a_task_about_the_colour_is_checked_again_when_one_clip_goes_its_own_way(briefed):
    done = {"op": "change_task", "task": "b1", "state": "done", "by": ["color"]}
    briefed.edit({"op": "set", "color": {"warmth": 20}}, done)
    answer = briefed.edit({"op": "look", "clip": "c1", "color": {"warmth": 0}})
    assert "b1" in answer["recheck"], "the warmth that was asked for is gone there"


def test_task_checked_in_the_same_batch_after_the_edit_stays_checked(briefed):
    answer = briefed.edit(
        {"op": "cut", "clip": "c1", "from": "w8", "to": "w9"},
        {"op": "change_task", "task": "b3", "state": "done"},
    )
    assert states(briefed)["b3"] == "done"
    assert states(briefed)["b2"] == "recheck"
    assert answer["recheck"] == ["b2", "b4"]


def test_what_the_person_has_agreed_to_is_not_checked_again(briefed):
    done = {"op": "change_task", "task": "b1", "state": "done", "by": []}
    briefed.edit({**done, "agreed": True}, {**done, "task": "b2"})
    briefed.edit({"op": "cut", "clip": "c1", "from": "w6", "to": "w9"})
    assert (states(briefed)["b1"], states(briefed)["b2"]) == ("done", "recheck")
    briefed.edit({"op": "undo"})
    assert states(briefed)["b1"] == "done"


def test_a_yes_of_the_person_outlives_the_marks_of_the_agent(briefed):
    """The agent marks all the points in one batch, those the person has closed among them."""
    done = {"op": "change_task", "task": "b1", "state": "done", "by": []}
    briefed.edit({**done, "agreed": True})
    briefed.edit(done)
    briefed.edit({"op": "cut", "clip": "c1", "from": "w6", "to": "w9"})
    assert states(briefed)["b1"] == "done"
    briefed.edit({**done, "state": "failed", "why": "нет фото"})
    briefed.edit(done)
    briefed.edit({"op": "undo"})
    assert states(briefed)["b1"] == "recheck", "the yes was not to what stands there since"


def test_a_point_that_is_not_needed_any_more_is_no_gap_and_no_work(briefed):
    gaps = briefed.reel.brief_gaps()
    briefed.edit({"op": "change_task", "task": "b1", "state": "skipped"})
    briefed.edit({"op": "cut", "clip": "c1", "from": "w6", "to": "w9"})
    assert states(briefed)["b1"] == "skipped"
    assert briefed.reel.brief_gaps() == gaps


@pytest.mark.parametrize("closed", [{"state": "done", "agreed": True}, {"state": "skipped"}])
def test_a_point_closed_by_the_person_is_open_again_with_other_words(briefed, closed):
    briefed.edit({"op": "change_task", "task": "b1", **closed})
    briefed.edit({"op": "change_task", "task": "b1", "quote": "Фото первым", "by": ["c2"]})
    assert states(briefed)["b1"] == closed["state"], "the same words"
    briefed.edit({"op": "change_task", "task": "b1", "quote": "Фото"})
    assert states(briefed)["b1"] == "todo"
    assert "agreed" not in briefed.reel.data["brief"]["tasks"][0]
