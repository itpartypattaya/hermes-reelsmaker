"""The word that is said now and the accented word of a hook, as the page draws them.

Like test_render: needs a Chromium, and ffmpeg for the finished file.
"""

import pytest
from films import needs_ffmpeg
from test_render import bench, exe, make, talking  # noqa: F401  the same film and browser
from test_render_look import green, near, page, scene, shot  # noqa: F401

from reelsmaker import brand, render

pytestmark = needs_ffmpeg
MARK, PLATE = "rgb(31, 111, 92)", "rgb(244, 201, 93)"  # the brand of `green`
# Every element of the page that is seen and holds text of its own: its words, colours and place.
SEEN = """[...document.querySelectorAll('#stage *')].filter(e => e.getClientRects().length
  && getComputedStyle(e).visibility !== 'hidden'
  && [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())).map(e => {
    const b = e.getBoundingClientRect(), css = getComputedStyle(e)
    return {text: e.textContent, on: css.backgroundColor, ink: css.color,
            box: [b.left, b.top, b.right, b.bottom].map(v => Math.round(v * 100) / 100)} })"""


def watched(bench, exe, frames, look=SEEN):  # noqa: F811
    """What the page shows in each of these frames."""
    stage = page(bench, exe)
    try:
        view = stage.open()
        return [view.js(f"S.seek({frame}, 'front'), {look}") for frame in frames]
    finally:
        stage.close()


def said_at(shown: list[dict]) -> str:
    return " ".join(each["text"] for each in shown if each["on"] == MARK)


@pytest.fixture
def spoken(empty):
    """A phrase, a second of silence, another phrase; the second word was heard early, but its
    sound begins with frame 14. Three frames of silence between the words of a phrase."""
    lines = [("Первая", 0, 9), ("ошибка,", 14, 24), ("онлайн-школа", 27, 45), ("за", 75, 80)]
    lines += [("60%", 83, 100), ("цены!", 103, 115)]
    heard = [(text, a / 30, b / 30, a, b) for text, a, b in lines]
    heard[1] = ("ошибка,", 10 / 30, 24 / 30, 14, 24)
    source = {"op": "add_source", "file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video"}
    empty.edit({**source, "frames": 140, "transcript": empty.project.write_transcript(heard)})
    empty.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w6", "after": "end"})
    home = brand.home_of(empty.project)
    brand.save(home, "kettle", {"colors": {"primary": "#1F6F5C", "accent": "#F4C95D"}})
    empty.edit({"op": "set", "brand": "kettle"})
    return empty


@pytest.fixture
def pageful(spoken, monkeypatch):
    """The film itself is not needed to draw the captions."""
    monkeypatch.setattr(render, "job_of", lambda project, reel: {
        "stage": render.stage_of(project, reel),
        "fonts": {render.family(p): str(p) for p in render.Look(project, "kettle").fonts.values()},
    })  # fmt: skip
    return spoken


def test_the_mark_goes_with_the_voice_and_goes_out_in_a_pause(pageful, exe):  # noqa: F811
    shown = watched(pageful, exe, range(115))
    said = [said_at(each) for each in shown]
    runs = [
        ("Первая", 0, 14),  # five silent frames are no pause: the mark waits for the next word
        ("ошибка,", 14, 27),
        ("онлайн-школа", 27, 45),
        ("", 45, 74),  # a pause; the phrase itself comes a frame before its first word
        ("за", 74, 83),
        ("60%", 83, 103),
        ("цены!", 103, 115),
    ]
    assert said == [word for word, start, end in runs for _ in range(start, end)]
    assert shown[50], "the phrase stands a little longer than its last word sounds"


def test_no_word_moves_while_the_mark_passes(pageful, exe):  # noqa: F811
    shown = watched(pageful, exe, range(115))
    places: dict[str, set] = {}
    for frame in shown:
        for each in frame:
            places.setdefault(each["text"], set()).add(tuple(each["box"]))
    for text in ("Первая", "ошибка,", "онлайн-школа", "60%", "цены!"):
        assert len(places[text]) == 1, f"{text} stood at {places[text]}"
    assert [each["text"] for each in shown[0]] == ["Первая", "ошибка,", "онлайн-школа"]


BLOCKS = "S.blocks.map(b => [b.lines, b.size, b.top])"


def test_the_lines_are_the_same_with_the_mark_and_without(pageful, exe):  # noqa: F811
    marked = watched(pageful, exe, [40], f"[{BLOCKS}, {SEEN}.map(e => e.on), S.seek(40).box]")[0]
    pageful.edit({"op": "set", "highlight": False})
    plain = watched(pageful, exe, [40], f"[{BLOCKS}, {SEEN}.map(e => e.on), S.seek(40).box]")[0]
    assert marked[0] == plain[0]
    assert marked[2] == pytest.approx(plain[2], abs=1), "the plates are of the same size"
    assert MARK in marked[1] and set(plain[1]) == {PLATE}


def test_without_the_mark_words_come_one_by_one_as_before(pageful, exe):  # noqa: F811
    pageful.edit({"op": "set", "highlight": False})
    shown = watched(pageful, exe, [5, 20])
    assert [" ".join(each["text"] for each in frame) for frame in shown] == [
        "Первая",
        "Первая ошибка,",
    ]


def test_a_dash_and_a_word_taken_out_leave_no_mark_of_their_own(pageful, exe):  # noqa: F811
    fix = {"op": "caption", "clip": "c1"}
    pageful.edit({**fix, "words": ["w1", "w2", "w3"], "text": "Первая — онлайн-школа"})
    said = [said_at(each) for each in watched(pageful, exe, range(45))]
    # "ошибка," is not written any more, and that is longer than a pause. The next phrase comes a
    # frame before its word.
    assert said == ["Первая"] * 9 + [""] * 17 + ["онлайн-школа"] * 19


def accent(view: list[dict]) -> list[str]:
    return [each["text"] for each in view if each["on"] == MARK]


@pytest.mark.parametrize("text", ["Три ошибки,\nв одном объявлении", "Почему ошибки, а не цена"])
def test_one_word_of_the_hook_stands_out_and_the_rest_stays(green, exe, text):  # noqa: F811
    green.edit(scene("hook", text))
    take = f"[{SEEN}, S.texts()[0]]"
    plain, before = watched(green, exe, [30], take)[0]
    green.edit({"op": "change_scene", "scene": "g1", "props": {"accent": "ошибки"}})
    marked, after = watched(green, exe, [30], take)[0]
    assert accent(plain) == [] and accent(marked) == ["ошибки,"]
    assert after["box"] == pytest.approx(before["box"], abs=1)
    assert (after["text"], after["size"]) == (before["text"], before["size"])


def test_the_mark_and_the_accent_reach_the_file_and_the_cover(green, exe):  # noqa: F811
    at = {"clip": "c1", "from": "w1", "to": "w3"}
    green.edit(scene("hook", "Чай", at, accent="чай"), {"op": "set", "cover": {"text": "Чай!"}})
    cover = green.project.folder / "cover.jpg"
    out, _ = make(green, exe, cover=cover)

    def field(picture, top: int, bottom: int) -> int:
        return sum(
            near(picture.getpixel((x, y)), "#1F6F5C", 16)
            for x in range(40, 960, 8)
            for y in range(top, bottom, 8)
        )

    from PIL import Image

    assert field(shot(out, 25), 250, 1200) > 40, "the hook"
    assert field(shot(out, 55), 1250, 1500) > 40, "the word that is said"
    assert field(Image.open(cover).convert("RGB"), 420, 1500) > 40, "the cover"
