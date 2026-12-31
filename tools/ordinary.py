"""Write reelsmaker/names/ordinary-ru.txt and ordinary-en.txt: words of the language that sound
like a name of the lists and are none, "афера" beside "оффер", also two together. Run it
after a change of the lists; Russian takes three minutes.

    python tools/ordinary.py ru FOLDER/ru_RU
    python tools/ordinary.py en FOLDER/en_US

The second argument is a Hunspell dictionary without its ending, .dic and .aff. Both are at
https://github.com/LibreOffice/dictionaries, folders `ru_RU` and `en`. They are not kept here, only
the few words found in them; the en_US of 2006 that some programs bring is under the LGPL, do not
take that one.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reelsmaker import ear, spelling  # noqa: E402

FROM = {
    "ru": """# Out of the Russian Hunspell dictionary, (c) 1997-2008 Alexander I. Lebedev. Modified:
# only these words are left. The licence: reelsmaker/licenses/hunspell-ru.txt
""",
    "en": """# Out of the en_US Hunspell dictionary 2020.12.07 made of SCOWL, (c) Kevin Atkinson and
# others. Modified: only these words are left. The licence: reelsmaker/licenses/scowl.txt
""",
}


def words_of(dictionary: str) -> set[str]:
    """Every form of every word, in small letters."""
    rules = Path(f"{dictionary}.aff").read_bytes()
    coding = re.search(rb"^SET (\S+)", rules, re.MULTILINE)[1].decode()
    ends, starts = defaultdict(list), defaultdict(list)
    for line in rules.decode(coding).splitlines():
        cells = line.split()
        if len(cells) >= 5 and cells[0] in ("SFX", "PFX"):
            cut, add = (("" if cell == "0" else cell.split("/")[0]) for cell in cells[2:4])
            if cells[0] == "SFX":
                ends[cells[1]].append((cut, add, re.compile(f"{cells[4]}$")))
            else:
                starts[cells[1]].append((cut, add, re.compile(cells[4])))
    out = set()
    for line in Path(f"{dictionary}.dic").read_text(coding).splitlines()[1:]:
        word, _, flags = line.split("\t")[0].strip().partition("/")
        forms = {word}
        for flag in flags:
            for cut, add, when in ends[flag]:
                if word.endswith(cut) and when.search(word):
                    forms.add(word[: len(word) - len(cut)] + add)
        for flag in flags:
            for cut, add, when in starts[flag]:
                forms |= {
                    add + form[len(cut) :]
                    for form in list(forms)
                    if form.startswith(cut) and when.match(form)
                }
        out |= {form.lower().replace("ё", "е") for form in forms}
    return out


def sounds_like_a_name(word: str, ears: spelling.Ears, together: set[str]) -> bool:
    """By itself, or as one word of a longer name."""
    if spelling.by_ear([word], 0, 1, [word], ears, set(), frozenset()):
        return True
    return any(one.form in together and one.form != word for one in ears.words.like(word))


def said_in_two(words: list[str], ears: spelling.Ears) -> set[str]:
    """Words that only two together sound like a name: "края фона", Grafana; "им себе", MCP."""
    pairs = set()
    for form, ends in ears.joined.known.items():
        for tail in ends:
            whole = ear.sound(spelling._stem(form) + tail if tail else form)
            for i in range(1, len(whole)):  # "лес сдан" has its middle sound twice
                pairs |= {(whole[:i], whole[i:]), (whole[:i], whole[i - 1 :])}
                if whole[i] == "ц":  # "вот сап", WhatsApp
                    pairs.add((whole[:i] + "т", "с" + whole[i + 1 :]))
    wanted = {half for pair in pairs for half in pair}
    by_sound = defaultdict(list)
    for word in words:
        if len(word) > 1 and word not in ear.LITTLE and (heard := ear.sound(word)) in wanted:
            by_sound[heard].append(word)
    out = set()
    for first, second in pairs:
        for one in by_sound.get(first, ()):
            for two in by_sound.get(second, ()):
                if not {one, two} <= out and spelling.by_ear(
                    [one, two], 0, 2, [one, two], ears, set(), frozenset()
                ):
                    out |= {one, two}
    return out


def main(lang: str, dictionary: str) -> None:
    ears = spelling.ears("ru", "official")  # Russian speech has the names of both lists
    together = {part for forms in ears.rules.values() for rule in forms for part in rule.form[:9]
                if len(rule.form) > 1}  # fmt: skip
    letters = re.compile("[а-я-]+" if lang == "ru" else "[a-z'-]+")
    words = sorted(word for word in words_of(dictionary) if letters.fullmatch(word))
    pairs = said_in_two(words, ears)
    found = [w for w in words if w in pairs or sounds_like_a_name(w, ears, together)]
    place = ear.LISTS / f"ordinary-{lang}.txt"
    head = f"# Words that sound like a name, found by tools/ordinary.py for {spelling.stamp()}\n"
    place.write_text(
        head + FROM.get(lang, "") + "".join(f"{word}\n" for word in found), "utf-8", newline="\n"
    )
    print(f"{len(words)} words, {len(found)} of them sound like a name")


if __name__ == "__main__":
    main(*sys.argv[1:])
