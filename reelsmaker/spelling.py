"""How names are written: "эпстор" is said, App Store is what a caption shows.

    found(["из", "эпстора."], "ru") -> [Found(lo=1, hi=2, text="App Store.", sure=True)]

The lists are tables that anybody can edit, names/ru.tsv and names/en.tsv. A line holds the name as
its owner writes it, the way it is written in Russian when somebody asks for that, its kind, the
heard forms that mean nothing else (`sure`) and those that are also ordinary words (`ask`): a zoom
of a lens, a cloud in the sky. The first are replaced by the code, the second only shown to the
agent, unless the instruction speaks of that very name.

A Russian form stands for its cases: "в Фейсбуке" is "в Facebook", and a name written in Russian
keeps its ending, "Элона Маска" is "Илона Маска". A plural of a Latin name is left alone: "купили
iPhone" is not "купили айфоны". "=" before a form means this form and no endings.

Only the standard library: this runs inside Hermes too.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

LISTS = Path(__file__).with_name("names")
MODES = ("official", "russian", "heard")
ONE = ("а", "у", "е", "ом", "ем", "ой", "ей", "ы", "и", "ю", "я")  # endings of one thing
MANY = ("ы", "и", "ов", "ам", "ям", "ами", "ями", "ах", "ях")
SURNAME = ("ым",)  # "с Дуровым"
CORE = re.compile(r"^(\W*)(.*?)(\W*)$", re.DOTALL)
CYRILLIC = re.compile("[а-яё]", re.IGNORECASE)


class Found(NamedTuple):
    lo: int
    hi: int  # words [lo, hi)
    text: str  # what to write in their place
    sure: bool


class Entry(NamedTuple):
    name: str
    russian: str
    sure: tuple[str, ...]
    ask: tuple[str, ...]


@functools.cache
def entries(lang: str) -> tuple[Entry, ...]:
    out = []
    for line in (LISTS / f"{lang}.tsv").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cells = [cell.strip() for cell in line.split("\t")]
        name, russian, _, sure, ask = cells + [""] * (5 - len(cells))  # editors trim the ends
        out.append(Entry(name, russian, _forms(sure), _forms(ask)))
    return tuple(out)


def _forms(cell: str) -> tuple[str, ...]:
    return tuple(form.strip() for form in cell.split(",") if form.strip())


def _parts(text: str) -> tuple[str, ...]:
    """ "Чат-джипити" and "чат джипити" are said alike."""
    return tuple(part for part in re.split(r"[\s/-]+", text.lower().replace("ё", "е")) if part)


# --- endings ----------------------------------------------------------------------------------


def _stem(word: str) -> str:
    if word.lower() == "павел":  # Павла, Павлу
        return f"{word[:-2]}л"
    return word[:-1] if word[-1:] in "аяйь" else word


def _tail(said: str, form: str, endings: tuple[str, ...]) -> str | None:
    """The ending with which this word of a form is said: "" for the form itself, None when it is
    another word."""
    if said == form:
        return ""
    if not CYRILLIC.search(form) or form[-1] in "еиоуыэю":  # these do not change
        return None
    stem = _stem(form)
    tail = said[len(stem) :]
    return tail if said.startswith(stem) and tail in endings else None


def _ended(word: str, tail: str) -> str:
    return _stem(word) + tail if tail else word


class _Rule(NamedTuple):
    form: tuple[str, ...]
    name: str
    sure: bool
    exact: bool


def _read(said: list[str], rule: _Rule) -> str | None:
    """The name for these words, or None when they are something else."""
    if len(said) != len(rule.form):
        return None
    written = rule.name.split()
    whole = bool(CYRILLIC.search(rule.name))  # such a name keeps its endings
    if rule.exact:
        return rule.name if tuple(said) == rule.form else None
    if whole and len(written) == len(said):
        tails = [_tail(*pair, ONE + MANY + SURNAME) for pair in zip(said, rule.form, strict=True)]
        if None in tails:
            return None
        return " ".join(_ended(*pair) for pair in zip(written, tails, strict=True))
    if whole:
        tail = _tail(said[-1], rule.form[-1], ONE + MANY)
        if tail is None or tuple(said[:-1]) != rule.form[:-1]:
            return None
        return " ".join([*written[:-1], _ended(written[-1], tail)])
    # Reels, Shorts, Threads are many in English too.
    many = rule.name.endswith("s")
    for pair in zip(said, rule.form, strict=True):
        if _tail(*pair, ONE + MANY if many else _of_one(pair[1])) is None:
            return None
    return rule.name


def _of_one(form: str) -> tuple[str, ...]:
    """Endings that do not mean many: "без Фигмы" is one, "айфоны" are not."""
    return ONE if form[-1] in "ая" else tuple(end for end in ONE if end not in ("ы", "и"))


# --- finding ----------------------------------------------------------------------------------


def found(
    words: list[str],
    lang: str | None,
    mode: str = "official",
    own: dict[str, list[str]] | None = None,
    brand: str = "",
    instruction: str = "",
) -> list[Found]:
    """Names among the words as they were heard, from left to right, the longest first.

    `own` are the words of the person, {as it is written: [as it is heard]}: they go before the
    lists, and so does the name of the brand, which is never rewritten. A name that the
    `instruction` speaks of is no longer a question."""
    if mode == "heard":
        return []
    spoken = {_parts(name) for name in mentioned(instruction)}
    first = _sorted(
        _Rule(_parts(form.lstrip("=")), name, True, form.startswith("="))
        for name, forms in (own or {}).items()
        for form in [f"={name}", *forms]
    )
    kept = {_parts(brand)} if brand else set()
    rules = _rules(lang or "", mode)
    out, i = [], 0
    said = [_parts(CORE.fullmatch(word)[2]) for word in words]
    while i < len(words):
        name = None
        for hi in range(min(len(words), i + 6), i, -1):
            parts = [part for word in said[i:hi] for part in word]
            if not parts or not said[i] or not said[hi - 1]:
                continue
            # "Чат. Джи пи ти" is two sentences.
            if any(CORE.fullmatch(word)[3] for word in words[i : hi - 1]):
                continue
            if tuple(parts) in kept:
                name = Found(i, hi, "", True)
                break
            name = _match(words, i, hi, parts, first, spoken) or _match(
                words, i, hi, parts, rules, spoken
            )
            if name:
                break
        if name and name.text and name.text != " ".join(words[name.lo : name.hi]):
            out.append(name)
        i = name.hi if name else i + 1
    return out


def _match(
    words: list[str],
    lo: int,
    hi: int,
    parts: list[str],
    rules: dict[tuple[str, int], list[_Rule]],
    spoken: set[tuple[str, ...]],
) -> Found | None:
    for rule in rules.get((parts[0][0], len(parts)), ()):
        written = _read(parts, rule)
        if written is None:
            continue
        before, after = CORE.fullmatch(words[lo])[1], CORE.fullmatch(words[hi - 1])[3]
        sure = rule.sure or any(
            _parts(rule.name) == name or _read(list(name), rule) is not None for name in spoken
        )
        return Found(lo, hi, f"{before}{written}{after}", sure)
    return None


@functools.cache
def _rules(lang: str, mode: str) -> dict[tuple[str, int], list[_Rule]]:
    """The sure ones first. Russian speech is full of English names, not the other way round."""
    langs = {"ru": ("ru", "en"), "en": ("en",)}.get(lang.lower().partition("-")[0], ())
    russian = {
        entry.name: entry.russian for each in langs for entry in entries(each) if entry.russian
    }
    out = []
    for each in langs:
        for entry in entries(each):
            name = entry.name
            sure = entry.sure
            if mode == "russian" and not CYRILLIC.search(name):
                if name not in russian:
                    continue
                name = russian[name]
                sure = (*sure, f"={entry.name}")
            for forms, is_sure in ((sure, True), (entry.ask, False)):
                out += [
                    _Rule(_parts(form.lstrip("=")), name, is_sure, form.startswith("="))
                    for form in forms
                ]
    return _sorted(sorted(out, key=lambda rule: not rule.sure))


def _sorted(rules: Iterable[_Rule]) -> dict[tuple[str, int], list[_Rule]]:
    """By the first letter and the number of words: an hour of speech is thousands of words, and
    each of them asks."""
    out: dict[tuple[str, int], list[_Rule]] = {}
    for rule in rules:
        if rule.form:
            out.setdefault((rule.form[0][0], len(rule.form)), []).append(rule)
    return out


def mentioned(text: str) -> list[str]:
    """The names in an instruction: with a capital letter inside a sentence, or in Latin letters
    among Russian ones. "Google Play" is one name."""
    foreign = CYRILLIC.search(text) is not None
    out: list[str] = []
    end = -1
    for match in re.finditer(r"[^\W_]+", text):
        word, before = match[0], text[: match.start()]
        begins = not before.strip(' \t"«“(') or bool(re.search(r"[.!?\n]\W*$", before))
        named = word[0].isupper() and not begins or word[1:] != word[1:].lower()
        if named or (foreign and word.isascii() and word.isalpha()):
            if end >= 0 and text[end : match.start()].isspace():
                out[-1] += f" {word}"
            else:
                out.append(word)
            end = match.end()
    return out
