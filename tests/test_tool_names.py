"""Names of programs that are said like ordinary Russian words: "кодекс" is Codex and a law."""

import pytest
from test_spelling import asked, written

from reelsmaker import spelling

AI = "Сегодня про ChatGPT и DeepSeek."  # what the talk is about, said in another sentence
SERVICES = "Сегодня про Photoshop и Figma."

# An ordinary phrase for each of the words that is also a name.
ORDINARY = {
    "Codex": [
        "По трудовому кодексу положен отпуск",
        "Кодекс самурая учит не бояться смерти",
        "Нарушил кодекс, плати штраф",
        "Нейросети скоро получат свой этический кодекс",
        "Наш дресс-код и кодекс компании висят на стене",
        "Кодекс блогера запрещает удалять аккаунт",
    ],
    "Opus": [
        "Критики назвали роман скучным опусом",
        "Шопен, опус десять, этюд номер три",
        "Слушаем опус 4 Вивальди",
        "Нейросеть сочинила опус в духе Бетховена",
    ],
    "Sonnet": ["Сонет Шекспира я учил в школе", "Попросил нейросеть сочинить сонет в стихах"],
    "Haiku": ["Японские хайку про осень", "Хайку состоит из трёх строк"],
    "Hermes": [
        "Гермес был вестником богов",
        "Зевс отправил Гермеса с посланием",
        "Модель сумки Гермес из новой коллекции",
        "Сумка от Гермес стоит как машина",
        "Агент страховой компании Гермес принёс договор",
    ],
    "Premiere": [
        "Мы были на премьере спектакля",
        "Премьер подал в отставку",
        "Премьером стал бывший министр финансов",
        "Премьер посетил офис Adobe",
    ],
    "Chrome": [
        "Кран покрыт хромом",
        "Мотоцикл блестит, весь в хроме",
        "Врач советует пить хром и магний",
        "Тепловое расширение хрома при нагреве",
    ],
    "Prometheus": ["Прометей украл огонь у богов", "Миф о Прометее знают все"],
    "Asana": [
        "Задача этой асаны раскрыть бёдра",
        "Задержитесь в этой асане на пять дыханий",
        "Инструктор йоги показал асану",
        "Проект в асане лотоса записали на рассвете",
        "Комплекс из десяти асан на каждый день",
    ],
    "Obsidian": [
        "Кольцо с обсидианом, чёрный камень",
        "Заметки геолога об обсидиане",
        "Обсидиан это вулканическое стекло",
    ],
    "Puppeteer": ["Маме понравилось кафе, а папе тир"],
    "OKX": ["Окей икс равен пяти", "Генерал из ОКХ подписал приказ"],
    "Ollama": ["Аллама Икбал писал о философии", "Аллама толкует Коран"],
    "MCP": ["Наш партнёр и провайдер услуг это MSP"],
    "Fable": ["Фабула рассказа очень проста", "Фабулу дела пересказал следователь"],
}
PHRASES = [(name, said) for name, phrases in ORDINARY.items() for said in phrases]


@pytest.mark.parametrize(("name", "said"), PHRASES)
def test_an_ordinary_word_is_no_program(name, said):
    """Neither by itself nor where the talk is about programs."""
    assert written(said) == said
    assert asked(said) == []
    for talk in (AI, SERVICES):
        assert written(f"{talk} {said}") == f"{talk} {said}"
        assert asked(f"{talk} {said}") == [], name


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("Кредитный лимит в кодексе назван", "Codex"),
        ("В кодексе есть лимит на работу ночью", "Codex"),
        ("Кодекс висит в терминале", "Codex"),
        ("Сегодня звучит опус 5", "Opus"),
        ("Сегодня на уроке сонет 4", "Sonnet"),
        ("Сервер назвали просто, Гермес", "Hermes"),
        ("Гермес токен вырос за ночь", "Hermes"),
        ("В хранилище музея лежит обсидиан", "Obsidian"),
        ("Сдали монтаж, премьер доволен", "Premiere"),
        ("Метрики успеха и Прометей", "Prometheus"),
        ("Депозит в банке, окей икс рублей", "OKX"),
        ("Нейросеть Midjourney и DeepSeek нарисовали Гермеса", "Hermes"),
        ("Спроси у ChatGPT и DeepSeek, где лежит кодекс", "Codex"),
    ],
)
def test_one_hint_or_another_program_beside_it_changes_nothing_silently(said, name):
    """All of these may be ordinary speech: a question at the most."""
    for talk in ("", f"{AI} ", f"{SERVICES} "):
        assert written(talk + said) == talk + said
        assert asked(talk + said) in ([], [name])


@pytest.mark.parametrize("said", ["Мне нравится кодекс", "Читаю кодекс", "Вот мой опус", "Гермес"])
def test_a_word_without_a_hint_is_asked_about_only_in_a_talk_about_such_things(said):
    """A lawyer says "кодекс" in each phrase: thirty questions would help nobody."""
    assert asked(said) == []
    assert written(f"{AI} {said}") == f"{AI} {said}"
    assert len(asked(f"{AI} {said}")) == 1
    assert asked(f"Снял на GoPro, выложил в YouTube и TikTok. {said}") == [], "other things"
    assert asked(f"Спросил у ChatGPT. {said}") == [], "ChatGPT alone is in any talk"


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("В кодексе кончились токены", "Codex"),
        ("В кодексе закончились лимиты", "Codex"),
        ("Опус 5 съел все токены", "Opus"),
        ("Лимиты в соннете выше", "Sonnet"),
        ("Хайку тратит меньше токенов", "Haiku"),
        ("Поставил Гермес на сервер и проверил статус", "Hermes"),
        ("Монтирую фильм, работаю в премьере", "Premiere"),
        ("Прометей собирает метрики", "Prometheus"),
        ("Поставил задачу в асане", "Asana"),
        ("Веду заметки в обсидиане", "Obsidian"),
        ("Скрипт на папе тире", "Puppeteer"),
        ("Депозит лежит на ОКХ", "OKX"),
        ("Подключил к агенту сервер MSP", "MCP"),
        ("Нейросеть аллама на ноутбуке", "Ollama"),
    ],
)
def test_a_hint_makes_it_a_question(said, name):
    """The program is likely, and the person sees it also where nothing else is named."""
    assert written(said) == said
    assert asked(said) == [name]


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("Кодекс лежит в репозитории", "Codex лежит в репозитории"),
        ("Клод или кодекс, что лучше", "Claude или Codex, что лучше"),
        ("Сравним Claude и опус", "Сравним Claude и Opus"),
        ("Скачай гермес с гитхаба", "Скачай Hermes с GitHub"),
        ("Монтирую в премьере", "Монтирую в Premiere"),
        ("Смонтировал в премьере весь фильм", "Смонтировал в Premiere весь фильм"),
        ("Поставь расширение для хрома", "Поставь расширение для Chrome"),
        ("Открой хром, там две вкладки", "Открой Chrome, там две вкладки"),
        ("Алерты шлёт Прометей", "Алерты шлёт Prometheus"),
        ("Бэклог ведём в асане", "Бэклог ведём в Asana"),
        ("Перенёс всё из Notion, теперь обсидиан", "Перенёс всё из Notion, теперь Obsidian"),
        ("Торгую фьючерсами на ОКХ", "Торгую фьючерсами на OKX"),
        ("Подключил MSP к Claude", "Подключил MCP к Claude"),
        ("Тикет в джире, спринт в Джири", "Тикет в Jira, спринт в Jira"),
    ],
)
def test_the_sentence_tells_that_it_is_the_program(said, shown):
    assert written(said) == shown
    assert asked(said) == []


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        # As the recogniser wrote them, read aloud by a voice of Windows or said by people.
        ("Пишу в Фейбле, без Фейбла никак, всё есть в Фейбли", None),
        ("Стили на Тейлвинте, без Тейлвинда", "Стили на Tailwind, без Tailwind"),
        ("Тесты в PlayWrite и в плейрайте", "Тесты в Playwright и в Playwright"),
        ("Прометеос, Прометеус и Прометео", "Prometheus, Prometheus и Prometheus"),
        ("Тесты гоняет по пятир", "Тесты гоняет Puppeteer"),
        ("Клод хайку быстрый", "Claude Haiku быстрый"),
        ("Графики в графане", "Графики в Grafana"),
        ("Титры в афтер эффектс", "Титры в After Effects"),
        ("Баланс на Байненсе", "Баланс на Binance"),
        ("Биржа AKX", "Биржа OKX"),
        ("Пьём Кока-Калу у Супа-Бейса", "Пьём Coca-Cola у Supabase"),
        ("Написано на PIHP и на IMPHP", "Написано на PHP и на AMPHP"),
        ("Эм си пи сервер", "MCP сервер"),
        ("Стоит EngineX, а был Engine X", "Стоит Nginx, а был Nginx"),
        ("Развернули в Кубернетисе", "Развернули в Kubernetes"),
        ("База в постгресе, без постгриса", "База в Postgres, без Postgres"),
        ("Данные в Супэбэйсе", "Данные в Supabase"),
        ("Открой VS код", "Открой VS Code"),
        ("Оллама на ноутбуке", "Ollama на ноутбуке"),
        ("Ключ от OpenRoter и open роутера", "Ключ от OpenRouter и OpenRouter"),
    ],
)
def test_a_program_is_written_as_its_owner_writes_it(said, shown):
    assert written(said) == (shown or "Пишу в Fable, без Fable никак, всё есть в Fable")
    assert asked(said) == []


@pytest.mark.parametrize(
    "said",
    [
        "Весь код написан за ночь, вижу весь код",  # VS Code
        "Всё дело в промте, без промта никак",  # Prometheus
        "Размой края фона, а края войны на карте",  # Grafana
        "Тарелка супа без соли, зуба без боли нет",  # Supabase
        "Не мешай им себе помогать, а я ем себе спокойно",  # MCP
        "Сделай пост крысы",  # Postgres
        "Дура вам всё расскажет",  # Дуров
        "Диджей ставит дрилл, диджею нравится",  # DJI, Trello
        "Джура и Алима пришли вместе",  # Jira, Ollama
        "Все эти опусы и кодексы, опусов хватает",  # one program is never many
        "Утром слышен азан из мечети",
        "Мой друг Асан приехал из Астаны",
        "Плёнка из графена прочнее стали",
        "В игре нет графона, а город Гравина красив",
        "Графа на странице пустая",
        "Графин с водой, без графина нельзя",
        "Автор эффекта и автор эффектов",
        "Жира в твороге почти нет",
        "Добавь джиру в рис, а Джири Прохазка победил",  # Jira
        "Ноукод vs код руками",  # VS Code
        "Компания Би Эйч Пи добывает руду",  # PHP
        "Афтер эффект от кофе",  # After Effects
        "Вот сап для новичков",  # WhatsApp
    ],
)
def test_words_that_only_sound_like_a_program_are_left_alone(said):
    for talk in ("", f"{AI} ", f"{SERVICES} "):
        assert written(talk + said) == talk + said
        assert asked(talk + said) == []


def test_the_instruction_makes_the_word_a_name():
    brief = "Ролик про Codex"
    assert written("Вот мой кодекс", instruction=brief) == "Вот мой Codex"
    assert written("Это трудовой кодекс", instruction=brief) == "Это трудовой кодекс"
    brief = "Расскажи про Гермеса и Асану"
    assert written("Доволен гермесом, живу в асане", instruction=brief) == (
        "Доволен Hermes, живу в Asana"
    )


def test_a_program_written_in_russian_keeps_its_case():
    brief = "Про Codex, Соннет и Асану"
    said = "Лимиты в кодексе и в соннете, задачи веду в асане"
    assert written(said, mode="russian", instruction=brief) == (
        "Лимиты в Кодексе и в Соннете, задачи веду в Асане"
    )


def test_every_word_with_two_meanings_has_its_ordinary_phrase():
    """A new line in the table comes with a phrase above that has the word itself."""
    for name in spelling._near("ru"):
        if not name.startswith("?"):
            continue
        entry = next(one for one in spelling.entries("ru") if one.name == name[1:])
        said = [f" {' '.join(spelling._parts(phrase))} " for phrase in ORDINARY[entry.name]]
        forms = [f" {form.lstrip('=')} " for form in entry.ask]
        assert any(form in phrase for form in forms for phrase in said), name
