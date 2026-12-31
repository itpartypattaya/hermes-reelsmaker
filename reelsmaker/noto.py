"""Noto Sans for the writing that Inter does not have: Chinese, Japanese, Korean, Thai and others.

One file for one language, from one named version of the repository of Google Fonts, checked by its
sum and brought once, after the person's yes to that very file. Inter, or the font of the brand,
stays the first; Noto draws only the characters that it lacks.

Chinese and Japanese share their codes and draw them differently, so the language of the reel
chooses the file, and when that says nothing, the characters themselves.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from . import fetch
from .fonts import BadFont, letters, missing
from .project import ProjectError

HOST = "raw.githubusercontent.com"
SOURCE = f"https://{HOST}/google/fonts/"  # OFL 1.1, a copy beside every font
VERSION = "d50d12f162efc7bde4ce60f64b03949c56c9f317"


class Font(NamedTuple):
    title: str
    language: str
    file: str
    size: int
    sha256: str


FONTS = {
    "noto-sans-sc": Font(
        "Noto Sans SC",
        "Simplified Chinese",
        "ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
        17_772_300,
        "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
    ),
    "noto-sans-tc": Font(
        "Noto Sans TC",
        "Traditional Chinese",
        "ofl/notosanstc/NotoSansTC%5Bwght%5D.ttf",
        11_941_968,
        "864727d210d54f2537bbe23b3a839436c3992af72de9322af5270897246bd44f",
    ),
    "noto-sans-jp": Font(
        "Noto Sans JP",
        "Japanese",
        "ofl/notosansjp/NotoSansJP%5Bwght%5D.ttf",
        9_589_900,
        "c2f3b4d463500a2ddcd3849cded1fceeb9fd6d1c32e6cbecd568453ba50fc68f",
    ),
    "noto-sans-kr": Font(
        "Noto Sans KR",
        "Korean",
        "ofl/notosanskr/NotoSansKR%5Bwght%5D.ttf",
        10_414_588,
        "194018e6b2b293a7964f037b25c0249ce1418bc9ab3c971060a03aa57861e252",
    ),
    "noto-sans-thai": Font(
        "Noto Sans Thai",
        "Thai",
        "ofl/notosansthai/NotoSansThai%5Bwdth,wght%5D.ttf",
        218_652,
        "5a1c559bb539583c8a1fd99d1c5b9491e5e14478c9cd2bd0970d5c3096cc9ef8",
    ),
    "noto-sans-lao": Font(
        "Noto Sans Lao",
        "Lao",
        "ofl/notosanslao/NotoSansLao%5Bwdth,wght%5D.ttf",
        176_620,
        "9608b94603a82d09a8038946f9775242f99e3b3459b7f1e4d5b335b578cd7ab3",
    ),
    "noto-sans-khmer": Font(
        "Noto Sans Khmer",
        "Khmer",
        "ofl/notosanskhmer/NotoSansKhmer%5Bwdth,wght%5D.ttf",
        359_788,
        "f37a8431a0c5d5ed2f81a767417546aca576a81fb7eff9c924d46aecf828f2ca",
    ),
    "noto-sans-myanmar": Font(
        "Noto Sans Myanmar",
        "Burmese",
        "ofl/notosansmyanmar/NotoSansMyanmar%5Bwdth,wght%5D.ttf",
        784_832,
        "7abbbfbe2514105d7ce94937aee3feb2ba89b73a256c8b77b5866bd9b83e32ec",
    ),
}
# Letters alone: Chinese has the marks ・ and ー too.
KANA = re.compile(
    "[\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff\uff66-\uff6f\uff71-\uff9d]"
)
# Chinese characters, kana and the punctuation they share.
HAN = re.compile("[\u4e00-\u9fff]")
EAST = re.compile(
    "[\u2e80-\u312f\u3190-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef\U00020000-\U000323af]"
)
LARGEST = "noto-sans-sc"
TAGS = (
    ({"hant"}, "noto-sans-tc"),
    ({"hans"}, "noto-sans-sc"),
    ({"yue", "tw", "hk", "mo"}, "noto-sans-tc"),
    ({"cn", "sg"}, "noto-sans-sc"),
)
SCRIPTS = {
    "noto-sans-kr": re.compile("[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7ff]"),
    "noto-sans-thai": re.compile("[\u0e01-\u0e3a\u0e40-\u0e5b]"),  # no ฿: Russian prices have it
    "noto-sans-lao": re.compile("[\u0e80-\u0eff]"),
    "noto-sans-khmer": re.compile("[\u1780-\u17ff\u19e0-\u19ff]"),
    "noto-sans-myanmar": re.compile("[\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f]"),
}


class NoFont(ProjectError):
    code = "no_font"


# --- which one --------------------------------------------------------------------------------


def lacking(
    texts: Iterable[tuple[Path, str]], lang: str | None, home: Path | None = None
) -> dict[str, str]:
    """{name of a Noto font: the characters that are its business}, for texts with the font each
    of them is written in. `lang` is the language of the reel; `home` has the fonts that came.

    The browser takes the first font that has a character, so the order matters: the one of the
    language goes first, then the largest, then the others as they stand in FONTS."""
    foreign: dict[Path, str] = {}
    for path, text in texts:
        if signs := "".join(filter(_script, text)):
            foreign[path] = foreign.get(path, "") + signs
    # Russian and English end here, no file is opened for them.
    gone = whole = ""
    for path, signs in foreign.items():
        if lost := lost_in(path, signs):  # what has its font says nothing of the rest
            gone += lost
            whole += signs
    east = _east(whole, lang)
    found: dict[str, str] = {}
    for char in dict.fromkeys(gone):
        name = east if (script := _script(char)) == "east" else script
        found[name] = found.get(name, "") + char
    if home and east in found and east in installed(home):
        # Korean and Japanese fonts have only a part of the Chinese characters, the largest has all.
        rest = "".join(HAN.findall(missing(path_of(home, east), found[east])))
        if rest and east != LARGEST:
            found[LARGEST] = rest
    return {name: found[name] for name in dict.fromkeys([east, LARGEST, *FONTS]) if name in found}


def lost_in(path: Path, signs: str) -> str:
    try:
        return missing(path, signs)
    except BadFont:  # a font of the brand that was damaged since it came in
        return signs


def _script(char: str) -> str:
    for name, signs in SCRIPTS.items():
        if signs.match(char):
            return name
    return "east" if EAST.match(char) else ""


def _east(text: str, lang: str | None) -> str:
    """Whose drawing of the characters that Chinese, Japanese and Korean have in common."""
    parts = re.split("[-_]", (lang or "").lower())
    kin, korean = parts[0], SCRIPTS["noto-sans-kr"]
    if kin in ("zh", "yue"):  # zh-hant-hk: the writing is stronger than the place
        for signs, name in TAGS:
            if signs & set(parts):
                return name
    if kin == "ja" or (kin not in ("zh", "ko") and KANA.search(text)):
        return "noto-sans-jp"
    if kin == "ko" or (kin != "zh" and korean.search(text)):
        return "noto-sans-kr"
    return "noto-sans-tc" if _traditional(text) else "noto-sans-sc"


def _traditional(text: str) -> bool:
    """The old encodings of the mainland and of Taiwan hold one way of writing each."""

    def only(here: str, there: str) -> int:
        return sum(_in(char, here) and not _in(char, there) for char in EAST.findall(text))

    return only("big5", "gb2312") > only("gb2312", "big5")


def _in(char: str, encoding: str) -> bool:
    try:
        return bool(char.encode(encoding))
    except UnicodeEncodeError:
        return False


# --- the files --------------------------------------------------------------------------------


def folder(home: Path) -> Path:
    """`home` is the data folder of the plugin."""
    return home / "fonts"


def _wanted(name: str) -> dict:
    """As `fetch.download` knows files, see `tinyasr._wanted`."""
    font = FONTS[name]
    return {
        "link": name,
        "url": f"{SOURCE}{VERSION}/{font.file}",
        "name": f"{font.title}.ttf",
        "size": font.size,
        "sha256": font.sha256,
        "mark": None,
        "suffix": ".ttf",
        "goes_on": True,
    }


def path_of(home: Path, name: str) -> Path:
    return fetch.parts_of(_wanted(name), folder(home))[0]


def installed(home: Path) -> list[str]:
    """Those that are here and whole: no browser draws with a damaged one."""
    return [name for name in FONTS if _whole(path_of(home, name), FONTS[name])]


def _whole(path: Path, font: Font) -> bool:
    try:
        facts = path.stat()
        return facts.st_size == font.size and _sum(path, facts.st_mtime_ns) == font.sha256
    except OSError:
        return False


@lru_cache(maxsize=2 * len(FONTS))
def _sum(path: Path, changed: int) -> str:
    """Read once for every change of the file: the Studio asks every second."""
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def family(name: str) -> str:
    """Its name on the page. Another version of the file is another font."""
    return f"{name}-{FONTS[name].sha256[:8]}"


def offered(name: str) -> str:
    """What the person has to know before a yes."""
    font = FONTS[name]
    return (
        f"{font.title}, a free font for {font.language} (licence OFL), {font.size / 1e6:.1f} MB "
        f"from {HOST}, the repository google/fonts of GitHub"
    )


def check(name: str) -> None:
    if name not in FONTS:
        raise NoFont(f"There is no font {name!r} to download: use {', '.join(FONTS)}.")


def download(home: Path, name: str, tick: Callable[[int], None] = lambda have: None) -> None:
    """Only after the person's yes. What has come stays, so the next try goes on from there."""
    check(name)
    try:
        if name not in installed(home):
            path_of(home, name).unlink(missing_ok=True)  # a damaged one
        letters(fetch.download(_wanted(name), folder(home), tick))
    except fetch.Lost as error:
        raise NoFont(
            f"The font {FONTS[name].title} did not come: the line to {HOST} broke. What has come "
            "is kept: the same call goes on from there."
        ) from error
    except (ProjectError, OSError, BadFont) as error:
        raise NoFont(f"The font {FONTS[name].title} did not come: {error}") from error
