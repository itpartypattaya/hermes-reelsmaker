"""Is a later phrase the earlier one said again?

    compare(earlier, later, "ru") -> ("repeat", [])     the same word for word, and maybe goes on
                                     ("ask", [(words, words), ...])   alike, with the differences
                                     ("other", [])      two different phrases

Only a "repeat" may be offered for cutting by the code. A needless question is cheaper than a lost
meaning, so prepositions, pronouns and endings count and only hesitations do not. A phrase may go
on after the repeated words unless the addition turns it around ("I agree", "I agree but not
now"); that is known only for the languages of TURNS, in any other nothing but word for word is a
repeat. A finished sentence that goes on is another statement in any language ("Delivery is free."
and "Delivery is free on Mondays."), a broken off one is a take.
Numbers are compared as numbers: "восемь" is "8".
"""

from __future__ import annotations

import difflib
import re

from .letters import SIGN, SIGNS, joined, size

UNITS = {
    **dict.fromkeys(("один", "одна", "одно", "одного", "одной"), 1),
    **dict.fromkeys(("два", "две", "двух"), 2),
    **dict.fromkeys(("три", "трех"), 3),
    **dict.fromkeys(("четыре", "четырех"), 4),
    **dict.fromkeys(("пять", "пяти"), 5),
    **dict.fromkeys(("шесть", "шести"), 6),
    **dict.fromkeys(("семь", "семи"), 7),
    **dict.fromkeys(("восемь", "восьми"), 8),
    **dict.fromkeys(("девять", "девяти"), 9),
    **dict.fromkeys(("десять", "десяти"), 10),
    **dict.fromkeys(("сорок", "сорока"), 40),
    **dict.fromkeys(("пятьдесят", "пятидесяти"), 50),
    **dict.fromkeys(("девяносто", "девяноста"), 90),
    **dict.fromkeys(("сто", "ста"), 100),
    **dict.fromkeys(("двести", "двухсот"), 200),
    **dict.fromkeys(("триста", "трехсот"), 300),
    **dict.fromkeys(("пятьсот", "пятисот"), 500),
    **dict.fromkeys(("восемьсот", "восьмисот"), 800),
    "ноль": 0,
    "одиннадцать": 11,
    "двенадцать": 12,
    "тринадцать": 13,
    "четырнадцать": 14,
    "пятнадцать": 15,
    "шестнадцать": 16,
    "семнадцать": 17,
    "восемнадцать": 18,
    "девятнадцать": 19,
    "двадцать": 20,
    "тридцать": 30,
    "шестьдесят": 60,
    "семьдесят": 70,
    "восемьдесят": 80,
    "четыреста": 400,
    "шестьсот": 600,
    "семьсот": 700,
    "девятьсот": 900,
}
UNITS |= {word[:-1] + "и": n for word, n in UNITS.items() if word.endswith("дцать")}
SCALE = {
    **dict.fromkeys(("тысяча", "тысячи", "тысяч", "тысячу", "тыс"), 1000),
    **dict.fromkeys(("миллион", "миллиона", "миллионов", "млн"), 10**6),
}
FILLERS = set("ну вот э эм ээ эээ мм ммм um umm uh uhm er erm hmm mm".split())
TURNS = {
    "ru": set(
        "? не нет ни без нельзя никогда нигде никто ничего кроме только лишь если но почти "
        "от до".split()
    ),
    "en": set(
        "? not no never without cannot none nothing nobody neither nor hardly except only unless "
        "if but almost until till from before after".split()
    ),
}
SAME_SIGN = [
    (re.compile(r"процент(а|ов)?|percent"), "%"),
    (re.compile(r"рубл(ь|я|ей)"), "₽"),
    (re.compile(r"бат(а|ов)?|baht"), "฿"),
    (re.compile(r"доллар(а|ов)?|dollars?"), "$"),
    (re.compile(r"евро|euros?"), "€"),
]
WORD = re.compile(
    r"(?:(?<![\w%])[-−–])?\d+(?:[.,:]\d+)*"
    rf"|[{SIGNS}]"  # one by one: nothing tells where such a word ends
    rf"|(?:(?![{SIGNS}])[^\W\d_])+(?:['’ʼ][^\W\d_]+)*"
    r"|[^\w\s\"'’ʼ«»“”()]"
)
# Only a space parts thousands: "1.500" may be one and a half.
THOUSANDS = re.compile(r"(?<![\d.,:])[1-9]\d{0,2}(?:[ \u00a0\u202f]\d{3})+(?![\d.,:]?\d)")
FINISHED = re.compile(r"[.!?][\"'»”)]*$")
BROKEN_OFF = re.compile(r"(\.\.|…)[\"'»”)]*$")
STOPS = ".,!:;…—–−-。，、！：；「」『』《》"


def tokens(text: str) -> list[str]:
    """Words in lower case, numbers as digits with their sign.

    "тысяча пятьсот", "1 500" and "1500" are the same token, "−5" and "5" are not.
    """
    text = THOUSANDS.sub(lambda found: re.sub(r"\s", "", found[0]), text.lower())
    out: list[str] = []
    total = part = None  # thousands, and what is said after them
    said = False

    def flush() -> None:
        nonlocal total, part
        if total is not None or part is not None:
            out.append(str((total or 0) + (part or 0)))
        total = part = None

    for word in WORD.findall(text):
        if word in STOPS:  # "сто, пятьдесят" are two numbers
            flush()
            said = False
            continue
        spoken = UNITS.get(word.replace("ё", "е"))
        if spoken is not None:
            # "двадцать пять" is one number, "пять шесть" are two.
            size = len(str(spoken))
            if part is not None and (not said or part % 10**size or len(str(part)) <= size):
                flush()
            part = (part or 0) + spoken
            said = True
        elif word.isdigit():
            if part is not None:
                flush()
            part = int(word)
            said = False
        elif word in SCALE and (part is not None or word != "тыс"):
            total = (total or 0) + (part or 1) * SCALE[word]
            part = None
        else:
            flush()
            plain = word.replace("−", "-").replace("–", "-").replace("’", "'").replace("ʼ", "'")
            out.append(next((sign for form, sign in SAME_SIGN if form.fullmatch(word)), plain))
    flush()
    return out


def akin(a: str, b: str) -> bool:
    """Two forms of one word. Only a reason to ask, never a reason to call phrases the same."""
    same = next(
        (i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b))
    )
    return a == b or (not (a + b).isdigit() and same >= 3 and max(len(a), len(b)) - same <= 3)


def compare(earlier: str, later: str, lang: str | None = None) -> tuple[str, list]:
    codes = [re.findall(r"(?<!\d)0\d+", text) for text in (earlier, later)]
    how, changes = _compare(earlier, later, lang)
    if how == "repeat" and codes[0] != codes[1][: len(codes[0])]:  # 0123 and 123 are two codes
        digits = [" ".join(re.findall(r"\d+", text)) for text in (earlier, later)]
        return "ask", [(digits[0], digits[1])]
    return how, changes


def _compare(earlier: str, later: str, lang: str | None) -> tuple[str, list]:
    a, b = ([word for word in tokens(text) if word not in FILLERS] for text in (earlier, later))
    turns = TURNS.get(lang or "")
    more = b[len(a) :]
    if len(a) > 1 and b[: len(a)] == a:
        turned = any(word in (turns or ()) or word.endswith("n't") for word in more)
        finished = FINISHED.search(earlier.strip()) and not BROKEN_OFF.search(earlier.strip())
        if not more or (turns and not turned and not finished):
            return "repeat", []
    rest, shared = list(b), 0
    for word in a:
        found = next((i for i, other in enumerate(rest) if akin(word, other)), None)
        if found is not None:
            rest.pop(found)
            shared += 1
    if any(SIGN.match(word) for word in a):  # single signs meet by chance: runs of them count
        runs = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
        shared = sum(run.size for run in runs if size("".join(a[run.a : run.a + run.size])) >= 4)
    if not shared or shared < 0.5 * min(len(a), len(b)):
        return "other", []
    changes = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return "ask", [
        (joined(a[i:i2]), joined(b[j:j2])) for op, i, i2, j, j2 in changes if op != "equal"
    ]
