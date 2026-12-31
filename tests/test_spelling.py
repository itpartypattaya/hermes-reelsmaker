"""Names as their owners write them, and ordinary words that only sound like names."""

import os
import re
import subprocess
import sys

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


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("Созвонимся в зуме, сайт на тильде.", "Созвонимся в Zoom, сайт на Tilda."),
        ("Заказал на озоне чехол", "Заказал на Ozon чехол"),
        ("Слак и зум", "Slack и Zoom"),  # beside another name
        ("Потом открой чат в GPT и задай вопрос", "Потом открой ChatGPT и задай вопрос"),
        ("Скачайте приложение в Webster", "Скачайте приложение в App Store"),
        ("Маркетолог сделал IB-тест", "Маркетолог сделал A/B-тест"),
        ("Пиши мне в телеграмме, я в телеграмм", "Пиши мне в Telegram, я в Telegram"),
        ("Подпишись, ссылка из телеграммы", "Подпишись, ссылка из Telegram"),
        ("Прислали офер, а этот офер хорош", "Прислали оффер, а этот оффер хорош"),
    ],
)
def test_the_words_around_tell_that_it_is_a_name(said, shown):
    assert written(said) == shown
    assert asked(said) == []


@pytest.mark.parametrize(
    "said",
    [
        "Навёл зум на картинку",
        "Дыра в озоновом слое, пахнет озоном после грозы",
        "Наведи курсор на кнопку",
        "Клод Моне писал кувшинки",
        "Удали чат в GPT, там пароли",
        "Мой чат в GPT куда-то пропал",
        "Приехали рано. Навёл зум. Созвонимся завтра",  # another sentence does not count
        # Another word with the same beginning: a fraud is no offer, a cable is no messenger.
        "Это афера, подписали договор",
        "Он затеял аферу с клиентами компании",
        "Эту аферу раскрыли, а оферту подписали",
        "Аферы с вакансиями, об афере, аферой",
        "Телеграмма пришла",
        "Пришли телеграмму маме",
        "Телеграммой сообщили о победе",
        "Телеграмму принесли утром",
        "Почтальон принёс две телеграммы",
        "Мети двор, я не сорю деньгами",
        "Приблизь зумом лицо актёра",
        "Мистраль дует с севера",
        "Поменяй лампу и флюс убери",
        "Далай-лама в чате",
        "Сисадмин пишет: инста прошла",
    ],
)
def test_the_words_around_tell_that_it_is_an_ordinary_word(said):
    assert written(said) == said
    assert asked(said) == []


def test_without_a_hint_or_with_two_that_disagree_it_is_a_question():
    assert asked("Мне нравится зум") == ["Zoom"]
    assert asked("В телеграмме говорилось о победе") == ["Telegram"]
    assert asked("На созвоне в зуме картинка мутная") == ["Zoom"]
    assert asked("Созвонимся завтра. Мне нравится зум") == ["Zoom"], "another sentence"
    assert asked("The clouds and gemini", "en") == ["Gemini"]
    assert asked("Скучаю, а этот зум созвон отменил, объектив разбит") == ["Zoom"]


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("Скачай программу из Эпстера", "Скачай программу из App Store"),
        ("Пиши в Вацеп, найдёшь в Линкидине", "Пиши в WhatsApp, найдёшь в LinkedIn"),
        ("Снял на гапро, смотрю нитфликс", "Снял на GoPro, смотрю Netflix"),
        ("Пишу в трец каждый день", "Пишу в Threads каждый день"),
        ("Нейросеть Джимини и Капайлот", "Нейросеть Gemini и Copilot"),
        ("Говорил с Марком Цукирбергом", "Говорил с Марком Цукербергом"),
        ("Нашёл через Лен Кедин", "Нашёл через LinkedIn"),  # one name in two words
        ("Модель с хакгингфейса", "Модель с Hugging Face"),  # two in one
        ("Открой яндекс джепити", "Открой YandexGPT"),  # not Яндекс and a word
        ("Дэдлайн завтра, дэдлайн горит", "Дедлайн завтра, дедлайн горит"),
        ("Выложи в youtube и в figma", "Выложи в YouTube и в Figma"),
    ],
)
def test_a_name_is_known_by_its_sound(said, shown):
    assert written(said) == shown


@pytest.mark.parametrize(
    ("said", "lang"),
    [
        ("Это афера, сделай выбор и сунь в карман", "ru"),
        ("Нужен теглайн и моушен для ролика", "ru"),
        ("Настрой фид, проверь начало фида", "ru"),
        ("Главная задача — делай надёжно", "ru"),
        ("Бельгиец пытан серым кардиналом", "ru"),  # Билл Гейтс, Python, CRM
        ("Купили айфоны, скачали нитфликсы", "ru"),
        ("Нужны записи и копии кода", "ru"),  # CPC, CapCut
        ("Как говорится, in a word, всё", "ru"),
        ("Он сказал pick up the slack и ушёл", "ru"),
        ("If one of them is an apps to the rescue", "en"),
        ("OpenAI's model and the app's store page", "en"),
        ("What this app does with AI express delivery", "en"),
    ],
)
def test_words_that_only_sound_alike_are_left_alone(said, lang):
    assert written(said, lang) == said
    assert asked(said, lang) == []


@pytest.mark.parametrize(
    ("said", "lang", "names"),
    [
        (
            "My friend {} came home",
            "en",
            "Ivonne Ivon Ivona Yvon Yvonna Eugen Eigen Claudie Klaudi",
        ),
        ("Мой друг {} пришёл", "ru", "Тайсон Айван Айвон Хаген Крок Джемал Тагир Санни Сонни"),
        ("Вчера пришла {} в гости", "ru", "Гвен Квинн Джамиля Лика Сима Тагира"),
        ("Говорили с {} и о Мише", "ru", "Тайсоном Айваном Тагиром Джемалом Ликой Симой Дуровой"),
        ("Подарок {} от нас", "ru", "Тайсону Симе Джамиле Лике Тагиру Айвону"),
    ],
)
def test_people_are_not_made_into_products(said, lang, names):
    """No dictionary knows them all: names/people.txt is written by hand."""
    for name in names.split():
        assert written(said.format(name), lang) == said.format(name)
        assert asked(said.format(name), lang) == []


@pytest.mark.parametrize(
    ("said", "lang", "shown"),
    [
        ("My phone is an iphone", "en", "My phone is an iPhone"),
        ("The avatar was made in hey gen", "en", "The avatar was made in HeyGen"),
        ("We use claud to write", "en", "We use Claude to write"),
        ("Купил айфон и пылесос дайсон", "ru", "Купил iPhone и пылесос Dyson"),
        ("Письмо на джимейл, аватар в хейгене", "ru", "Письмо на Gmail, аватар в HeyGen"),
        ("Развернул докер, собрал лего", "ru", "Развернул Docker, собрал LEGO"),
        ("Нейросеть Квин отвечает на запрос", "ru", "Нейросеть Qwen отвечает на запрос"),
        ("Песня группы Квин", "ru", "Песня группы Квин"),
    ],
)
def test_the_products_beside_them_are_still_known(said, lang, shown):
    assert written(said, lang) == shown


def test_every_line_about_people_is_needed():
    """A slip in a list written by hand would go unseen: it guards nobody."""
    ears = spelling.ears("ru", "official")
    for name in spelling.ear.lines("people.txt"):
        forms = {name}
        if spelling.CYRILLIC.search(name) and name[-1] not in spelling.FIXED:
            forms |= {spelling._stem(name) + end for one in spelling._endings(name) for end in one}
        assert any(
            spelling.by_ear([form], 0, 1, [form], ears, set(), frozenset()) for form in forms
        ), name


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_the_words_that_sound_like_names_were_looked_for_in_these_lists(lang):
    """Without that a new form may turn an ordinary word into a name: run tools/ordinary.py."""
    head = (spelling.LISTS / f"ordinary-{lang}.txt").read_text(encoding="utf-8").splitlines()[0]
    assert head.endswith(f" {spelling.stamp()}")


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_the_tables_of_neighbours_are_whole(lang):
    names = {one.name for each in ("ru", "en") for one in spelling.entries(each)}
    asked_about = {one.name for one in spelling.entries(lang) if one.ask}
    near = spelling._near(lang)
    assert {name.lstrip("!~?") for name in near} <= names
    assert asked_about <= {name.lstrip("!~?") for name in near}
    for name, (yes, no) in near.items():
        assert no and (yes or name.startswith("!")), name
        assert not set(yes) & set(no), name
        for cue in yes + no:
            assert re.fullmatch(r"[=+]?[\^_a-zа-я0-9' -]+", cue) and cue.count("_") <= 1, cue


def test_the_instruction_answers_the_question():
    said = "Мне нравится зум. И тильда"
    assert asked(said) == ["Zoom.", "Tilda"]
    assert written(said, instruction="Ролик про Zoom и Tilda") == "Мне нравится Zoom. И Tilda"
    assert written(said, instruction="Расскажи, как мы работаем на Тильде") == (
        "Мне нравится зум. И Tilda"
    )
    assert written("Клод Моне", instruction="Покажи картину Клода Моне") == "Клод Моне"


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
    assert asked("Мне нравится зум", mode="russian") == ["Зум"]
    assert written("Созвон в зуме", mode="russian") == "Созвон в Зуме"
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
        # The recogniser writes these in small letters, 35 times of 36; Amazon and Zoom never.
        ("Open the file in word", "Open the file in Word"),
        ("I keep my tasks in notion", "I keep my tasks in Notion"),
        ("We run ads on meta and instagram", "We run ads on Meta and Instagram"),
        ("I write code in cursor", "I write code in Cursor"),
        ("I posted it on threads", "I posted it on Threads"),
        ("He is a man of his word", "He is a man of his word"),
        ("In a word, the notion of time", "In a word, the notion of time"),
        ("A cursor blinks on the screen", "A cursor blinks on the screen"),
        ("She wears shorts, sews with threads", "She wears shorts, sews with threads"),
        ("A whisper on the runway", "A whisper on the runway"),
        ("Answer in WhatsApp threads", "Answer in WhatsApp threads"),
        ("The llama spat, the oracle spoke", "The llama spat, the oracle spoke"),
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
        assert spelling.entries("ru") == (spelling.Entry("Kettle", "", "brand", ("кеттл",), ()),)
    finally:
        spelling.entries.cache_clear()


def test_the_same_words_give_the_same_names_in_every_run():
    """Python shuffles its sets anew each time: "флекс" was Flux in one run and asked in another."""
    said = "Сегодня расскажу про клинк. Потом открой флекс. Мы работали без ножена."
    code = f"""if True:
        import sys
        sys.path.insert(0, {str(spelling.LISTS.parent.parent)!r})
        from reelsmaker import spelling
        print(ascii([(one.text, one.sure) for one in spelling.found({said.split()!r}, "ru")]))"""
    runs = [
        subprocess.Popen(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONHASHSEED": str(seed)},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            text=True,
        )
        for seed in range(1, 7)
    ]
    answers = {run.communicate(timeout=60)[0].strip() for run in runs}
    # As near to two names, the closest one; to two at once, a question.
    assert answers == {ascii([("Kling.", False), ("Flux.", False), ("Notion.", False)])}
