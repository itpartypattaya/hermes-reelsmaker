"""Noto Sans for the writing that Inter does not have: Chinese, Japanese, Korean, Thai and others.

One file for one language, from one named version of the repository of Google Fonts, checked by its
sum and brought once, after the person's yes to that very file. Inter, or the font of the brand,
stays the first; Noto draws only the characters that it lacks.

Chinese and Japanese share their codes and draw them differently, so the language of the reel
chooses the file, and when that says nothing, the characters themselves.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

from . import fetch
from .fonts import BadFont, letters, missing
from .project import ProjectError

SOURCE = "https://raw.githubusercontent.com/google/fonts/"  # OFL 1.1, a copy beside every font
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
KANA = re.compile("[\u3041-\u30ff\u31f0-\u31ff\uff66-\uff9f]")
# Chinese characters, kana and the punctuation they share.
EAST = re.compile(
    "[\u2e80-\u312f\u3190-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef\U00020000-\U000323af]"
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


def lacking(texts: Iterable[tuple[Path, str]], lang: str | None) -> dict[str, str]:
    """{name of a Noto font: the characters that are its business}, for texts with the font each
    of them is written in. `lang` is the language of the reel."""
    foreign: dict[Path, str] = {}
    whole = ""
    for path, text in texts:
        if signs := "".join(filter(_script, text)):
            foreign[path] = foreign.get(path, "") + signs
            whole += signs
    # Russian and English end here, no file is opened for them.
    gone = ""
    for path, signs in foreign.items():
        try:
            gone += missing(path, signs)
        except BadFont:  # a font of the brand that was damaged since it came in
            gone += signs
    east = _east(whole, lang)
    out: dict[str, str] = {}
    for char in dict.fromkeys(gone):
        name = east if (script := _script(char)) == "east" else script
        out[name] = out.get(name, "") + char
    return out


def _script(char: str) -> str:
    for name, signs in SCRIPTS.items():
        if signs.match(char):
            return name
    return "east" if EAST.match(char) else ""


def _east(text: str, lang: str | None) -> str:
    """Whose drawing of the characters that Chinese, Japanese and Korean have in common."""
    lang = (lang or "").lower()
    if lang in ("yue", "zh-tw", "zh-hk", "zh-mo", "zh-hant"):
        return "noto-sans-tc"
    kin, korean = lang.partition("-")[0], SCRIPTS["noto-sans-kr"]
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
    return [name for name in FONTS if path_of(home, name).exists()]


def family(name: str) -> str:
    """Its name on the page. Another version of the file is another font."""
    return f"{name}-{FONTS[name].sha256[:8]}"


def offered(name: str) -> str:
    """What the person has to know before a yes."""
    font = FONTS[name]
    return (
        f"{font.title}, a free font for {font.language} (licence OFL), {font.size / 1e6:.1f} MB "
        "from github.com, the repository google/fonts"
    )


def check(name: str) -> None:
    if name not in FONTS:
        raise NoFont(f"There is no font {name!r} to download: use {', '.join(FONTS)}.")


def download(home: Path, name: str, tick: Callable[[int], None] = lambda have: None) -> None:
    """Only after the person's yes. What has come stays, so the next try goes on from there."""
    check(name)
    try:
        path = fetch.download(_wanted(name), folder(home), tick)
        letters(path)
    except (ProjectError, OSError, BadFont) as error:
        raise NoFont(f"The font {FONTS[name].title} did not come: {error}") from error
