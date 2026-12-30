"""The small recogniser: where its files come from, when it is taken, and what is doubted."""

import hashlib
from types import SimpleNamespace

import pytest
from disk import DATA, OTHER, Disk, lead

from reelsmaker import fetch, jobs, speech, tinyasr
from reelsmaker.project import ProjectError


def quiet(**state):
    pass


# --- its files --------------------------------------------------------------------------------


@pytest.fixture
def disk(monkeypatch):
    """The repository of the author, on this computer: every file in it is DATA."""
    server = Disk()
    checksum = hashlib.sha256(DATA).hexdigest()
    monkeypatch.setattr(tinyasr, "SOURCE", "https://files.example/")
    monkeypatch.setattr(tinyasr, "FILES", dict.fromkeys(tinyasr.FILES, (len(DATA), checksum)))
    monkeypatch.setattr(fetch, "dial", lead(server.server_port, fetch.dial))
    monkeypatch.setattr(fetch, "PAUSES", (0, 0))
    yield server
    server.shutdown()
    server.server_close()


def test_every_file_is_asked_for_in_one_named_version(disk, tmp_path):
    told = []
    assert not tinyasr.installed(tmp_path)
    tinyasr.download(tmp_path, told.append)
    assert tinyasr.installed(tmp_path)
    assert [path for path, _ in disk.asked] == [
        f"/{tinyasr.VERSION}/{name}" for name in tinyasr.FILES
    ]
    assert told == sorted(told) and told[-1] == len(DATA) * len(tinyasr.FILES)


def test_the_real_list_names_a_version_and_the_sum_of_every_file():
    """A branch instead of a version would bring another program tomorrow."""
    assert len(tinyasr.VERSION) == 40 and int(tinyasr.VERSION, 16)
    assert all(len(checksum) == 64 for _, checksum in tinyasr.FILES.values())
    assert round(sum(size for size, _ in tinyasr.FILES.values()) / 1e6) == tinyasr.MEGABYTES


def test_a_broken_line_goes_on_from_where_it_was(disk, tmp_path):
    disk.cuts = 1
    tinyasr.download(tmp_path)
    assert tinyasr.installed(tmp_path)
    assert disk.asked[1] == (disk.asked[0][0], disk.cut_at)
    assert all(tinyasr.path_of(tmp_path, name).read_bytes() == DATA for name in tinyasr.FILES)


def test_a_line_that_keeps_breaking_is_told_and_the_next_try_goes_on(disk, tmp_path):
    disk.cuts, disk.cut_at = 100, 0
    with pytest.raises(ProjectError, match="TinyASR did not come"):
        tinyasr.download(tmp_path)
    assert not tinyasr.installed(tmp_path)
    disk.cuts = 0
    tinyasr.download(tmp_path)
    assert tinyasr.installed(tmp_path)


def test_a_stop_keeps_what_has_come(disk, tmp_path):
    def stop(have):
        if have > 1_000_000:
            raise jobs.Stopped

    with pytest.raises(jobs.Stopped):
        tinyasr.download(tmp_path, stop)
    assert not tinyasr.installed(tmp_path)
    tinyasr.download(tmp_path)
    assert disk.asked[1][1] > 900_000


def test_a_file_with_another_sum_is_never_used(disk, tmp_path):
    """It is a program that will run here: other bytes of the same size are thrown away."""
    disk.data = OTHER
    with pytest.raises(ProjectError, match="damaged"):
        tinyasr.download(tmp_path)
    assert not tinyasr.installed(tmp_path)
    assert list(tinyasr.folder(tmp_path).iterdir()) == []
    disk.data = DATA
    tinyasr.download(tmp_path)
    assert tinyasr.installed(tmp_path)


def test_one_missing_file_is_brought_alone(disk, tmp_path):
    tinyasr.download(tmp_path)
    tinyasr.path_of(tmp_path, tinyasr.PROGRAM).unlink()
    assert not tinyasr.installed(tmp_path)
    disk.asked.clear()
    tinyasr.download(tmp_path)
    assert [path for path, _ in disk.asked] == [f"/{tinyasr.VERSION}/{tinyasr.PROGRAM}"]


def test_files_of_another_version_replace_the_old_ones(disk, tmp_path, monkeypatch):
    tinyasr.download(tmp_path)
    disk.data = OTHER
    fresh = (len(OTHER), hashlib.sha256(OTHER).hexdigest())
    monkeypatch.setattr(tinyasr, "FILES", dict.fromkeys(tinyasr.FILES, fresh))
    assert not tinyasr.installed(tmp_path)
    tinyasr.download(tmp_path)
    assert len(list(tinyasr.folder(tmp_path).iterdir())) == len(tinyasr.FILES)


# --- which model hears ------------------------------------------------------------------------


@pytest.fixture
def machine(monkeypatch, tmp_path):
    """What is installed, what language is spoken, and what has been downloaded."""
    here = SimpleNamespace(have=[], spoken="ru", brought=[], home=tmp_path)

    def download(name, home, tick):
        here.brought.append(name)
        here.have = [each for each in speech.MODELS if each == name or each in here.have]

    monkeypatch.setattr(speech, "installed", lambda home: list(here.have))
    monkeypatch.setattr(speech, "language_of", lambda sound, home: here.spoken)
    monkeypatch.setattr(speech, "download", download)
    monkeypatch.setattr(jobs, "_free_memory", lambda: 8000)
    here.choose = lambda lang=None, **options: jobs._model(options, lang, [], tmp_path, quiet)
    return here


@pytest.mark.parametrize(
    ("lang", "spoken", "chosen"),
    [
        ("ru", None, ("tinyasr", "ru")),
        ("en", None, ("tinyasr", "en")),
        ("ru-RU", None, ("tinyasr", "ru")),
        (None, "ru", ("tinyasr", "ru")),
        (None, "en", ("tinyasr", "en")),
        ("de", None, ("medium", "de")),
        (None, "de", ("medium", None)),  # a guess by half a minute: Whisper hears for itself
        (None, "uk", ("medium", None)),  # the model knows it, but nobody has measured how well
        (None, "", ("tinyasr", "")),
    ],
)
def test_russian_and_english_go_to_tinyasr_and_the_rest_to_whisper(machine, lang, spoken, chosen):
    machine.have, machine.spoken = ["tinyasr", "medium", "small"], spoken
    assert machine.choose(lang) == chosen
    assert machine.brought == []


def test_the_person_may_name_the_model(machine):
    machine.have = ["tinyasr", "medium", "small"]
    assert machine.choose("ru", model="small") == ("small", "ru")
    assert machine.choose(None, model="small") == ("small", None)
    with pytest.raises(speech.NoModel, match="large-v3-turbo, medium, small"):
        machine.choose("ru", model="best")
    with pytest.raises(speech.NoModel, match="hears Russian and English"):
        machine.choose("de", model="tinyasr")


def test_forty_megabytes_are_asked_for_and_not_gigabytes(machine):
    with pytest.raises(speech.NoModel) as asked:
        machine.choose()
    for part in ("40 MB", "github.com", "Ask the person", "download=true"):
        assert part in str(asked.value)
    assert "GB" not in str(asked.value)
    assert machine.brought == []
    assert machine.choose(download=True) == ("tinyasr", "ru")
    assert machine.brought == ["tinyasr"]


def test_who_has_whisper_already_is_told_how_to_do_without_a_download(machine):
    machine.have = ["small"]
    with pytest.raises(speech.NoModel, match="model=small"):
        machine.choose("ru")
    assert machine.choose("ru", model="small") == ("small", "ru")


def test_a_yes_to_the_small_model_is_no_yes_to_the_large_one(machine):
    """The person agreed to 40 MB, and then the speech turned out to be German."""
    machine.spoken = "de"
    with pytest.raises(speech.NoModel) as asked:
        machine.choose(download=True)
    assert machine.brought == ["tinyasr"]
    for part in ("'de'", "1.6 GB", "huggingface.co", "model=large-v3-turbo and download=true"):
        assert part in str(asked.value)
    assert "lang=ru" in str(asked.value), "two seconds of Russian may sound like its neighbour"
    # The same call again, as after a kill of the worker, is still no yes.
    with pytest.raises(speech.NoModel):
        machine.choose(download=True)
    assert machine.choose(model="large-v3-turbo", download=True) == ("large-v3-turbo", None)
    assert machine.brought == ["tinyasr", "large-v3-turbo"]


def test_whisper_checks_only_when_it_is_here_and_fits(machine, monkeypatch):
    assert jobs._checker(machine.home) is None
    machine.have = ["tinyasr", "large-v3-turbo", "small"]
    assert jobs._checker(machine.home) == "small"
    monkeypatch.setattr(jobs, "_free_memory", lambda: 700)
    assert jobs._checker(machine.home) is None


def test_the_hint_is_the_names_of_the_brand_and_of_the_instruction(empty):
    from reelsmaker import brand

    home = empty.project.folder.parent.parent
    brand.save(home, "kettle", {"name": "Kettle & Fern", "colors": {"primary": "#1F6F5C"}})
    assert jobs._hint(empty.project) == ""
    empty.edit({"op": "add_brief", "text": "Покажи amoCRM первой. Потом зум и telegram,"})
    empty.edit({"op": "add_brief", "text": "«Google Play» убери! Музыка тихая, адрес на Садовой."})
    empty.edit({"op": "set", "brand": "kettle"})
    assert jobs._hint(empty.project) == "Kettle & Fern, amoCRM, telegram, Google Play, Садовой"


def test_an_english_instruction_gives_only_its_names(empty):
    empty.edit({"op": "add_brief", "text": "Cut the pauses. Say Green Garden and iPhone at 5."})
    assert jobs._hint(empty.project) == "Green Garden, iPhone"


# --- two hearings -----------------------------------------------------------------------------


def heard(text: str) -> list[speech.Heard]:
    return [speech.Heard(word, i * 0.5, i * 0.5 + 0.4, 1.0) for i, word in enumerate(text.split())]


def doubted(words: list[speech.Heard]) -> list[str]:
    return [word.text for word in words if word.sure < speech.DOUBT]


@pytest.mark.parametrize(
    ("first", "second", "unsure"),
    [
        ("Скачай из эпстора сегодня.", "Скачай из Webster сегодня", ["эпстора"]),
        ("Мы открыты в понедельник", "Мы не открыты в понедельник", ["Мы", "открыты"]),
        ("Мы не открыты", "Мы открыты", ["не"]),
        ("Что-то стоит 1500 рублей", "что то стоит тысяча пятьсот рублей", []),
        ("Цена 1500 рублей", "Цена 1800 рублей", ["1500"]),
        ("Это — чайник", "это чайник", []),
        ("Вот что-то новое и ещё", "вот что то новое и уже", ["ещё"]),
        ("Вот что-то новое", "вот что новое", ["что-то"]),
        ("Кто-то один пришёл к нам", "кто пришёл к нам", ["Кто-то", "один"]),
        ("Один два", "", ["Один", "два"]),
    ],
)
def test_words_the_two_hearings_do_not_agree_about_are_doubtful(first, second, unsure):
    words = speech._compared(heard(first), heard(second))
    assert " ".join(word.text for word in words) == first
    assert doubted(words) == unsure


def test_words_the_first_hearing_lost_come_from_the_second_and_are_doubtful():
    second = heard("Первая ошибка это цена и ещё размер рамы конечно")
    first = [word for word in second if word.text not in "цена и ещё размер".split()]
    words = speech._compared(first, second)
    assert words == [
        word._replace(sure=speech.DOUBT / 2) if word not in first else word for word in second
    ]


def test_a_wrong_word_in_place_of_many_gives_way_to_them():
    second = heard("Приходи к нам в кофейню у старого моста")
    first = [*second[:2], speech.Heard("мама", 1.0, 1.4, 1.0), *second[-2:]]
    words = speech._compared(first, second)
    assert [word.text for word in words] == [word.text for word in second]


def test_nothing_is_heard_when_the_language_cannot_be_told(tmp_path):
    assert speech.hear([], [(0.1, 0.4)], tinyasr.NAME, "", tmp_path) == ([], "")


def test_a_place_left_empty_is_heard_again_together_with_what_was_said_before_it(
    monkeypatch, tmp_path
):
    """A real one: alone it stayed silent in every way of listening, and with a few seconds before
    it the words were there. Both whole hearings lose it."""
    second = 16000
    asked = []

    class Recogniser:
        def words(self, sound, language, weighed, tick, hint=""):
            asked.append((round(len(sound) / second, 1), weighed, hint))
            if len(sound) > 7 * second:
                pace = 10 * second / len(sound)
                return [
                    ("Первая", 0.5 / pace, 1.4 / pace),
                    ("ошибка", 1.5 / pace, 2.4 / pace),
                    ("Приходите", 8 / pace, 9 / pace),
                ]
            if len(sound) < 4 * second:
                return [("ошибка", 0.1, 0.4)]
            return [("ошибка", 0.1, 0.4), ("это", 3.1, 3.4), ("цена", 3.5, 3.9)]

    np = pytest.importorskip("numpy")
    monkeypatch.setattr(tinyasr, "recogniser", lambda home: Recogniser())
    words, _ = speech.hear(
        np.zeros(10 * second, np.float32),
        [(0.5, 2.4), (4.0, 5.0), (8.0, 9.0)],
        *(tinyasr.NAME, "ru", tmp_path, "Чайник"),
    )
    assert [word.text for word in words] == ["Первая", "ошибка", "это", "цена", "Приходите"]
    assert words[2].start == pytest.approx(4.1)
    assert words[4].start == pytest.approx(8.0)
    assert asked[0] == (10.0, tinyasr.CAREFUL, "Чайник")
    assert asked[1][0] == pytest.approx(10 / speech.TEMPO, abs=0.1)
    assert doubted(words) == ["это", "цена"]


def test_words_of_the_second_hearing_stand_where_they_are_said(monkeypatch, tmp_path):
    """It hears the sound a little faster, so its clock is not that of the film."""
    np = pytest.importorskip("numpy")
    phrase = [("цена", 4.0), ("и", 5.0), ("размер", 6.0), ("рамы", 7.0)]

    class Recogniser:
        def words(self, sound, language, weighed, tick, hint=""):
            if weighed == tinyasr.CAREFUL:
                return []
            pace = len(sound) / 160_000
            return [(text, at * pace, (at + 0.5) * pace) for text, at in phrase]

    monkeypatch.setattr(tinyasr, "recogniser", lambda home: Recogniser())
    sound = np.zeros(160_000, np.float32)
    words, _ = speech.hear(sound, [(4.0, 7.5)], tinyasr.NAME, "ru", tmp_path)
    assert [(word.text, round(word.start, 2)) for word in words] == phrase


def test_short_words_at_the_edges_of_a_phrase_are_words_of_it():
    """Times as they were given: "So," and "I" a moment before the voice, "is." at its end."""
    speech_heard = [(1.41, 1.7), (2.05, 2.98), (3.81, 4.74)]
    said = [("So,", 1.36, 1.4), ("is", 2.0, 2.04), ("it", 2.32, 2.48), ("recording?", 2.48, 3.0)]
    said += [("I", 3.76, 3.8), ("think", 4.08, 4.12), ("it", 4.4, 4.44), ("is.", 4.72, 4.76)]
    words = [speech.Heard(*word, 1.0) for word in said]
    assert speech.unowned(speech_heard, words) == []
    assert speech.unowned(speech_heard, words[:4]) == [(3.81, 4.74)]
