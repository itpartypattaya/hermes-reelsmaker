"""Names as their owners write them, and ordinary words that only sound like names."""

import re

import pytest

from reelsmaker import spelling


def written(text: str, lang: str = "ru", **more) -> str:
    """The text with everything replaced that the code replaces by itself."""
    words = text.split()
    for one in reversed(spelling.found(words, lang, **more)):
        if one.sure:
            words[one.lo : one.hi] = [one.text]
    return " ".join(words)


def asked(text: str, lang: str = "ru", **more) -> list[str]:
    return [one.text for one in spelling.found(text.split(), lang, **more) if not one.sure]


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("Скачай программу из Эпстара.", "Скачай программу из App Store."),
        ("Скачай из эпстора, а потом в телеграм.", "Скачай из App Store, а потом в Telegram."),
        ("Выложил в Фейсбуке и в ютубе", "Выложил в Facebook и в YouTube"),
        ("Чат джи пи ти написал текст", "ChatGPT написал текст"),
        ("чат-джипити и чат GPT", "ChatGPT и ChatGPT"),
        ("«Гугл доксы» удобнее", "«Google Docs» удобнее"),
        ("Сняли пять рилсов и шортсы", "Сняли пять Reels и Shorts"),
        ("Макет в фигме, без фигмы никак", "Макет в Figma, без Figma никак"),
        ("Про илона маска и Элону Маску", "Про Илона Маска и Илону Маску"),
        ("говорили с павлом дуровым", "говорили с Павлом Дуровым"),
        ("пост андрея карпаты про сергея брина", "пост Андрея Карпаты про Сергея Брина"),
        ("канал дурова", "канал Дурова"),
        ("встреча с марком цукербергом", "встреча с Марком Цукербергом"),
        ("письмо Илье Суцкеверу", "письмо Илье Суцкеверу"),
        ("два офера на лэндинге", "два оффера на лендинге"),
        ("Открой чат. Джипити ответит", "Открой чат. GPT ответит"),  # two sentences
        ("Заявки из яндекса", "Заявки из Яндекса"),
        ("битрикс двадцать четыре", "Битрикс24"),
        ("эй би тест", "A/B-тест"),
        ("пишу в клод коде и в Claude Code", "пишу в Claude Code и в Claude Code"),
        ("Chat gpt уже открыт", "ChatGPT уже открыт"),
    ],
)
def test_a_name_is_written_as_its_owner_writes_it(said, shown):
    assert written(said) == shown


@pytest.mark.parametrize(
    "said",
    [
        "Навёл зум на лицо",
        "Поставь знак тильда перед числом",
        "Поставил курсор в начало строки",
        "Гроза над озоном и озоновый слой",
        "Убери музыку, уберу и я, уберите всё",
        "Маска для лица, маску надень",
        "Чат. Джи, пи и ти это буквы",  # sentences and lists are not names
        "Клод Моне писал кувшинки",
        "Питон проглотил кролика",
        "Лама жуёт траву на лугу",
        "Купили новые айфоны и отправили имейлы",
        "Найти айтишника в штат",
        "Вишу на телефоне, слаще мёда, вордовский файл",
        "Мета-анализ и метафора",
        "В контактах телефона",
        "Остаёмся в контакте с клиентами",
        "Премьер про реформы, а канва про любовь",
        "Докер в порту и букинг артистов",
    ],
)
def test_ordinary_words_are_left_alone(said):
    assert written(said) == said


def test_a_word_with_two_meanings_is_a_question():
    assert asked("Созвон в зуме, сайт на тильде.") == ["Zoom,", "Tilda."]
    assert asked("Пишите нам в контакте") == ["ВКонтакте"]
    assert asked("The clouds are linked in a chain", "en") == ["LinkedIn"]


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("Потом открой чат в GPT и задай вопрос", "ChatGPT"),
        ("Скачайте приложение в Webster или на сайте", "App Store"),
        ("Маркетолог сделал IB-тест для рассылки", "A/B-тест"),
        ("В наушине лежит план на месяц", "Notion"),
    ],
)
def test_what_tinyasr_makes_of_a_name_is_asked_about(said, name):
    """Heard so again and again, and it may also be just what was said."""
    assert asked(said) == [name]
    assert written(said) == said


def test_the_instruction_answers_the_question():
    said = "Созвон в зуме, сайт на тильде"
    assert written(said, instruction="Ролик про Zoom и Tilda") == "Созвон в Zoom, сайт на Tilda"
    assert written(said, instruction="Расскажи, как мы делаем сайт на Тильде") == (
        "Созвон в зуме, сайт на Tilda"
    )
    assert asked("Клод Моне", instruction="Покажи картину Клода Моне") == ["Claude"]


def test_the_name_of_the_brand_is_never_rewritten():
    assert written("Кофейня гугл рада вам", brand="Гугл") == "Кофейня гугл рада вам"
    assert asked("Парфюм клод и зум", brand="Клод") == ["Zoom"]


def test_the_words_of_the_person_go_before_the_lists():
    own = {"Кофейня №1": ["кофейня номер один"], "ютуб": ["ютуб", "ютюб"], "Зум": ["=зум"]}
    said = "Кофейня номер один, наш ютуб и ютюб, зум"
    assert written(said, own=own) == "Кофейня №1, наш ютуб и ютуб, Зум"
    lesson = {"Учёба Онлайн": ["учёба онлайн"]}
    assert written("наша учеба онлайн", own=lesson) == "наша Учёба Онлайн"
    assert written("Грин гарден открыт", "de", own={"Green Garden": ["грин гарден"]}) == (
        "Green Garden открыт"
    )


def test_all_names_in_russian_or_as_they_are_heard():
    said = "В Instagram и в инстаграме, скачай из App Store, чат джи пи ти"
    assert written(said, mode="russian") == (
        "В Инстаграм и в Инстаграме, скачай из Апп Стор, ЧатГПТ"
    )
    assert written(said, mode="heard") == said
    assert written("Навёл зум, поставил курсор", mode="russian") == "Навёл зум, поставил курсор"
    assert asked("Навёл зум", mode="russian") == ["Зум"]
    assert written("про элона маска", mode="russian") == "про Илона Маска"


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("I asked chat gpt about it.", "I asked ChatGPT about it."),
        ("Download it from the app store", "Download it from the App Store"),
        ("I met elon musk, really", "I met Elon Musk, really"),
        ("I phone my mother every day", "I phone my mother every day"),
        ("The link is linked in the description", "The link is linked in the description"),
        ("A cloud over the canvas", "A cloud over the canvas"),
        ("Get to the power point in the photo shop", "Get to the power point in the photo shop"),
        ("I google the eleven labs", "I google the eleven labs"),
    ],
)
def test_english(said, shown):
    assert written(said, "en") == shown


@pytest.mark.parametrize(
    ("said", "lang"),
    [
        ("As a I think so.", "en"),
        ("It was a I guess.", "en"),
        ("We open a I mean we close", "en"),
        ("What's app doing here?", "en"),
        ("See you tube is broken", "en"),
        ("The cap cut my finger", "en"),
        ("We stopped mid journey", "en"),
        ("Hey Gen how are you", "en"),
        ("Put your face book down", "en"),
        ("И письмо, и мейл пришли вчера", "ru"),
        ("Ну а и потом а б сделал", "ru"),
    ],
)
def test_a_stumble_or_short_common_words_do_not_add_up_to_a_name(said, lang):
    """Nobody stumbles in documents, and in live speech everybody does."""
    assert written(said, lang) == said


def test_a_language_without_a_list_is_left_alone():
    assert spelling.found("ich bin in telegram".split(), "de") == []
    assert spelling.found("телеграм".split(), None) == []


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_the_lists_are_whole(lang):
    """A person edits them by hand: a slip has to be seen here and not in somebody's reel."""
    seen: dict[str, str] = {}
    for entry in spelling.entries(lang):
        assert entry.name and (entry.sure or entry.ask), entry
        for form in entry.sure + entry.ask:
            assert form == form.lower().replace("ё", "е") and "  " not in form, form
            assert seen.setdefault(form.lstrip("="), entry.name) == entry.name, form
            assert re.fullmatch(r"=?[a-zа-я0-9]+([ '][a-zа-я0-9]+)*", form), form


def test_an_editor_that_trims_the_ends_of_lines_does_no_harm(tmp_path, monkeypatch):
    (tmp_path / "ru.tsv").write_text("# x\n\nKettle\t\tbrand\tкеттл\n", encoding="utf-8")
    monkeypatch.setattr(spelling, "LISTS", tmp_path)
    spelling.entries.cache_clear()
    try:
        assert spelling.entries("ru") == (spelling.Entry("Kettle", "", ("кеттл",), ()),)
    finally:
        spelling.entries.cache_clear()
