"""Chinese, Japanese and Thai as the page draws them: whole words, lines that fit, one word marked.

The machine may have no such letters and draw empty boxes: nothing here depends on their shape.
"""

import pytest
from films import needs_ffmpeg
from test_letters import KETTLE, read, speaking
from test_noto import borrowed, comes
from test_render import exe  # noqa: F401  the same browser
from test_render_words import MARK, SEEN, said_at, watched

from reelsmaker import brand, letters, render, texts

pytestmark = needs_ffmpeg
BEGINS = "。，、！？；：》」』）”,.!?"  # no line begins with these


@pytest.fixture
def draws(root, exe, monkeypatch):  # noqa: F811
    """Texts as Whisper gives them -> the reel, with the made-up brand and no film."""

    def job(project, reel):
        fonts = render.Look(project, "kettle").fonts.values()
        return {
            "stage": render.stage_of(project, reel),
            "fonts": {render.family(path): str(path) for path in fonts},
        }

    def make(pieces, **how):
        bench = speaking(root, pieces, **how)
        home = brand.home_of(bench.project)
        brand.save(home, "kettle", {"colors": {"primary": "#1F6F5C", "accent": "#F4C95D"}})
        bench.edit({"op": "set", "brand": "kettle"})
        return bench

    monkeypatch.setattr(render, "job_of", job)
    return make


def blocks(bench, exe) -> list[dict]:  # noqa: F811
    return watched(bench, exe, [0], "S.blocks")[0]


def test_a_phrase_has_no_spaces_and_breaks_between_words(draws, exe):  # noqa: F811
    bench = draws(KETTLE)
    shown = blocks(bench, exe)
    assert ["".join(block["lines"]) for block in shown] == [
        "买水壶时的三个常见错误。",
        "第一个错误是只看颜色，",
    ]


def test_a_long_phrase_keeps_its_size_and_no_line_begins_with_a_mark(draws, exe):  # noqa: F811
    text = "很多人买水壶的时候只看颜色，却忘了看把手、壶盖和价格，结果用了几天就后悔了。"
    bench = draws(["很"] * 40)
    ids = [f"w{n}" for n in range(1, 41)]
    bench.edit({"op": "caption", "clip": "c1", "words": ids, "text": text})
    shown = blocks(bench, exe)
    lines = [line for block in shown for line in block["lines"]]
    assert "".join(lines) == text
    assert len(shown) >= 3, "a phrase is as long as an eye takes in at once"
    assert {block["size"] for block in shown} == {60}
    assert all(len(block["lines"]) <= 2 for block in shown)
    assert not [line for line in lines if line[0] in BEGINS]
    boxes = [each["box"] for each in watched(bench, exe, [0], "S.texts()")[0]]
    assert all(box[2] - box[0] <= 880 for box in boxes)
    for word in ("水壶", "时候", "颜色", "忘了", "把手", "壶盖", "价格", "结果", "几天", "后悔"):
        assert any(word in line for line in lines), f"{word} is torn: {lines}"
    # by the clock too: each phrase begins where the one before it ends
    starts = [block["start"] for block in shown]
    assert starts == sorted(starts) and starts[1] > 1


@pytest.mark.parametrize(
    ("lang", "pieces", "words"),
    [
        ("zh", KETTLE[:11], ["买", "水壶", "时", "的", "常见", "错误。"]),
        ("ja", "今 日 は コー ヒー を 飲 み ま す。".split(), ["今日", "は", "コーヒー", "を"]),
        ("th", "สวั สดี ครั บ เรา".split(), ["สวัสดี", "ครับ", "เรา"]),
    ],
)
def test_the_mark_goes_from_word_to_word(draws, exe, lang, pieces, words):  # noqa: F811
    bench = draws(pieces, lang=lang)
    marked = [said_at(each) for each in watched(bench, exe, range(6 * len(pieces)))]
    order = list(dict.fromkeys(marked))
    assert [word for word in order if word in words] == words
    assert "".join(order) == read([{"text": text, "glue": True} for text in pieces])


def test_the_mark_does_not_cover_the_signs_beside_it(draws, exe):  # noqa: F811
    """Between Russian words the field of the mark goes into the spaces; here there are none."""
    bench = draws(KETTLE)
    row = sorted(watched(bench, exe, [8])[0], key=lambda each: (each["box"][1], each["box"][0]))
    apart = [(a, b) for a, b in zip(row, row[1:], strict=False) if a["box"][1] == b["box"][1]]
    assert len(apart) > 3
    assert all(a["box"][2] - b["box"][0] <= 2.5 for a, b in apart)


def test_a_title_divides_itself_and_its_accent_goes_along(draws, exe):  # noqa: F811
    bench = draws(KETTLE)
    text = "买水壶之前一定要先知道的三个常见错误和解决办法"
    props = {"text": text, "accent": "常见错误"}
    bench.edit({"op": "add_scene", "type": "hook", "props": props,
                "at": {"clip": "c1", "from": "w1", "to": "w11"}})  # fmt: skip
    seen = watched(bench, exe, [40], "S.texts().filter(t => t.kind === 'hook')")[0][0]
    assert seen["size"] >= 60, "in one line it would be small"
    lines = seen["text"].split(" ")
    assert len(lines) > 1 and "".join(lines) == text
    marked = [each["text"] for each in watched(bench, exe, [40], SEEN)[0] if each["on"] == MARK]
    assert "".join(marked) == "常见错误"


@pytest.mark.parametrize(
    ("text", "accent", "marked"),
    [("三个常见错误", "错误！", "错误"), ("用iPhone手机拍视频", "iphone手机", "iPhone手机")],
)
def test_only_the_accent_is_marked_however_it_is_named(draws, exe, text, accent, marked):  # noqa: F811
    bench = draws(KETTLE)
    bench.edit({"op": "add_scene", "type": "hook", "props": {"text": text, "accent": accent},
                "at": {"clip": "c1", "from": "w1", "to": "w11"}})  # fmt: skip
    seen = [each["text"] for each in watched(bench, exe, [40], SEEN)[0] if each["on"] == MARK]
    assert "".join(seen) == marked


def test_the_breaks_of_the_writer_stay(draws, exe):  # noqa: F811
    bench = draws(KETTLE)
    bench.edit({"op": "add_scene", "type": "cta", "at": "end", "props": {"text": "欢迎\n光临小店"}})
    seen = watched(bench, exe, [0], "S.texts().filter(t => t.kind === 'cta')")[0][0]
    assert seen["text"] == "欢迎 光临小店"


def test_the_font_that_came_draws_what_ours_lacks_and_nothing_else(root, exe, monkeypatch):  # noqa: F811
    """The one that came has every letter of Inter too, wide as a W: Inter still goes first."""
    bench = speaking(root, ["水", "iii"])
    home = brand.home_of(bench.project)

    def widths() -> dict[str, float]:
        look = render.Look(bench.project, None)
        files = {render.family(path): path for path in look.fonts.values()}
        files |= texts.more_fonts(bench.project, bench.reel, look)
        stage = render.stage_of(bench.project, bench.reel)
        page = render.Stage(exe, stage, files, bench.project.folder)
        try:
            row = """[...document.querySelectorAll('#stage *')].filter(e => e.childNodes.length
              && [...e.childNodes].every(n => n.nodeType === 3)).map(e => {
                const r = document.createRange(); r.selectNodeContents(e)
                return [e.textContent.trim(), r.getBoundingClientRect().width] })"""
            return dict(page.open().js(f"S.seek(5, 'front'), {row}"))
        finally:
            page.close()

    before = widths()
    wide = comes(monkeypatch, home, "noto-sans-sc", borrowed({"水": "l", "i": "W"}))
    after = widths()
    assert wide.exists() and before.keys() == after.keys() >= {"水", "iii"}
    assert after["iii"] == before["iii"]
    assert after["水"] < 0.6 * before["水"], "an l is narrow, and any other font has it wide"


# How far the tallest and the deepest signs stand from the baseline, in sizes of the letters:
# measured in Chromium with Noto Sans of that writing (Inter for Vietnamese), weights 700 and 800.
TALL = {
    "vi": ("NHỮNG LỖI KHI MUA ẤM ĐUN NƯỚC CỦA GIA ĐÌNH", 1.11, 0.23),
    "th": ("สามข้อผิดพลาดที่พบบ่อยเวลาซื้อกาน้ำร้อน", 1.05, 0.44),
    "lo": ("ທີ່ນີ້ ມີ ສາມ ຂໍ້ຜິດພາດ ທີ່ ພົບເລື້ອຍ", 1.18, 0.49),
    "km": ("ខ្ញុំ នឹងនិយាយ អំពី កំហុសបីយ៉ាង ពេលទិញ កំសៀវ", 1.02, 0.54),
    "my": ("ကျွန်တော်တို့ ပြောမယ့် အမှားသုံးခု အကြောင်း", 1.02, 0.55),
}
# Every plate and line that is seen: its room above and below the baseline, in sizes of its letters.
ROOM = """[...document.querySelectorAll('#stage *')].filter(e => e.style.fontSize && e.textContent
  && e.getClientRects().length && e.getBoundingClientRect().left >= 0).map(e => {
  const mark = document.createElement('span');
  mark.style.cssText = 'display:inline-block;width:0;height:0'; e.prepend(mark);
  const line = mark.getBoundingClientRect().bottom, box = e.getBoundingClientRect(); mark.remove();
  const size = parseFloat(e.style.fontSize);
  return [(line - box.top) / size, (box.bottom - line) / size, box.top, box.bottom] })"""


@pytest.mark.parametrize("lang", TALL)
def test_signs_above_and_below_the_letters_stay_on_their_plate(draws, exe, lang):  # noqa: F811
    """What reaches out is hidden by the plate of the next line, and at the last one is cut off
    from the picture: only the plates are captured."""
    text, up, down = TALL[lang]
    bench = draws([piece for piece, _ in letters.pieces(text)], lang=lang)
    bench.edit({"op": "add_scene", "type": "hook", "at": "start", "props": {"text": text}})
    caption = watched(bench, exe, [10**4], "S.blocks.at(-1)")[0]
    hook, captions = watched(bench, exe, [25, int(caption["end"] * 30) - 2], ROOM)
    assert len(hook) >= 2 and captions
    for above, below, *_ in hook + captions:
        assert above >= up and below >= down
    assert max(line[3] for line in hook + captions) <= 1500, "below it stand the buttons"


def test_the_plates_of_other_writing_are_as_they_were(draws, exe):  # noqa: F811
    bench = draws("Чайник ЁЙ says hello, 水壶 100฿".split(), lang="ru")
    bench.edit({"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "Ёлка hey 水"}})
    look = "[...document.querySelectorAll('#stage *')].map(e => e.style.padding).filter(p => p)"
    pads = set(watched(bench, exe, [25], look)[0])
    assert pads == {"0.05em 0.2em 0.08em", "5px 22px 8px"}
