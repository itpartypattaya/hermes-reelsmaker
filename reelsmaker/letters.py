"""Scripts without spaces between words: Chinese, Japanese, Thai, Lao, Khmer, Burmese.

Whisper cuts these languages by its tokens, which are nearly single characters, "signs" below. This
module holds the one rule for whether a space goes between two pieces of a text. Where a word ends
only a dictionary knows: the page uses the one built into the browser (`stage/letters.ts`), the
checks compare sign by sign.

Korean has spaces between words and needs none of this.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable

# Han and kana. In our estimates a sign is as wide as two letters and is half a word.
WIDE = (
    "\u3005-\u3007\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fc-\u30ff\u31f0-\u31ff\u3400-\u4dbf"
    "\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U000323af"
)
# Thai, Lao, Burmese and Khmer with the vowels and tones above and below; no digits and no ฿.
NARROW = (
    "\u0e01-\u0e3a\u0e40-\u0e4e\u0e81-\u0ece\u0edc-\u0edf\u1000-\u103f\u1050-\u108f\u109a-\u109f"
    "\u1780-\u17d3\u17dd"
)
SIGNS = WIDE + NARROW
# Full-width punctuation: the space beside it is a part of the mark itself.
MARKS = "\u3001-\u3004\u3008-\u301f\u30fb\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65"

SIGN = re.compile(f"[{SIGNS}]")
_ENDS = re.compile(rf"(?:[{MARKS}]|[{SIGNS}][^\w]*)$")
_BEGINS = re.compile(rf"(?:[{MARKS}]|[^\w]*[{SIGNS}])")
_OPEN_END, _OPEN_BEGIN = re.compile(f"[{MARKS}]$"), re.compile(f"[{MARKS}]")
_PIECE = re.compile(
    rf"[{SIGNS}][^\w]*|[^{SIGNS}]+"
)  # a sign with its vowels, tones and punctuation


def together(before: str, after: str) -> bool:
    """Whether no space goes between. Beside a Latin word or a number one does: 用 iPhone 拍."""
    if _OPEN_END.search(before) or _OPEN_BEGIN.match(after):
        return True
    return bool(_ENDS.search(before) and _BEGINS.match(after))


def joined(words: Iterable[str]) -> str:
    """The words as one text, with spaces only where their script has them."""
    out: list[str] = []
    for word in words:
        out.append(word if not out or together(out[-1], word) else f" {word}")
    return "".join(out)


def pieces(text: str) -> list[tuple[str, bool]]:
    """A written text in pieces that can be timed: words, or single signs. With each piece,
    whether it follows the one before it without a space."""
    return [(piece, i > 0) for word in text.split() for i, piece in enumerate(_PIECE.findall(word))]


def size(text: str) -> int:
    """The length of the signs alone, in letters; vowels and tones above and below do not count."""
    return sum((2 if ord(c) > 0x2FFF else 1) for c in SIGN.findall(text) if c.isalnum())


def count(text: str) -> int:
    """About how many words there are to read: two Chinese signs or four Thai letters are one."""
    signs = size(text)
    if not signs:
        return len(text.split())
    others = [word for word in SIGN.sub(" ", text).split() if any(c.isalnum() for c in word)]
    return math.ceil(signs / 4) + len(others)
