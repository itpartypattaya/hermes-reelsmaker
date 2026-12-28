"""The offered cut, and the edges of words by the sound. Speech is generated, never recorded."""

import pytest

from reelsmaker import cutting
from reelsmaker.ops import edit

np = pytest.importorskip("numpy", reason="edges need numpy, it comes with faster-whisper")

from reelsmaker.speech import RATE, Heard, edges, loudness, missed, widened  # noqa: E402


def say(bench, *said: tuple[str, float]):
    """A source with these phrases, each followed by so many seconds of silence."""
    words, at = [], 0.2
    for phrase, silence in said:
        for text in phrase.split():
            words.append((text, at, at + 0.3))
            at += 0.3
        at += silence
    transcript = bench.project.write_transcript(words)
    source = {"op": "add_source", "file": "sources/a.mp4", "sha256": "a" * 64, "kind": "video"}
    bench.edit({**source, "frames": int(at * 30) + 30, "transcript": transcript})
    return bench.project.transcript(transcript)


def test_the_offer_works_as_it_is_and_cuts_only_the_earlier_take(empty):
    words = say(
        empty,
        ("Курс стоит 1500 рублей", 1.0),
        ("Курс стоит 1500 рублей в месяц", 0.1),
        ("Звоните завтра", 0.5),
    )
    offer = cutting.offer("s1", words, "ru")
    edit(empty.project, empty.reel.rev, "agent", offer["edits"])
    assert empty.clips() == ["c1:w5-w12"]
    assert [take["text"] for take in offer["cut"]] == ["Курс стоит 1500 рублей"]


def test_takes_with_another_price_are_asked_about_and_both_stay(empty):
    words = say(empty, ("Курс стоит 1500 рублей", 1.0), ("Курс стоит 1800 рублей", 0.5))
    offer = cutting.offer("s1", words, "ru")
    edit(empty.project, empty.reel.rev, "agent", offer["edits"])
    assert empty.clips() == ["c1:w1-w4", "c2:w5-w8"]
    assert offer["cut"] == []
    assert [pair["differ"] for pair in offer["ask"]] == [[["1500", "1800"]]]


def test_three_takes_leave_the_last_one(empty):
    words = say(empty, *[("Приходите на урок", 0.8)] * 3)
    edit(empty.project, 2, "agent", cutting.offer("s1", words, "ru")["edits"])
    (left,) = empty.clips()
    assert left.endswith(":w7-w9")


def test_repeats_in_the_middle_are_cut_each_in_its_place(empty):
    words = say(
        empty,
        ("Сегодня о школе", 0.8),
        ("Набрали пять групп", 0.8),
        ("Набрали пять групп", 0.8),
        ("Открыли второй зал", 0.8),
        ("Открыли второй зал", 0.8),
        ("Приходите", 0.8),
    )
    edit(empty.project, 2, "agent", cutting.offer("s1", words, "ru")["edits"])
    said = [clip.split(":")[1] for clip in empty.clips()]
    assert said == ["w1-w3", "w7-w9", "w13-w15", "w16-w16"]


def test_offers_for_two_files_read_before_any_edit_do_not_mix(empty):
    """Both are read first and applied together: each cuts its own words, not those of the other."""
    first = say(empty, ("Привет друзья", 0.8), ("Сегодня про окна", 0.8))
    words = [("Цена", 0, 0.4), ("прежняя", 0.4, 0.9), ("Цена", 2, 2.4), ("прежняя", 2.4, 2.9)]
    second = empty.project.write_transcript(words)
    source = {"op": "add_source", "file": "sources/b.mp4", "sha256": "b" * 64, "kind": "video"}
    empty.edit({**source, "frames": 120, "transcript": second})
    offers = [
        cutting.offer("s1", first, "ru"),
        cutting.offer("s2", empty.project.transcript(second), "ru"),
    ]
    empty.edit(*offers[0]["edits"], *offers[1]["edits"])
    said = [(clip["src"], clip["from"], clip["to"]) for clip in empty.reel.data["clips"]]
    assert said == [("s1", "w1", "w2"), ("s1", "w3", "w5"), ("s2", "w3", "w4")]


def test_an_offer_does_not_touch_a_pause_given_back_in_another_file(empty):
    first = say(empty, ("Привет друзья", 1.5), ("Сегодня про окна", 0.8))
    empty.edit(*cutting.offer("s1", first, "ru")["edits"])
    empty.edit({"op": "join", "clip": "c1"})
    second = empty.project.write_transcript([("Цена", 0, 0.4), ("прежняя", 0.4, 0.9)])
    source = {"op": "add_source", "file": "sources/b.mp4", "sha256": "b" * 64, "kind": "video"}
    empty.edit({**source, "frames": 60, "transcript": second})
    empty.edit(*cutting.offer("s2", empty.project.transcript(second), "ru")["edits"])
    assert empty.clips()[0] == "c1:w1-w5"


def test_an_offer_for_a_second_file_joins_the_reel_at_the_end(talk):
    words = [("Раз", 0.1, 0.4), ("два", 0.4, 0.9)]
    transcript = talk.project.write_transcript(words)
    talk.edit({"op": "set_transcript", "src": "s2", "transcript": transcript})
    offer = cutting.offer("s2", talk.project.transcript(transcript), "ru")
    talk.edit(*offer["edits"])
    assert talk.clips()[-1] == "c2:w1-w2"


# --- edges ------------------------------------------------------------------------------------


def tone(*parts: tuple[float, float, float], length: float) -> np.ndarray:
    """Noise bursts (start, end, loudness) over a quiet room."""
    rng = np.random.default_rng(7)
    sound = rng.normal(0, 0.0004, int(length * RATE))
    for start, end, level in parts:
        a, b = int(start * RATE), int(end * RATE)
        sound[a:b] += rng.normal(0, level, b - a)
    return sound.astype(np.float32)


def test_a_cut_stands_at_the_sound_however_wrong_the_recogniser_is():
    """Real errors of Whisper: the first word begins 0.35 s early, the last one ends 0.3 s late."""
    sound = tone((1.0, 2.0, 0.1), (3.0, 4.0, 0.1), length=5)
    heard = [
        Heard("раз", 0.65, 1.5, 1),
        Heard("два", 1.5, 2.3, 1),
        Heard("три", 2.6, 3.5, 1),
        Heard("четыре", 3.5, 4.3, 1),
    ]
    got = edges(heard, [(1.0, 2.0), (3.0, 4.0)], loudness(sound), 150)
    # The sound is whole and no more than two frames of silence stay beside it.
    for (first, last), (start, end) in (
        ((got[0][0], got[1][1]), (30, 60)),
        ((got[2][0], got[3][1]), (90, 120)),
    ):
        assert start - 2 <= first < start
        assert end < last <= end + 2


def test_a_quiet_ending_outside_the_detector_is_not_cut_off():
    """A final "s": the detector stops at 2.0 s, the sound goes on until 2.15."""
    sound = tone((1.0, 2.0, 0.1), (2.0, 2.15, 0.02), (3.0, 4.0, 0.1), length=5)
    speech = [(1.0, 2.0), (3.0, 4.0)]
    first, _ = widened(speech, loudness(sound))
    assert first[1] == pytest.approx(2.15, abs=0.05)
    heard = [Heard("вопрос", 1.0, 2.0, 1), Heard("ответ", 3.0, 4.0, 1)]
    assert edges(heard, speech, loudness(sound), 150)[0][1] >= 2.15 * 30


def test_running_words_are_divided_at_the_quietest_moment():
    sound = tone((1.0, 1.5, 0.1), (1.54, 2.0, 0.1), length=3)
    heard = [Heard("раз", 1.0, 1.45, 1), Heard("два", 1.45, 2.0, 1)]
    (_, last), (first, _) = edges(heard, [(1.0, 2.0)], loudness(sound), 90)
    assert last == first
    assert 1.5 <= last / 30 <= 1.54


def test_speech_that_nobody_recognised_is_not_taken_for_a_pause():
    """Between the two words somebody says a second of something: only the silence may go."""
    sound = tone((1, 2, 0.1), (2.4, 3.4, 0.1), (4.4, 5, 0.1), length=6)
    heard = [Heard("раз", 1, 2, 1), Heard("два", 4.4, 5, 1)]
    (_, last), (first, _) = edges(heard, [(1, 2), (2.4, 3.4), (4.4, 5)], loudness(sound), 180)
    assert last >= round(3.4 * 30)
    assert first <= round(4.4 * 30)


def test_every_word_gets_a_frame_even_when_the_recogniser_gives_it_no_time():
    heard = [Heard(str(i), 1.0, 1.0, 1) for i in range(5)]
    got = edges(heard, [(1.0, 1.1)], loudness(tone((1.0, 1.1, 0.1), length=2)), 60)
    free = 0
    for first, last in got:
        assert free <= first < last <= 60
        free = last


def test_a_swallowed_phrase_is_seen_by_its_length():
    """The words of one phrase stretched over two: too few letters for so much sound."""
    speech = [(0, 1.5), (2, 3.5), (4, 5.5), (6, 7.5)]
    words = [Heard("приходите", 0.1, 0.7, 1), Heard("завтра", 0.7, 1.4, 1)]
    words += [Heard("звоните", 2.1, 2.7, 1), Heard("вечером", 2.7, 3.4, 1)]
    words += [Heard("да", 4.1, 5.4, 1)]
    assert missed(speech, words) == [(4, 5.5), (6, 7.5)]
