"""The rule that lets the code offer to cut a repeated phrase. All phrases are invented."""

import pytest

from reelsmaker.repeats import compare, tokens

# A price, a date, a day or a denial differs.
OTHER_FACTS = [
    ("Курс стоит 1500 рублей в месяц.", "Курс стоит 1800 рублей в месяц."),
    ("Мы работаем по выходным.", "Мы не работаем по выходным."),
    ("Встречаемся 12 марта в семь вечера.", "Встречаемся 13 марта в семь вечера."),
    ("Скидка пятнадцать процентов до пятницы.", "Скидка пятьдесят процентов до пятницы."),
    ("Аренда стоит двадцать пять тысяч бат.", "Аренда стоит тридцать пять тысяч бат."),
    ("Доставка входит в цену.", "Доставка не входит в цену."),
    ("Я знаю ответ на этот вопрос.", "Я не знаю ответа на этот вопрос."),
    ("Запись открыта с десяти до восемнадцати.", "Запись открыта с десяти до девятнадцати."),
    ("На пятницу есть свободные места.", "На пятницу нет свободных мест."),
    ("Берём людей с опытом работы.", "Берём людей без опыта работы."),
    ("Для записи нужно два документа.", "Для записи нужно три документа."),
    ("Занятие переносится на вторник.", "Занятие переносится на четверг."),
]
# A preposition, a tense, a sign, one or many, who does it, a question.
OTHER_MEANING = [
    ("Перенесли встречу с 10 мая", "Перенесли встречу на 10 мая"),
    ("Я продал дом", "Я продам дом"),
    ("Температура −5 градусов", "Температура +5 градусов"),
    ("Температура -5 градусов", "Температура 5 градусов"),
    ("Пришёл новый клиент", "Пришли новые клиенты"),
    ("Наш продавец вырос", "Наши продажи выросли"),
    ("Они работают по выходным", "Мы работаем по выходным"),
    ("Мы работаем по выходным.", "Мы работаем по выходным?"),
    ("Длина 10,5 метров", "Длина 15 метров"),
    ("Снимаю на iPhone15 давно", "Снимаю на iPhone16 давно"),
    ("Пишу на C++ давно", "Пишу на C давно"),
    ("Нужна подпись клиента", "Нужна подписка клиента"),
    ("Это общий запрет", "Это общий запрос"),
    ("Перевод на карту", "Перевод с карты"),
    ("Я оплатил", "Мы оплатили"),
    ("Ставка 0.005 процента", "Ставка 5 процентов"),
    ("Ставка 0,005 процента", "Ставка 5 процентов"),
    ("Скидка сто, пятьдесят рублей", "Скидка 150 рублей"),
    ("Скидка 100, пятьдесят рублей", "Скидка 150 рублей"),
    ("Скидка 2 тысячи, 500 рублей", "Скидка 2500 рублей"),
    ("Объём 1.500 литров", "Объём 1500 литров"),
]
ENGLISH = [
    ("Payment is required", "Payment is not required"),
    ("We charge $10", "We charged $10"),
    ("I can", "I can't"),
    ("I can do it", "I can’t do it"),
    ("We ship on Sunday", "We never ship on Sunday"),
    ("Coffee with sugar", "Coffee without sugar"),
    ("Delivery is free", "Delivery is free, but not on Sunday"),
    ("I would go", "I would go but I can't"),
    ("We refund it", "We refuse it"),
    ("It costs eight dollars", "It costs eighty dollars"),
]
NARROWER = [
    ("ru", "Скидка для всех", "кроме новых"),
    ("ru", "Скидка для всех", "только по записи"),
    ("ru", "Скидка для всех", "если успеете"),
    ("ru", "Скидка для всех", "от трёх уроков"),
    ("ru", "Скидка для всех", "до пятницы"),
    ("en", "The course is free", "except weekends"),
    ("en", "The course is free", "only today"),
    ("en", "The course is free", "unless you cancel"),
    ("en", "The course is free", "until Friday"),
]
FILLERS_THAT_MEAN = [
    ("Маршрут короче на 20 минут", "Маршрут на 20 минут"),
    ("Этот знак значит стоп", "Этот знак стоп"),
]
REPEATS = [
    ("Сегодня расскажу, как выбрать репетитора.", "Сегодня расскажу, как выбрать репетитора."),
    ("Весь курс длится восемь недель.", "Весь курс длится 8 недель."),
    ("Первым делом проверьте отзывы", "Первым делом проверьте отзывы и расписание."),
    ("Ну вот, курс стоит 1500 рублей", "Курс, э, стоит 1500 рублей."),
    ("Um, we ship on Sunday", "We ship on, uh, Sunday"),
]


@pytest.mark.parametrize(("a", "b"), OTHER_FACTS + OTHER_MEANING + FILLERS_THAT_MEAN)
def test_another_statement_is_never_offered_for_cutting(a, b):
    assert compare(a, b, "ru")[0] == "ask"
    assert compare(b, a, "ru")[0] == "ask"


@pytest.mark.parametrize(("a", "b"), ENGLISH)
def test_another_statement_in_english(a, b):
    assert compare(a, b, "en")[0] == "ask"
    assert compare(b, a, "en")[0] == "ask"


@pytest.mark.parametrize(("lang", "phrase", "addition"), NARROWER)
def test_a_later_take_that_adds_a_condition(lang, phrase, addition):
    assert compare(f"{phrase}.", f"{phrase} {addition}.", lang)[0] == "ask"


def test_an_unknown_language_is_stricter():
    """The code does not know which German words deny, so only word for word counts."""
    assert compare("Ich komme morgen", "Ich komme morgen nicht", "de")[0] == "ask"
    assert compare("Ich komme morgen", "Ich komme morgen mit dem Rad")[0] == "ask"
    assert compare("Ich komme morgen.", "Ich komme morgen", "de")[0] == "repeat"


@pytest.mark.parametrize(("a", "b"), REPEATS)
def test_a_real_repeat_is_found(a, b):
    assert compare(a, b, "en" if a.isascii() else "ru")[0] == "repeat"


def test_a_shorter_later_take_would_lose_the_price():
    assert compare("Курс стоит 1500 рублей в месяц.", "Курс стоит", "ru")[0] == "ask"


def test_a_correction_at_the_end_is_not_a_repeat():
    a, b = "Доставка входит в цену.", "Доставка входит в цену не всегда."
    assert compare(a, b, "ru")[0] == "ask"


def test_the_difference_is_named():
    a, b = "Курс стоит 1500 рублей.", "Курс стоит 1800 рублей."
    assert compare(a, b, "ru") == ("ask", [("1500", "1800")])


def test_phrases_about_different_things():
    a, b = "Сегодня расскажу, как выбрать репетитора.", "Доставка входит в цену."
    assert compare(a, b, "ru")[0] == "other"


@pytest.mark.parametrize(
    "same",
    [
        ("тысяча пятьсот", "1500", "1 500", "1\u00a0500"),
        ("двадцать пять тысяч", "25 тысяч", "25000", "25 000"),
        ("до восемнадцати", "до 18"),
        ("восемьдесят процентов", "80%", "80 процентов"),
    ],
)
def test_a_number_is_the_same_however_it_is_written(same):
    assert len({" ".join(tokens(text)) for text in same}) == 1


def test_two_numbers_side_by_side_stay_two():
    assert tokens("пять шесть раз") == ["5", "6", "раз"]
    assert tokens("с 10 5 раз") == ["с", "10", "5", "раз"]
    assert tokens("100 пятьдесят") == ["100", "50"]
    assert tokens("пятнадцать") != tokens("пятьдесят")


@pytest.mark.parametrize("pair", [("The code is 0123.", "The code is 123."), ("Код 007", "Код 7")])
def test_a_code_with_a_zero_before_it_is_another_code(pair):
    """Both takes became 123, and the first one was offered to be cut without a question."""
    how, changes = compare(*pair, "ru")
    assert how == "ask" and changes
    assert compare(pair[0], pair[0], "ru")[0] == "repeat"
