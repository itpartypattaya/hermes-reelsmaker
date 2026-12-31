"""Writing that has no spaces between words: Chinese, Japanese, Thai, Lao, Khmer, Burmese.

Whisper gives these languages nearly sign by sign. Here is the one rule where a space stands
between two pieces of a text. Where a word ends, only a dictionary knows: the page asks the one
of the browser (`stage/letters.ts`), the checks compare sign by sign.

Korean has spaces and is written like any other language.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable

# Han and kana: a sign is as wide as two letters and says about half a word.
WIDE = (
    "\u3005-\u3007\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fc-\u30ff\u31f0-\u31ff\u3400-\u4dbf"
    "\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U000323af"
)
# Thai, Lao, Burmese and Khmer with the vowels and tones above and below; no digits and no ฿.
NARROW = (
    "\u0e01-\u0e3a\u0e40-\u0e4e\u0e81-\u0ece\u0edc-\u0edf\u1000-\u103f\u1050-\u109f"
    "\u1780-\u17d3\u17dd"
)
SIGNS = WIDE + NARROW
# Marks that hold the room beside them in themselves.
MARKS = "\u3001-\u3004\u3008-\u301f\u30fb\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65"

SIGN = re.compile(f"[{SIGNS}]")
_ENDS = re.compile(rf"(?:[{MARKS}]|[{SIGNS}][^\w]*)$")
_BEGINS = re.compile(rf"(?:[{MARKS}]|[^\w]*[{SIGNS}])")
_OPEN_END, _OPEN_BEGIN = re.compile(f"[{MARKS}]$"), re.compile(f"[{MARKS}]")
_PIECE = re.compile(rf"[{SIGNS}][^\w]*|[^{SIGNS}]+")  # with the vowels, tones and marks after it


def together(before: str, after: str) -> bool:
    """No space between these two. A sign beside a Latin word or a number has one: 用 iPhone 拍."""
    if _OPEN_END.search(before) or _OPEN_BEGIN.match(after):
        return True
    return bool(_ENDS.search(before) and _BEGINS.match(after))


def joined(words: Iterable[str]) -> str:
    """The words as a text of their language."""
    out: list[str] = []
    for word in words:
        out.append(word if not out or together(out[-1], word) else f" {word}")
    return "".join(out)


def pieces(text: str) -> list[tuple[str, bool]]:
    """What a person has written, for the clock: words, and in this writing single signs. With each,
    whether it goes on from the one before it without a space."""
    return [(piece, i > 0) for word in text.split() for i, piece in enumerate(_PIECE.findall(word))]


def size(text: str) -> int:
    """How much is said, in letters of an alphabet; vowels above and below the line are none."""
    return sum((2 if ord(c) > 0x2FFF else 1) for c in SIGN.findall(text) if c.isalnum())


def count(text: str) -> int:
    """Words, as an eye reads them: two Chinese signs or four Thai letters are about one."""
    signs = size(text)
    if not signs:
        return len(text.split())
    others = [word for word in SIGN.sub(" ", text).split() if any(c.isalnum() for c in word)]
    return math.ceil(signs / 4) + len(others)
