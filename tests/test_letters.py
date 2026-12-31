"""Chinese, Japanese and Thai: no spaces between words, so none appear in what a person reads, and
a phrase is not one long word for the clock and the checks."""

import sys
from types import SimpleNamespace

import pytest
from conftest import Bench

from reelsmaker import brand, checks, cutting, render, schema
from reelsmaker.ops import EditRefused
from reelsmaker.project import Project, reading_time
from reelsmaker.repeats import compare

# As Whisper gives them: nearly every sign apart, the marks with the sign before them.
KETTLE = "买 水 壶 时 的 三 个 常 见 错 误。 第 一 个 错 误 是 只 看 颜 色，".split()


def speaking(root, pieces: list[str], lang="zh", pauses=(), src="s1") -> Bench:
    """Every piece takes 6 frames; before the numbers of `pauses` there are 15 silent ones."""
    bench = Bench(Project.create(root, by="agent", lang=lang))
    heard, at = [], 0
    for number, text in enumerate(pieces, 1):
        at += 15 if number in pauses else 0
        heard.append((text, at / 30, (at + 6) / 30, at, at + 6))
        at += 6
    source = {"op": "add_source", "file": f"sources/{src}.mp4", "sha256": "a" * 64}
    source |= {"kind": "video", "frames": at + 30}
    bench.edit({**source, "transcript": bench.project.write_transcript(heard)})
    bench.edit({"op": "add_clip", "src": src, "from": "w1", "to": f"w{len(pieces)}",
                "after": "end"})  # fmt: skip
    return bench


@pytest.fixture
def kettle(root) -> Bench:
    return speaking(root, KETTLE)


def read(words: list[dict]) -> str:
    """The captions as they stand on the screen."""
    return "".join(
        ("" if i == 0 or w.get("glue") else " ") + w["text"] for i, w in enumerate(words)
    )


# --- no spaces that nobody writes ---


@pytest.mark.parametrize(
    ("pieces", "text"),
    [
        (KETTLE, "买水壶时的三个常见错误。第一个错误是只看颜色，"),
        ("今日 は コー ヒー を 飲 み ま す。".split(), "今日はコーヒーを飲みます。"),
        ("สวั สดี ครั บ วัน นี้".split(), "สวัสดีครับวันนี้"),
        ("用 iPhone 拍 视 频， iPad 也 行".split(), "用 iPhone 拍视频，iPad 也行"),
        ("他 说 “好 的” 《 三 体 》".split(), "他说“好的”《三体》"),
        ("安녕 하세요 오늘".split(), "安녕 하세요 오늘"),  # Korean has spaces
        ("Слово 你好 значит «привет», 100฿ за два".split(), None),
        ("The word 你好 means hello — twice".split(), None),
    ],
)
def test_words_stand_as_that_writing_has_them(root, pieces, text):
    text = text or " ".join(pieces)
    bench = speaking(root, pieces)
    clip = bench.reel.data["clips"][0]
    assert bench.reel.words_of(clip).text(0, len(pieces)) == text
    assert read(render.caption_words(bench.reel)) == text


def test_russian_and_english_captions_carry_nothing_new(talk):
    talk.edit({"op": "caption", "clip": "c1", "words": ["w3", "w4"], "text": "3 ошибки — «да»"})
    assert not any("glue" in word for word in render.caption_words(talk.reel))


def test_a_phrase_written_anew_keeps_the_time_of_the_signs_that_were_said(kettle):
    ids = [f"w{n}" for n in range(12, 22)]  # 第一个错误是只看颜色，
    text = "第一个错误是只看了颜色！"
    kettle.edit({"op": "caption", "clip": "c1", "words": ids, "text": text})
    words = render.caption_words(kettle.reel)[11:]
    assert read(words) == text
    start = {word["text"]: round(word["start"] * 30) for word in words}
    assert (start["第"], start["错"], start["看"]) == (66, 84, 108)
    assert 108 < start["了"] < start["颜"] == 114, "what was put in shares with its neighbour"
    assert all(a["end"] <= b["start"] + 1e-3 for a, b in zip(words, words[1:], strict=False))


def test_a_thai_letter_keeps_its_vowels_and_tones_and_their_time(root):
    """They stand above and below it; apart they would be a silence in the middle of a word."""
    bench = speaking(root, ["ซื้", "อ", "กา", "น้ำ"], lang="th")
    ids = ["w1", "w2", "w3", "w4"]
    bench.edit({"op": "caption", "clip": "c1", "words": ids, "text": "ซื้อกาน้ำ!"})
    words = render.caption_words(bench.reel)
    assert read(words) == "ซื้อกาน้ำ!"
    assert not any(word.get("mute") for word in words)
    assert [a["end"] for a in words[:-1]] == [b["start"] for b in words[1:]]


def test_a_space_the_person_has_written_stays(root):
    bench = speaking(root, "สวัสดี ครับ วันนี้".split(), lang="th")
    fix = {"op": "caption", "clip": "c1", "words": ["w1", "w2"], "text": "สวัสดี ครับ"}
    bench.edit(fix)
    assert read(render.caption_words(bench.reel)) == "สวัสดี ครับวันนี้"


@pytest.mark.parametrize(
    ("language", "pieces", "words"),
    [
        ("zh", ["用", " i", "Phone", "15", "拍，", "Wi", "Fi"], ["用", "iPhone15", "拍，", "WiFi"]),
        ("zh", ["降", "3.", "5", "%", "了"], ["降", "3.5%", "了"]),
        ("th", ["ก", "็", "ดี", " OK", " Go"], ["ก็", "ดี", "OK", "Go"]),
        ("en", [" It", "s", " fine"], ["It", "s", "fine"]),  # as before
    ],
)
def test_a_foreign_word_in_pieces_is_one_word(monkeypatch, language, pieces, words):
    """In these languages Whisper cuts by tokens, not by words: "iPhone" comes as "i" and "Phone",
    and only the missing space tells that it goes on."""
    np = pytest.importorskip("numpy", reason="comes with faster-whisper")
    pytest.importorskip("faster_whisper", reason="the speech library is not installed")
    from reelsmaker import speech

    said = [
        SimpleNamespace(word=text, start=i / 2, end=i / 2 + 0.4, probability=0.9)
        for i, text in enumerate(pieces)
    ]

    class Model:
        def __init__(self, *args, **options):
            pass

        def transcribe(self, piece, **options):
            told = SimpleNamespace(language=language)
            return [SimpleNamespace(words=said, end=4.0)], told

    monkeypatch.setattr(sys.modules["faster_whisper"], "WhisperModel", Model)
    heard, _ = speech._whisper("small")(np.zeros(4 * speech.RATE), None, lambda share: None)
    assert [word.text for word in heard] == words
    assert heard[-1].end == (len(pieces) - 1) / 2 + 0.4


# --- an accent in a line without spaces ---


def test_a_part_of_a_line_can_stand_out(kettle):
    scene = {"op": "add_scene", "type": "hook", "at": "start"}
    kettle.edit({**scene, "props": {"text": "买水壶的\n三个常见错误", "accent": "错误"}})
    assert render.stage_of(kettle.project, kettle.reel)["scenes"][0]["accent"] == [1, "错误"]
    change = {"op": "change_scene", "scene": "g1"}
    answer = kettle.edit({**change, "props": {"text": "买水壶的窍门"}})
    assert [note["code"] for note in answer["notes"]] == ["accent_lost"]
    with pytest.raises(EditRefused, match="accent"):
        kettle.edit({**change, "props": {"accent": "颜色"}})


@pytest.mark.parametrize(
    ("text", "accent", "place"),
    [
        ("三个常见错误", "错误！", [0, "错误"]),
        ("用iPhone手机拍视频", "iphone手机", [0, "iPhone手机"]),
        ("买水壶 用IPHONE手机拍", "“iPhone手机”", [1, "IPHONE手机"]),
        ("สามข้อผิดพลาดวันนี้เท่านั้น", "วันนี้", [0, "วันนี้"]),
        ("Три ошибки", "ОШИБКИ!", 1),
    ],
)
def test_the_part_that_stands_out_is_written_as_in_the_text(kettle, text, accent, place):
    """The page looks for it in the text as it is: with other marks or capitals it would find
    nothing and mark the whole line."""
    props = {"text": text, "accent": accent}
    kettle.edit({"op": "add_scene", "type": "hook", "at": "start", "props": props})
    assert render.stage_of(kettle.project, kettle.reel)["scenes"][0]["accent"] == place
    kettle.edit({"op": "set", "cover": {"text": text}})  # it takes the word of the hook
    assert schema.cover_accent(kettle.reel.data) == place
    kettle.edit({"op": "remove_scene", "scene": "g1"}, {"op": "set", "cover": {"accent": accent}})
    assert schema.cover_accent(kettle.reel.data) == place


# --- time and checks ---


def test_a_phrase_without_spaces_takes_time_to_read():
    one = reading_time({"text": "Delivery is free on all orders today, only here"})
    assert reading_time({"text": "今天所有订单都免费送货，仅限本店"}) == pytest.approx(one, abs=18)
    long = reading_time({"text": "วันนี้ส่งฟรีทุกคำสั่งซื้อเฉพาะที่นี่เท่านั้น"})
    assert long == pytest.approx(one, abs=27)
    assert reading_time({"text": "Ну вот — и всё, 5 % за 100฿"}) == 9 * 9, "as before"


def test_a_short_title_over_a_long_phrase_is_named(kettle):
    text = "买水壶之前一定要先看清楚把手和壶盖\n千万不要只看颜色和价格"
    at = {"clip": "c1", "from": "w1", "to": "w18"}
    kettle.edit({"op": "add_scene", "type": "title", "at": at, "props": {"text": text}})
    assert "too_short" in [each["code"] for each in checks.written(kettle.project, kettle.reel)]


def test_a_forbidden_word_is_found_inside_a_line(kettle):
    home = brand.home_of(kettle.project)
    brand.save(home, "tea", {"forbidden_words": ["最好", "ไม่ดี"]})
    kettle.edit({"op": "set", "brand": "tea"})
    props = {"text": "这是最好的水壶"}
    kettle.edit({"op": "add_scene", "type": "hook", "at": "start", "props": props})

    def found() -> list[str]:
        rows = checks.written(kettle.project, kettle.reel)
        return [each["what"] for each in rows if each["code"] == "forbidden"]

    assert found() == ["最好"]
    kettle.edit({"op": "change_scene", "scene": "g1", "props": {"text": "最近好的水壶"}})
    assert found() == []
    kettle.edit({"op": "change_scene", "scene": "g1", "props": {"text": "กานี้ไม่ดีเลย"}})
    assert found() == ["ไม่ดี"]


def test_words_said_twice_at_a_joint_are_told_without_spaces(root):
    bench = speaking(root, "我 们 看 常 见 错 误 嗯 常 见 错 误 第 一".split())
    bench.edit({"op": "cut", "clip": "c1", "from": "w8", "to": "w8"})
    rows = [e for e in checks.written(bench.project, bench.reel) if e["code"] == "twice"]
    assert [row["what"] for row in rows] == ["常见错误"]


@pytest.mark.parametrize(
    ("earlier", "later", "verdict"),
    [
        ("第一个错误是只看颜色", "第一个错误是只看颜色。", "repeat"),
        ("第一个错误是只看颜色", "第一个错误是只看价格", "ask"),
        ("第一个错误是只看颜色", "欢迎光临我们的小店", "other"),
        ("第一个错误是只看颜色", "第一个错误是只看颜色吗", "ask"),  # may be turned around
        ("今日は間違いについて話します", "このケトルはとても軽いです", "other"),
        ("วันนี้เราจะพูดถึงข้อผิดพลาด", "ยินดีต้อนรับสู่ร้านของเรา", "other"),
        ("วันนี้เราจะพูดถึงข้อผิดพลาด", "วันนี้เราจะพูดถึงราคา", "ask"),
    ],
)
def test_phrases_are_compared_by_their_signs(earlier, later, verdict):
    assert compare(earlier, later)[0] == verdict


def test_the_difference_is_named_without_spaces():
    assert compare("第一个错误是只看颜色", "第一个错误是只看价格")[1] == [("颜色", "价格")]


def test_a_second_take_is_offered_for_cutting(root):
    bench = speaking(root, "只 看 颜 色。 只 看 颜 色。 忘 了 把 手".split(), pauses=(5, 9))
    words = bench.project.transcript(bench.reel.data["sources"][0]["transcript"])
    offered = cutting.offer("s1", words, "zh")
    assert [take["text"] for take in offered["cut"]] == ["只看颜色。"]


def test_phrases_end_at_full_width_marks(kettle):
    words = kettle.project.transcript(kettle.reel.data["sources"][0]["transcript"])
    assert cutting.phrases(words) == [(0, 11), (11, 21)]
