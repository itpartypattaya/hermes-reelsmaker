"""The colour in the finished file, read back from its pictures.

Like test_render: needs ffmpeg and a Chromium. The films are drawn here: grey cards under a lamp.
"""

import json
import os
import sys
import time

import pytest
from films import ffmpeg, needs_ffmpeg, standing
from test_render import bench, exe, make, talking  # noqa: F401  the same film and browser

np = pytest.importorskip("numpy", reason="pictures are measured with numpy")
Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")
ImageFilter = pytest.importorskip("PIL.ImageFilter")

from reelsmaker import color, jobs, media, render  # noqa: E402
from reelsmaker.color import LUMA  # noqa: E402

pytestmark = needs_ffmpeg
NAMED = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
AS_BT709 = "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int"
CARDS = (30, 75, 120, 165, 210)  # grey, from dark to light, from the top down
LAMP = (1.03, 1.0, 0.925)  # within what auto may do: a stronger one is left a little warm


def cards(path, light=(1, 1, 1), seconds=2, colours=None):
    """A film of cards one under another, each 384 px high."""
    rows = colours or [tuple(round(min(255, grey * part)) for part in light) for grey in CARDS]
    picture = Image.new("RGB", (1080, 1920))
    for i, rgb in enumerate(rows):
        picture.paste(rgb, (0, i * 384, 1080, (i + 1) * 384))
    picture.save(path.with_suffix(".png"))
    ffmpeg(
        *("-loop", 1, "-framerate", 30, "-i", path.with_suffix(".png"), "-t", seconds),
        *("-vf", f"{AS_BT709},format=yuv420p,{NAMED}", "-c:v", "libx264", "-preset", "ultrafast"),
        *("-crf", 6, "-g", 15, path),
    )
    return path


def read(path, frame: int = 5, high: int = 1920):
    """The colour in the middle of each card of a finished file."""
    pick = f"select=eq(n\\,{frame}),scale=in_color_matrix=bt709:out_range=pc,format=rgb24"
    size = ffmpeg("-i", path, "-vf", pick, "-frames:v", 1, "-f", "rawvideo", "-")
    seen = np.frombuffer(size, np.uint8).reshape(high, high * 9 // 16, 3).astype(int)
    rows = [(i * 384 + 192) * high // 1920 for i in range(5)]
    wide = seen.shape[1]
    return [tuple(int(v) for v in np.median(seen[y - 4 : y + 4, wide // 8 : wide // 4], (0, 1)))
            for y in rows]  # fmt: skip


def test_a_short_film_is_looked_at_every_second_and_not_at_its_one_whole_picture(tmp_path):
    """Messengers put a whole picture every eight seconds or so: a dark first one spoke for all."""
    dark = cards(tmp_path / "dark.mp4", (0.25, 0.25, 0.25), 1)
    light = cards(tmp_path / "light.mp4", seconds=5)
    joined = tmp_path / "joined.mp4"
    both = "[0:v][1:v]concat=n=2:v=1,format=yuv420p"
    ffmpeg("-i", dark, "-i", light, "-filter_complex", both, "-g", 900, "-sc_threshold", 0, joined)
    levels = [look.level for look in color.measure(joined, False)]
    assert levels[0] < 0.2 and min(levels[2:]) > 0.4, levels


def test_a_film_with_few_whole_pictures_is_not_judged_by_an_old_one(tmp_path):
    dark = cards(tmp_path / "dark.mp4", (0.25, 0.25, 0.25), 1)
    light = cards(tmp_path / "light.mp4", seconds=12)
    joined, both = tmp_path / "joined.mp4", "[0:v][1:v]concat=n=2:v=1,format=yuv420p"
    ffmpeg("-i", dark, "-i", light, "-filter_complex", both, "-g", 250, "-sc_threshold", 0, joined)
    levels = [look.level for look in color.measure(joined, False)]
    assert levels[0] < 0.2 and min(levels[2:]) > 0.4, levels


def taken(bench, *paths):  # noqa: F811
    """The films as silent clips of 20 frames, one after another; their names."""
    out = []
    for path in paths:
        source = media.take(bench.project, path)["id"]
        clip = {"op": "add_clip", "src": source, "in": 0, "out": 20, "after": "end"}
        out.append(bench.edit(clip)["changes"][0]["clip"])
    return out


def measured(bench):  # noqa: F811
    color.find(bench.project, bench.reel, lambda **state: None)


def off_grey(rgb) -> int:
    return max(rgb) - min(rgb)


def test_auto_makes_grey_cards_under_a_lamp_grey_and_leaves_true_ones(bench, exe, tmp_path):  # noqa: F811
    taken(bench, cards(tmp_path / "lamp.mp4", LAMP), cards(tmp_path / "true.mp4"))
    measured(bench)
    before, _ = make(bench, exe, "final")
    yellow, true = read(before, 5), read(before, 25)
    assert off_grey(yellow[3]) > 12 and off_grey(true[3]) <= 2
    bench.edit({"op": "set", "color": {"auto": True}})
    after, _ = make(bench, exe, "final")
    assert max(map(off_grey, read(after, 5))) <= 5
    assert read(after, 25) == true, "nothing to correct, so not a value moves"
    for old, new in zip(yellow, read(after, 5), strict=True):
        assert abs(np.dot(old, LUMA) - np.dot(new, LUMA)) <= 5, "as bright as it was"


def test_a_sunset_stays_warm(bench, exe, tmp_path):  # noqa: F811
    sky = [(90, 70, 120), (225, 110, 90), (252, 150, 60), (255, 190, 90), (24, 20, 26)]
    taken(bench, cards(tmp_path / "sunset.mp4", colours=sky))
    measured(bench)
    before, _ = make(bench, exe, "final")
    old = read(before)
    bench.edit({"op": "set", "color": {"auto": True}})
    after, _ = make(bench, exe, "final")
    for a, b in zip(old, read(after), strict=True):
        assert max(abs(x - y) for x, y in zip(a, b, strict=True)) <= 3


def test_the_draft_the_final_the_base_and_the_cover_have_one_colour(bench, exe, tmp_path):  # noqa: F811
    """And a clip without the setting beside it has its old one."""
    first, _ = taken(bench, cards(tmp_path / "a.mp4"), cards(tmp_path / "b.mp4", seconds=1))
    bench.edit(
        {"op": "look", "clip": first, "color": {"warmth": 60, "brightness": 30, "saturation": 20}},
        {"op": "set", "cover": {"at": {"clip": first, "frame": 3}}},
    )
    base, cover = tmp_path / "base.mp4", tmp_path / "cover.jpg"
    final, _ = make(bench, exe, "final", base=base, cover=cover)
    draft, _ = make(bench, exe, "draft")
    want = read(final)
    red, _, blue = want[2]
    assert red - blue > 30 and want[2][1] > 130
    for path in (draft, base):
        for a, b in zip(want, read(path, high=960), strict=True):
            assert max(abs(x - y) for x, y in zip(a, b, strict=True)) <= 6
    title = Image.open(cover).convert("RGB")
    for i, rgb in enumerate(want):
        seen = title.getpixel((200, i * 384 + 192))
        assert max(abs(x - y) for x, y in zip(rgb, seen, strict=True)) <= 6
    assert max(map(off_grey, read(final, 25))) <= 2


def test_a_photo_an_insert_and_a_moving_camera_have_their_colour(bench, exe, tmp_path):  # noqa: F811
    picture = Image.new("RGB", (1080, 1920), "#808080")
    picture.save(tmp_path / "grey.png")
    photo = media.take(bench.project, tmp_path / "grey.png")["id"]
    bench.edit(
        {"op": "add_clip", "src": photo, "out": 20, "after": "end", "move": "push"},
        {"op": "add_clip", "src": "s1", "in": 0, "out": 30, "after": "end"},
    )
    clips = [clip["id"] for clip in bench.reel.data["clips"]]
    at = {"clip": clips[1], "frame": 0, "to_frame": 30}
    insert = {"op": "add_insert", "src": photo, "in": 0, "out": 90, "at": at}
    bench.edit({**insert, "color": {"warmth": -60}}, {"op": "set", "color": {"warmth": 60}})
    out, _ = make(bench, exe, "final")
    red, _, blue = read(out, 10)[2]
    assert red - blue > 25
    red, _, blue = read(out, 40)[2]
    assert blue - red > 25


def test_black_does_not_turn_grey_and_titles_keep_their_colour(bench, exe, tmp_path):  # noqa: F811
    rows = [(0, 0, 0), (90, 90, 90), (90, 90, 90), (90, 90, 90), (255, 255, 255)]
    taken(bench, cards(tmp_path / "ends.mp4", colours=rows))
    hook = {"text": "ММММММ\nММММММ", "place": "top"}
    bench.edit({"op": "add_scene", "type": "hook", "at": "start", "props": hook})

    def seen():
        out, _ = make(bench, exe, "final")
        pick = "select=eq(n\\,14),scale=in_color_matrix=bt709:out_range=pc,format=rgb24"
        raw = ffmpeg("-i", out, "-vf", pick, "-frames:v", 1, "-f", "rawvideo", "-")
        picture = np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3).astype(int)
        return read(out, 14), picture

    _, plain = seen()
    bench.edit({"op": "set", "color": {"warmth": -80, "brightness": 60, "contrast": -40}})
    ends, moved = seen()
    assert max(ends[0]) <= 1 and min(ends[4]) >= 250 - 30 and ends[2][2] > 110
    box = next(t["box"] for t in render_texts(bench, exe) if t["kind"] == "hook")
    left, top, right, low = (round(v) for v in box)
    inside = np.s_[top + 4 : low - 4, left + 4 : right - 4]
    low, high = plain[inside].min(axis=2), plain[inside].max(axis=2)
    white = Image.fromarray(np.uint8((low > 235) & (high - low < 6)) * 255)
    # Not at its edges: a video keeps one colour for four pixels, and there it is mixed with the
    # film beside the plate.
    white = np.asarray(white.filter(ImageFilter.MinFilter(17))) > 0
    assert white.sum() > 2000, "the letters or their plate"
    # Under the filter white would lose 25 of its red. What is left is the noise of the encoder.
    off = np.abs(plain[inside] - moved[inside])[white]
    assert np.median(off) <= 1 and off.max() <= 10, (np.median(off), off.max())


def render_texts(bench, exe):  # noqa: F811
    _, made = make(bench, exe, "final")
    return made["texts"]


def test_a_reel_without_a_colour_is_made_as_before(bench, exe, tmp_path):  # noqa: F811
    """Not a filter more, so not a pixel else; and what was made of it is found again."""
    taken(bench, cards(tmp_path / "a.mp4"))
    reel = bench.reel
    piece = render.pieces_of(render.job_of(bench.project, reel))[0]
    quality = render.QUALITY["final"]
    plain = " ".join(render.command(piece, None, [("reel", quality, tmp_path / "x.mp4")]))
    assert "lutrgb" not in plain and "gbrp10" not in plain and "color" not in piece["clip"]
    name = jobs.result_path(bench.project, "final", reel)
    measured(bench)
    assert jobs.result_path(bench.project, "final", bench.reel) == name
    bench.edit({"op": "set", "color": {"warmth": 10}})
    assert jobs.result_path(bench.project, "final", bench.reel).name != name.name
    bench.edit({"op": "set", "color": None})
    again = jobs.result_path(bench.project, "final", bench.reel).name
    assert again.rsplit("-", 1)[1] == name.name.rsplit("-", 1)[1]


def test_another_colour_makes_only_its_own_piece_again(bench, exe, tmp_path):  # noqa: F811
    first, _ = taken(bench, cards(tmp_path / "a.mp4"), cards(tmp_path / "b.mp4", seconds=1))
    make(bench, exe)
    bench.edit({"op": "look", "clip": first, "color": {"warmth": 20}})
    _, made = make(bench, exe)
    assert (made["pieces"], made["reused"]) == (2, 1)


@pytest.mark.parametrize("curve", ["arib-std-b67", "smpte2084"])
def test_a_film_in_hdr_is_corrected_after_it_became_an_ordinary_one(bench, exe, tmp_path, curve):  # noqa: F811
    """The numbers mean the same as for any other film: the plain render of it, with the filter laid
    over that, is what comes out of the coloured one."""
    path = tmp_path / "phone.mov"
    shades = [0.25, 0.4, 0.55, 0.65, 0.72]
    lit = [bytes(round(255 * s * part) for part in (1, 0.98, 0.92)).hex() for s in shades]
    draw = ",".join(f"drawbox=y={i * 384}:h=384:t=fill:c=0x{rgb}" for i, rgb in enumerate(lit))
    named = f"setparams=color_primaries=bt2020:color_trc={curve}:colorspace=bt2020nc:range=tv"
    ffmpeg(
        *("-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30:d=1,format=gbrp," + draw),
        *("-vf", f"scale=out_color_matrix=bt2020:out_range=tv,format=yuv420p10le,{named}"),
        *("-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=error:crf=6"),
        *("-color_primaries", "bt2020", "-color_trc", curve, "-colorspace", "bt2020nc", path),
    )
    taken(bench, path)
    out, _ = make(bench, exe, "final")
    plain = read(out)
    still = media.still(path, 5)
    for i, rgb in enumerate(plain):  # the Studio shows the same picture on a pause
        seen = still.getpixel((200, i * 384 + 192))
        assert max(abs(a - b) for a, b in zip(rgb, seen, strict=True)) <= 5
    bench.edit({"op": "set", "color": {"warmth": 50, "brightness": -30}})
    out, _ = make(bench, exe, "final")
    lut = color.filters({"warmth": 50, "brightness": -30})
    for old, new in zip(plain, read(out), strict=True):
        colour = f"color=c=0x{bytes(old).hex()}:s=16x16,format=gbrp10le,{lut},format=rgb24"
        raw = ffmpeg("-f", "lavfi", "-i", colour, "-frames:v", 1, "-f", "rawvideo", "-")
        assert max(abs(a - b) for a, b in zip(raw[:3], new, strict=True)) <= 4


def test_the_last_picture_that_stands_while_somebody_talks_has_the_colour_too(bench, exe, tmp_path):  # noqa: F811
    source = media.take(bench.project, standing(tmp_path / "screen.mp4", moves=1, sounds=3))["id"]
    bench.edit({"op": "add_clip", "src": source, "in": 0, "out": 85, "after": "end"})
    out, _ = make(bench, exe, "final")
    plain = read(out, 80)[0]
    bench.edit({"op": "set", "color": {"warmth": -80}})
    out, _ = make(bench, exe, "final")
    moving, held = read(out, 10)[0], read(out, 80)[0]
    assert held[2] - held[0] > plain[2] - plain[0] + 25, "colder than it was filmed"
    assert max(abs(a - b) for a, b in zip(moving, held, strict=True)) <= 2


def test_a_film_is_measured_once_and_a_broken_one_does_not_stop_the_reel(bench, tmp_path):  # noqa: F811
    taken(bench, cards(tmp_path / "lamp.mp4", LAMP, seconds=3))
    measured(bench)
    source = bench.reel.sources["s3"]
    looks = color._note(bench.project, source)["looks"]
    assert len(looks) == 3 and all(look[0] > 15 for look in looks)
    note = color._note_path(bench.project, "s3")
    first = note.stat().st_mtime_ns
    measured(bench)
    assert note.stat().st_mtime_ns == first
    note.unlink()
    (bench.project.folder / source["file"]).write_bytes(b"no film")
    measured(bench)
    assert color.failed(bench.project, source)
    assert "failed" in json.loads(note.read_text(encoding="utf-8"))
    cards(bench.project.folder / source["file"], LAMP)
    measured(bench)
    assert color.failed(bench.project, source), "not with every draft"
    long_ago = time.time() - color.AGAIN - 60
    os.utime(note, (long_ago, long_ago))
    measured(bench)
    assert color.light(bench.project, source, 0, 30).warmth > 15, "but once more after a while"


def test_the_small_pictures_of_the_studio_are_made_in_their_colour(bench, tmp_path):  # noqa: F811
    """As the panel asks for them, in a process of its own."""
    Image.new("RGB", (1080, 1920), "#808080").save(tmp_path / "grey.png")
    outs = [tmp_path / f"{i}.jpg" for i in range(2)]
    wanted = [tmp_path / "grey.png", "0", outs[0], tmp_path / "grey.png", "0:60.0.0.0.0", outs[1]]
    jobs.helper(sys.executable, "stills", bench.project.folder, *wanted, limit=60)
    plain, warm = (Image.open(out).convert("RGB").getpixel((100, 200)) for out in outs)
    assert off_grey(plain) <= 2
    assert warm[0] - warm[2] > 25
