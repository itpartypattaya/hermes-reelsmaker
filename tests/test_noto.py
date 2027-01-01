"""Writing that Inter does not have: which Noto font is offered, how it comes, and what it changes.

No test asks the network: the file of the font is made here, Inter with a few more characters.
"""

import hashlib
import json
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import Bench
from disk import DATA, OTHER, Disk, lead
from test_letters import KETTLE, speaking

from reelsmaker import brand, checks, fetch, fonts, jobs, noto, render, texts

THAI = "สวั สดี ครั บ".split()


def borrowed(shapes: dict[str, str]) -> bytes:
    """Inter that has these characters too, each in the shape of another letter: {"买": "W"}. A
    browser draws with it, so a test can see by the width which font a character has come from."""
    data = brand.INTER.read_bytes()
    count = struct.unpack_from(">H", data, 4)[0]
    rows = [struct.unpack_from(">4sLLL", data, 12 + 16 * i) for i in range(count)]
    at = next(start for tag, _, start, _ in rows if tag == b"cmap")
    glyphs = {}
    for i in range(struct.unpack_from(">H", data, at + 2)[0]):
        table = at + struct.unpack_from(">HHL", data, at + 4 + 8 * i)[2]
        if struct.unpack_from(">H", data, table)[0] == 12:
            for k in range(struct.unpack_from(">L", data, table + 12)[0]):
                first, last, glyph = struct.unpack_from(">LLL", data, table + 16 + 12 * k)
                glyphs |= {code: glyph + code - first for code in range(first, last + 1)}
    ours = sorted((ord(char), glyphs[ord(shape)]) for char, shape in shapes.items())
    groups = b"".join(struct.pack(">LLL", code, code, glyph) for code, glyph in ours)
    cmap = struct.pack(">HHHHL", 0, 1, 3, 10, 12)
    cmap += struct.pack(">HHLLL", 12, 0, 16 + len(groups), 0, len(ours)) + groups
    data += b"\0" * (-len(data) % 4)
    rows = [(t, c, len(data), len(cmap)) if t == b"cmap" else (t, c, s, n) for t, c, s, n in rows]
    return data[:12] + b"".join(struct.pack(">4sLLL", *row) for row in rows) + data[
        12 + 16 * count :
    ] + cmap  # fmt: skip


def comes(monkeypatch, home: Path, name: str, content: bytes, noto=noto) -> Path:
    """The font as a finished download leaves it."""
    known = {"size": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    monkeypatch.setitem(noto.FONTS, name, noto.FONTS[name]._replace(**known))
    path = noto.path_of(home, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def covering(text: str) -> bytes:
    return borrowed(dict.fromkeys(text, "W"))


def home_of(bench: Bench) -> Path:
    return brand.home_of(bench.project)


def codes(found: list[dict]) -> list[str]:
    return [each["code"] for each in found if each["code"] in ("other_writing", "no_letter")]


# --- which one --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "lang", "names"),
    [
        ("买水壶", "zh", ["noto-sans-sc"]),
        ("買水壺時的錯誤", "zh", ["noto-sans-tc"]),  # Whisper says "zh" of both
        ("水", "zh-tw", ["noto-sans-tc"]),
        ("水", "yue", ["noto-sans-tc"]),
        ("水", "zh", ["noto-sans-sc"]),
        ("水", "ja", ["noto-sans-jp"]),  # the same code, another drawing
        ("水", "ko", ["noto-sans-kr"]),
        ("ケトルを買う", "ja", ["noto-sans-jp"]),
        ("Слово 水 по-японски みず", "ru", ["noto-sans-jp"]),
        ("Слово 水 по-китайски", "ru", ["noto-sans-sc"]),
        ("水", None, ["noto-sans-sc"]),
        ("안녕하세요", "ko", ["noto-sans-kr"]),
        ("สวัสดี ๑๒", "th", ["noto-sans-thai"]),
        ("ສະບາຍດີ", "lo", ["noto-sans-lao"]),
        ("សួស្តី", "km", ["noto-sans-khmer"]),
        ("မင်္ဂလာပါ", "my", ["noto-sans-myanmar"]),
        ("买 и สวัสดี", "ru", ["noto-sans-sc", "noto-sans-thai"]),
        # The tag is read part by part, and what it says of the writing is stronger than the text.
        ("水", "zh-hant-tw", ["noto-sans-tc"]),
        ("水", "zh_hk", ["noto-sans-tc"]),
        ("水", "zh-hant-cn", ["noto-sans-tc"]),
        ("水", "zh-yue-hk", ["noto-sans-tc"]),
        ("買水壺時的錯誤", "zh-hans", ["noto-sans-sc"]),
        ("買水壺時的錯誤", "zh-hans-hk", ["noto-sans-sc"]),
        ("買水壺時的錯誤", "zh-cn", ["noto-sans-sc"]),
        ("水", "ja-jp", ["noto-sans-jp"]),
        # Marks that Chinese has too say nothing of the language, a letter of kana does.
        ("中文・", "ru", ["noto-sans-sc"]),
        ("列奥纳多・达・芬奇", None, ["noto-sans-sc"]),
        ("中文ー゠", "ru", ["noto-sans-sc"]),
        ("水・ミ", "ru", ["noto-sans-jp"]),
        ("Привет, 150 ฿ — «ok» 😀", "ru", []),
        ("Hello, it’s №1…", "en", []),
    ],
)
def test_the_language_of_the_reel_chooses_the_font_and_then_the_characters(text, lang, names):
    found = noto.lacking([(brand.INTER, text)], lang)
    assert list(found) == names
    told = "".join(found.values())
    assert set(told) == set(fonts.missing(brand.INTER, text)) - {"😀"}


@pytest.mark.parametrize(
    ("text", "lang", "names"),
    [
        ("한骨", "ja", ["noto-sans-jp", "noto-sans-kr"]),
        ("한骨", "zh", ["noto-sans-sc", "noto-sans-kr"]),
        ("한骨", "zh-tw", ["noto-sans-tc", "noto-sans-kr"]),
        ("한骨", "ko", ["noto-sans-kr"]),
        ("한骨み", "ru", ["noto-sans-jp", "noto-sans-kr"]),
        ("ส骨", "zh", ["noto-sans-sc", "noto-sans-thai"]),
    ],
)
def test_the_order_of_the_characters_does_not_choose_their_drawing(text, lang, names):
    """The browser takes the first font that has a character, and the Korean one has 骨 too."""
    for said in (text, text[::-1]):
        assert list(noto.lacking([(brand.INTER, said)], lang)) == names, said


def test_a_brand_font_that_has_the_characters_needs_no_other(tmp_path):
    own = tmp_path / "own.ttf"
    own.write_bytes(covering("买水壶"))
    assert noto.lacking([(own, "买水壶")], "zh") == {}
    assert noto.lacking([(own, "买水"), (brand.INTER, "壶")], "zh") == {"noto-sans-sc": "壶"}


def test_only_the_writing_that_lacks_its_letters_says_which_language_it_is(tmp_path):
    """The Korean title has its font, so the Chinese captions beside it are Chinese."""
    own = tmp_path / "own.ttf"
    own.write_bytes(covering("서울"))
    found = noto.lacking([(own, "서울"), (brand.INTER, "买水壶")], "ru")
    assert found == {"noto-sans-sc": "买水壶"}


def test_what_the_font_of_the_language_does_not_have_comes_from_the_largest(root, monkeypatch):
    """Noto Sans KR has 水 and has no 买: a quotation in a Korean reel."""
    bench = speaking(root, ["서울", "买", "水"], lang="ko")

    def offered() -> list[str]:
        found = [each for each in checks.written(bench.project, bench.reel) if codes([each])]
        return [name for name in noto.FONTS for each in found if f"font={name}," in each["text"]]

    assert offered() == ["noto-sans-kr"]
    comes(monkeypatch, home_of(bench), "noto-sans-kr", covering("서울水"))
    assert offered() == ["noto-sans-sc"]
    comes(monkeypatch, home_of(bench), "noto-sans-sc", covering("买水"))
    assert offered() == []
    names = [noto.family("noto-sans-kr"), noto.family("noto-sans-sc")]
    assert render.stage_of(bench.project, bench.reel)["fonts"]["more"] == names


def test_no_font_is_opened_for_russian_and_english(tmp_path):
    """A file that is not there would raise. The sign of the baht is no Thai writing."""
    assert noto.lacking([(tmp_path / "none.ttf", "Привет, hello, 150 ฿")], "ru") == {}


# --- what is said, before and after -----------------------------------------------------------


def test_the_font_is_offered_with_its_size_and_source_and_nothing_comes_by_itself(root):
    bench = speaking(root, KETTLE)
    bench.edit({"op": "set", "cover": {"text": "水壶"}})
    found = [each for each in checks.written(bench.project, bench.reel) if codes([each])]
    assert codes(found) == ["other_writing"]
    said = found[0]["text"]
    for need in (
        "17.8 MB",
        "raw.githubusercontent.com",
        "OFL",
        "Simplified Chinese",
        "font=noto-sans-sc",
        "yes",
    ):
        assert need in said, need
    assert found[0]["ids"] == ["cover", "captions"] and found[0]["at"] == 0
    assert not noto.folder(home_of(bench)).exists()


def test_what_is_not_shown_asks_for_no_font(root):
    """The word was corrected into Russian, or the reel has no captions."""
    bench = speaking(root, ["Привет", "水"], lang="ru")
    assert codes(checks.written(bench.project, bench.reel)) == ["other_writing"]
    bench.edit({"op": "caption", "clip": "c1", "words": ["w2"], "text": "вода"})
    assert codes(checks.written(bench.project, bench.reel)) == []
    silent = speaking(root, KETTLE)
    brand.save(home_of(silent), "kettle", {"style": "none"})
    silent.edit({"op": "set", "brand": "kettle"})
    assert codes(checks.written(silent.project, silent.reel)) == []


def test_a_small_line_of_a_cover_without_a_title_asks_for_no_font(talk):
    """The renderer draws a cover only when it has its large text."""
    talk.edit({"op": "set", "cover": {"small": "中文", "text": "Чай"}})
    talk.edit({"op": "set", "cover": {"text": None}})
    assert codes(checks.written(talk.project, talk.reel)) == []
    talk.edit({"op": "set", "cover": {"small": "中文", "text": "Чай"}})
    assert codes(checks.written(talk.project, talk.reel)) == ["other_writing"]


@pytest.fixture
def two_fonts(talk) -> Bench:
    """A brand whose titles have 水 in their font and whose other lines have 壶 in theirs."""
    look = {"fonts": {}}
    for role, sign in (("heading", "Чай水"), ("body", "Чай壶")):
        path = talk.project.folder / f"{role}.ttf"
        path.write_bytes(covering(sign))
        look["fonts"][role] = str(path)
    brand.save(home_of(talk), "two", look)
    talk.edit({"op": "set", "brand": "two"})
    return talk


def test_every_line_of_the_card_is_checked_by_the_font_it_is_drawn_with(two_fonts):
    """The small line of the card at the end is in the font of the captions."""
    bench = two_fonts
    card = {"op": "add_scene", "type": "cta", "at": "end"}

    def gone(large: str, small: str) -> str:
        bench.edit({**card, "props": {"text": large, "small": small}})
        name = bench.reel.data["scenes"][-1]["id"]
        text = {"id": name, "kind": "cta", "from": 0, "to": 30, "size": 100, "color": "#FFFFFF"}
        text |= {"under": "#000000", "box": [60, 700, 900, 900], "text": f"{large} {small}"}
        found = checks.drawn(bench.project, bench.reel, [text])
        bench.edit({"op": "remove_scene", "scene": name})
        return "".join(each["what"] for each in found if each["code"] == "no_letter")

    # What a font to download would draw is told by the offer, so the signs here are of no language.
    assert gone("Чай水", "Чай壶") == ""
    assert gone("Чай😀", "Чай") == "😀"
    assert gone("Чай", "Чай😀") == "😀"


def test_the_offer_names_the_lines_whose_font_lacks_the_character(two_fonts):
    """水 is in the font of the title, and the caption with it is what will be an empty box."""
    bench = two_fonts
    bench.edit(
        {"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "水"}},
        {"op": "caption", "clip": "c1", "words": ["w9"], "text": "水"},
    )
    found = [each for each in checks.written(bench.project, bench.reel) if codes([each])]
    assert [each["ids"] for each in found] == [["captions"]]
    assert found[0]["at"] > 0, "the moment of the word, not that of the title"


def test_with_the_font_nothing_is_offered_and_nothing_is_missing(root, monkeypatch):
    bench = speaking(root, KETTLE)
    text = {"id": "captions", "kind": "captions", "from": 0, "to": 30, "size": 60}
    text |= {"box": [60, 1300, 800, 1400], "color": "#FFFFFF", "under": "#000000"}
    text["text"] = "买水壶😀"

    def drawn() -> list[tuple[str, str]]:
        found = checks.drawn(bench.project, bench.reel, [text])
        return [(each["code"], each["what"]) for each in found if codes([each])]

    assert drawn() == [("no_letter", "😀")], "the offer has told of the others"
    comes(monkeypatch, home_of(bench), "noto-sans-sc", covering("".join(KETTLE)))
    assert codes(checks.written(bench.project, bench.reel)) == []
    assert drawn() == [("no_letter", "😀")]


def test_a_character_that_noto_lacks_too_is_told(root, monkeypatch):
    bench = speaking(root, ["买", "水"])
    comes(monkeypatch, home_of(bench), "noto-sans-sc", covering("买"))
    text = {"id": "captions", "kind": "captions", "from": 0, "to": 30, "size": 60, "text": "买水"}
    text |= {"box": [60, 1300, 800, 1400], "color": "#FFFFFF", "under": "#000000"}
    found = checks.drawn(bench.project, bench.reel, [text])
    assert [each["what"] for each in found if codes([each])] == ["水"]


def test_the_page_gets_the_font_only_for_a_reel_that_needs_it(root, talk, monkeypatch):
    bench = speaking(root, KETTLE)
    plain = {"heading": "Inter", "body": "Inter"}
    assert render.stage_of(bench.project, bench.reel)["fonts"] == plain
    before = jobs.result_path(bench.project, "draft", bench.reel)
    russian = jobs.result_path(talk.project, "draft", talk.reel)
    path = comes(monkeypatch, home_of(bench), "noto-sans-sc", covering("".join(KETTLE)))
    name = noto.family("noto-sans-sc")
    assert render.stage_of(bench.project, bench.reel)["fonts"] == {**plain, "more": [name]}
    look = brand.Look(bench.project, None)
    assert texts.more_fonts(bench.project, bench.reel, look) == {name: path}
    assert jobs.result_path(bench.project, "draft", bench.reel) != before, "the draft is an old one"
    assert render.stage_of(talk.project, talk.reel)["fonts"] == plain
    assert jobs.result_path(talk.project, "draft", talk.reel) == russian


def finished(bench: Bench) -> tuple[Path, Path]:
    """A draft of this edit as the renderer leaves it: the video for the person, and the one
    without graphics that the Studio plays."""
    files = [jobs.result_path(bench.project, kind, bench.reel) for kind in ("draft", "base")]
    for file in files:
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(b"film")
    fonts = sorted(render.stage_of(bench.project, bench.reel)["fonts"].get("more", []))
    note = {"drawn": [{"code": "no_letter", "text": "The font has no 😀", "at": 0}], "fonts": fonts}
    files[1].with_suffix(".json").write_text(json.dumps(note), encoding="utf-8")
    return files[0], files[1]


def test_after_the_font_the_old_draft_is_still_there_and_is_an_old_one(root, monkeypatch):
    """Its film stays on the screen of the Studio, for no letter is in it. The next "draft" makes
    a new one all the same, and the remarks of the old one are not those of the new."""
    bench = speaking(root, KETTLE)
    begun: list = []
    monkeypatch.setattr(jobs, "_spawn", lambda project, python, state: begun.append(state["kind"]))
    draft, base = finished(bench)
    assert not jobs.font_has_come(bench.project, bench.reel)
    assert jobs.start(bench.project, "draft", wait=0)["state"] == "done" and not begun
    assert "no_letter" in codes(jobs.found(bench.project, bench.reel)["findings"])

    comes(monkeypatch, home_of(bench), "noto-sans-sc", covering("".join(KETTLE)))
    assert jobs.result_path(bench.project, "base", bench.reel) == base
    assert jobs.result_path(bench.project, "draft", bench.reel) != draft
    assert jobs.font_has_come(bench.project, bench.reel)
    assert codes(jobs.found(bench.project, bench.reel)["findings"]) == []
    jobs.start(bench.project, "draft", wait=0)
    assert begun == ["draft"]
    new, _ = finished(bench)
    assert new != draft and not jobs.font_has_come(bench.project, bench.reel)

    (bench.project.folder / "jobs" / "state.json").unlink()  # that work has ended
    noto.path_of(home_of(bench), "noto-sans-sc").write_bytes(b"")
    jobs.start(bench.project, "draft", wait=0)
    assert begun == ["draft", "draft"], "or the offer to update would do nothing"


def test_the_renderer_leaves_word_of_the_fonts_it_drew_with(root, monkeypatch):
    """Otherwise every draft with such a font would be an old one for ever. A font that comes
    while the reel is drawn is not in the picture yet."""
    bench = speaking(root, ["서울", "买"], lang="ko")
    comes(monkeypatch, home_of(bench), "noto-sans-kr", covering("서울"))

    def draw(meanwhile=lambda: None) -> None:
        def made(job, folder, out, kind, base, say, cover):
            meanwhile()
            for file in (out, base):
                file.write_bytes(b"film")
            return {"used": [], "texts": [], "title": None}

        monkeypatch.setattr(render, "render", made)
        monkeypatch.setattr(render.media, "probe", lambda path: None)
        monkeypatch.setattr(jobs.color, "find", lambda *_: None)  # there is no film to look at
        jobs._draw(bench.project, bench.reel, "draft", lambda **news: None)

    draw()
    assert not jobs.font_has_come(bench.project, bench.reel)
    draw(lambda: comes(monkeypatch, home_of(bench), "noto-sans-sc", covering("买")))
    assert jobs.font_has_come(bench.project, bench.reel)
    draw()
    assert not jobs.font_has_come(bench.project, bench.reel), "two fonts, in whatever order"


# --- the download -----------------------------------------------------------------------------


@pytest.fixture
def disk(monkeypatch):
    """The repository of Google Fonts, on this computer: a font in it is DATA."""
    server = Disk()
    monkeypatch.setattr(noto, "SOURCE", "https://files.example/")
    facts = {"size": len(DATA), "sha256": hashlib.sha256(DATA).hexdigest()}
    monkeypatch.setattr(
        noto, "FONTS", {name: font._replace(**facts) for name, font in noto.FONTS.items()}
    )
    monkeypatch.setattr(noto, "letters", lambda path: frozenset())
    monkeypatch.setattr(fetch, "dial", lead(server.server_port, fetch.dial))
    monkeypatch.setattr(fetch, "PAUSES", (0, 0))
    yield server
    server.shutdown()
    server.server_close()


def test_the_real_list_names_a_version_and_the_sum_of_every_file():
    assert len(noto.VERSION) == 40 and int(noto.VERSION, 16)
    for name, font in noto.FONTS.items():
        assert len(font.sha256) == 64 and int(font.sha256, 16), name
        assert font.file.endswith(".ttf") and "[" not in font.file, "an address, not a file name"


def test_one_font_comes_alone_once_and_from_the_named_version(disk, tmp_path):
    noto.download(tmp_path, "noto-sans-jp")
    noto.download(tmp_path, "noto-sans-jp")
    assert disk.asked == [(f"/{noto.VERSION}/ofl/notosansjp/NotoSansJP%5Bwght%5D.ttf", 0)]
    assert noto.installed(tmp_path) == ["noto-sans-jp"]


def test_a_broken_line_leaves_no_half_of_a_font_and_goes_on(disk, tmp_path):
    disk.cuts, disk.cut_at = 3, 700_001
    disk.ranges = True

    def stop(have):
        if have > 600_000:
            raise jobs.Stopped

    with pytest.raises(jobs.Stopped):
        noto.download(tmp_path, "noto-sans-sc", stop)
    assert noto.installed(tmp_path) == []
    noto.download(tmp_path, "noto-sans-sc")
    assert noto.installed(tmp_path) == ["noto-sans-sc"]
    assert noto.path_of(tmp_path, "noto-sans-sc").read_bytes() == DATA
    assert disk.asked[1][1] > 500_000, "what had come was not asked for again"


@pytest.mark.parametrize("damage", ["cut", "empty", "other"])
def test_a_damaged_font_counts_as_none_and_comes_anew(disk, tmp_path, damage):
    """A full disk or a program that cleans up. The file was seen whole a moment before."""
    noto.download(tmp_path, "noto-sans-thai")
    assert noto.installed(tmp_path) == ["noto-sans-thai"]
    path = noto.path_of(tmp_path, "noto-sans-thai")
    path.write_bytes({"cut": DATA[:7], "empty": b"", "other": OTHER}[damage])
    assert noto.installed(tmp_path) == []
    noto.download(tmp_path, "noto-sans-thai")
    assert noto.installed(tmp_path) == ["noto-sans-thai"]
    assert path.read_bytes() == DATA and len(disk.asked) == 2


def test_a_reel_with_a_damaged_font_is_as_one_without_it(root, monkeypatch):
    """It is offered again, the page is not given a file that no browser opens, and what else the
    font of the reel lacks is told as before."""
    bench = speaking(root, KETTLE)
    path = comes(monkeypatch, home_of(bench), "noto-sans-sc", covering("".join(KETTLE)))
    look = brand.Look(bench.project, None)
    assert texts.more_fonts(bench.project, bench.reel, look)
    path.write_bytes(path.read_bytes()[:9])
    assert codes(checks.written(bench.project, bench.reel)) == ["other_writing"]
    assert texts.more_fonts(bench.project, bench.reel, look) == {}
    assert "more" not in render.stage_of(bench.project, bench.reel)["fonts"]
    text = {"id": "captions", "kind": "captions", "from": 0, "to": 30, "size": 60, "text": "买😀"}
    text |= {"box": [60, 1300, 800, 1400], "color": "#FFFFFF", "under": "#000000"}
    found = checks.drawn(bench.project, bench.reel, [text])
    assert [each["what"] for each in found if each["code"] == "no_letter"] == ["😀"]


def test_a_font_whose_line_broke_is_asked_for_by_the_same_call(disk, tmp_path):
    """The words for a link of the person fit no font: they gave none, and 0 of 0 MB is nothing."""
    disk.cuts, disk.cut_at = 99, 0
    with pytest.raises(noto.NoFont) as told:
        noto.download(tmp_path, "noto-sans-thai")
    assert "same call" in str(told.value) and "link" not in str(told.value)


def test_other_bytes_than_named_are_thrown_away(disk, tmp_path):
    disk.data = OTHER
    with pytest.raises(noto.NoFont, match="damaged"):
        noto.download(tmp_path, "noto-sans-sc")
    assert list(noto.folder(tmp_path).iterdir()) == []


def test_the_work_brings_the_font_and_nothing_else(disk, talk, monkeypatch):
    monkeypatch.setattr(jobs.environment, "install", lambda *_: pytest.fail("not agreed to"))
    monkeypatch.setattr(jobs, "helper", lambda *_, **__: pytest.fail("not agreed to"))
    state = {"kind": "font", "state": "start", "launch": "1", "percent": 0}
    state["options"] = {"font": "noto-sans-thai"}
    folder = talk.project.folder / "jobs"
    folder.mkdir(exist_ok=True)
    (folder / "state.json").write_text(json.dumps({**state, "at": 0}), encoding="utf-8")
    jobs.work(talk.project.folder, "1")
    done = jobs.status(talk.project)
    assert (done["state"], done["font"]) == ("done", "noto-sans-thai")
    assert noto.installed(home_of(talk)) == ["noto-sans-thai"]
    assert len(disk.asked) == 1


def test_the_work_starts_without_the_media_libraries(talk, monkeypatch):
    """What is not known by name is refused before anything begins."""
    started = []
    monkeypatch.setattr(jobs, "_spawn", lambda *given: started.append(SimpleNamespace(given=given)))
    jobs.start(talk.project, "font", wait=0, font="noto-sans-thai")
    assert started[0].given[2]["options"] == {"font": "noto-sans-thai"}
    with pytest.raises(noto.NoFont, match="noto-sans-sc"):
        noto.check("../../secret")
