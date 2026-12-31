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
        ("Привет, 150 ฿ — «ok» 😀", "ru", []),
        ("Hello, it’s №1…", "en", []),
    ],
)
def test_the_language_of_the_reel_chooses_the_font_and_then_the_characters(text, lang, names):
    found = noto.lacking([(brand.INTER, text)], lang)
    assert list(found) == names
    told = "".join(found.values())
    assert set(told) == set(fonts.missing(brand.INTER, text)) - {"😀"}


def test_a_brand_font_that_has_the_characters_needs_no_other(tmp_path):
    own = tmp_path / "own.ttf"
    own.write_bytes(covering("买水壶"))
    assert noto.lacking([(own, "买水壶")], "zh") == {}
    assert noto.lacking([(own, "买水"), (brand.INTER, "壶")], "zh") == {"noto-sans-sc": "壶"}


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
    for need in ("17.8 MB", "github.com", "OFL", "Simplified Chinese", "font=noto-sans-sc", "yes"):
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
