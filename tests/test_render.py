"""The reel as a file: every frame shows the right frame of the source, sound and picture meet.

These tests need ffmpeg and the Chromium of Hermes (or any other one, by REELSMAKER_CHROMIUM).
"""

import array
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from films import ffmpeg, film, needs_ffmpeg, number, pictures, standing

pytest.importorskip("av", reason="files are read with PyAV")
pytest.importorskip("numpy", reason="the sound needs numpy")
pytest.importorskip("psutil", reason="processes are ended through psutil")
Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")

from reelsmaker import jobs, media, render  # noqa: E402
from reelsmaker.chrome import ChromeError, find_chromium  # noqa: E402
from reelsmaker.jobs import Stopped  # noqa: E402


def browser() -> Path | None:
    if "REELSMAKER_CHROMIUM" in os.environ:
        return Path(os.environ["REELSMAKER_CHROMIUM"])
    try:
        return find_chromium() if shutil.which("hermes") else None
    except ChromeError:
        return None


@pytest.fixture(scope="session")
def exe():
    found = browser()
    if found is None:
        pytest.skip("there is no Chromium: install Hermes or set REELSMAKER_CHROMIUM")
    return found


pytestmark = needs_ffmpeg
SAID = "Мы открыли школу и сразу сделали <b>три</b> ошибки".split()


@pytest.fixture(scope="session")
def talking(tmp_path_factory):
    """Four seconds; the sound starts 0.2 s later than the picture, as in files from phones."""
    return film(tmp_path_factory.mktemp("render") / "phone.mp4", 4, late=0.2)


@pytest.fixture
def bench(empty, talking, tmp_path):
    """The words stand every 0.4 s from the start; s2 is a photo."""
    media.take(empty.project, talking)
    transcript = empty.project.write_transcript(
        [(text, 0.4 * i, 0.4 * i + 0.4) for i, text in enumerate(SAID)]
    )
    empty.edit({"op": "set_transcript", "src": "s1", "transcript": transcript})
    Image.new("RGB", (900, 1600), "#205090").save(tmp_path / "sign.png")
    media.take(empty.project, tmp_path / "sign.png")
    return empty


def make(bench, exe, quality="draft", **options):
    work = bench.project.folder / "work"
    work.mkdir(exist_ok=True)
    out = work / f"{quality}.mp4"
    job = render.job_of(bench.project, bench.reel)
    return out, render.render(job, work, out, quality, exe=exe, **options)


def seen(path: Path) -> list[int]:
    return [number(picture) for picture in pictures(path)]


def test_a_cut_reel_shows_exactly_the_kept_frames_with_their_sound(bench, exe):
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"})
    bench.edit({"op": "cut", "clip": "c1", "from": "w4", "to": "w5"})
    bench.edit({"op": "set", "style": "none"})
    out, made = make(bench, exe)
    assert seen(out) == [*range(0, 36), *range(60, 96)]
    assert made["frames"] == 72
    # The beeps of frames 60 and 90 have moved together with the picture.
    sound = array.array("h", ffmpeg("-i", out, "-map", "0:a", "-ac", 1, "-f", "s16le", "-"))
    loud = [max(map(abs, sound[i * 1600 : (i + 1) * 1600])) for i in range(72)]
    top = max(loud)
    starts = [i for i in range(1, 72) if loud[i] > top * 0.6 > loud[i - 1]]
    assert starts == [30, 36, 66]


@pytest.fixture(scope="session", params=["still in the middle", "still at the end"])
def screen(request, talking, tmp_path_factory):
    """A recording of the screen: a picture is written only when something has changed. Two seconds
    of nothing after picture 40, and then the pictures from 100 on; or nothing until the end."""
    import av

    folder = tmp_path_factory.mktemp("screen")
    ends = request.param == "still at the end"
    keep = "lt(n,30)+eq(n,40)" + ("" if ends else "+gte(n,100)")
    # With B-frames, as programs that make files smaller write it, and a new scene after the pause.
    how = ["-bf", 0] if ends else ["-bf", 3, "-force_key_frames", 100 / 30]
    made = folder / "screen.mp4"
    ffmpeg(
        *("-i", talking, "-vf", f"select='{keep}'", "-fps_mode", "vfr"),
        *("-enc_time_base", "1:90000", "-c:v", "libx264", "-preset", "veryfast"),
        *(*how, "-c:a", "copy", made),
    )
    if not ends:
        return made, [*range(30), *[29] * 10, *[40] * 60, *range(100, 120)]
    whole = folder / "whole.mp4"
    with av.open(str(made)) as read, av.open(str(whole), "w") as write:
        tracks = {s.index: write.add_stream_from_template(s) for s in read.streams}
        packets = [p for p in read.demux() if p.dts is not None]
        last = [p for p in packets if p.stream.type == "video"][-1]
        last.duration = int((4 - 40 / 30) / last.time_base)  # as phones say how long it stood
        for packet in packets:
            packet.stream = tracks[packet.stream.index]
            write.mux(packet)
    return whole, [*range(30), *[29] * 10, *[40] * 80]


def test_a_recording_of_the_screen_shows_what_stood_there(empty, exe, screen):
    """Pieces that begin and end inside a pause have the picture from before it, not the one after
    it and not none at all."""
    path, stood = screen  # and which picture stands there at every frame
    media.take(empty.project, path)
    empty.edit(
        {"op": "add_clip", "src": "s1", "in": 60, "out": 75, "after": "end"},
        {"op": "add_clip", "src": "s1", "in": 85, "out": 110, "after": "end"},
        {"op": "add_clip", "src": "s1", "in": 10, "out": 20, "after": "end"},
    )
    out, made = make(empty, exe)
    assert made["retries"] == []
    assert seen(out) == stood[60:75] + stood[85:110] + stood[10:20]
    sheet = media.still(path, 70)
    assert number(sheet.convert("L").tobytes()) == 40, "on the sheet of the materials too"


@pytest.mark.parametrize("name", ["screen.mp4", "browser.webm"])
def test_the_voice_over_a_screen_that_stands_to_the_end_is_not_lost(empty, exe, tmp_path, name):
    """The pictures end at 3 s and the sound at 8 s: a clip over the last picture and one where
    there is none any more."""
    media.take(empty.project, standing(tmp_path / name))
    empty.edit(
        {"op": "add_clip", "src": "s1", "in": 80, "out": 100, "after": "end"},
        {"op": "add_clip", "src": "s1", "in": 145, "out": 165, "after": "end"},
        {"op": "add_clip", "src": "s1", "in": 10, "out": 20, "after": "end"},
    )
    out, made = make(empty, exe)
    assert made["retries"] == []
    assert seen(out) == [*range(80, 90), *[89] * 10, *[89] * 20, *range(10, 20)]
    sound = array.array("h", ffmpeg("-i", out, "-map", "0:a", "-ac", 1, "-f", "s16le", "-"))
    loud = [max(map(abs, sound[i * 1600 : (i + 1) * 1600])) for i in range(50)]
    # The beeps of the frames 90 and 150: before the end of the pictures there is the one at 90.
    assert [i for i in range(1, 50) if loud[i] > max(loud) * 0.6 > loud[i - 1]] == [10, 25]


@pytest.mark.parametrize("name", ["screen.mp4", "browser.webm"])
def test_what_stands_to_the_end_is_the_last_picture_and_not_the_one_before(
    bench, exe, tmp_path, name
):
    """The last thing that has changed on the screen, a new slide say. At 60 pictures a second two
    of them share a frame of the reel. In a clip, and in an insert that lies over another film."""
    media.take(bench.project, standing(tmp_path / name, 2, 5, rate=60))
    bench.edit(
        {"op": "add_clip", "src": "s3", "in": 80, "out": 90, "after": "end"},
        {"op": "add_clip", "src": "s3", "in": 55, "out": 70, "after": "end"},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w2", "after": "end"},
    )
    at = {"clip": "c3", "from": "w1", "to": "w2"}
    bench.edit({"op": "add_insert", "src": "s3", "in": 90, "out": 114, "at": at})
    out, _ = make(bench, exe)
    shown = seen(out)
    assert shown[:10] == [119] * 10
    assert shown[10] < 115
    assert shown[16:] == [119] * 33
    assert number(media.still(tmp_path / name, 100).convert("L").tobytes()) == 119


@pytest.mark.parametrize(
    ("name", "how", "late"),
    [  # a camera writes TS; a jump into it lands between two whole pictures
        ("second.ts", "-c:v libx264 -preset veryfast -g 30 -sc_threshold 0 -bf 2 -c:a aac", 0),
        ("two-seconds.ts", "-c:v libx264 -preset veryfast -g 60 -sc_threshold 0 -bf 2 -c:a aac", 0),
        # AVI has no time for a picture that waits for another: with B-frames all of them stand one
        # later in the file itself, read from its beginning without any jump too.
        ("old.avi", "-c:v mpeg4 -q:v 3 -bf 2 -c:a pcm_s16le", 1),
    ],
)
def test_a_film_that_cannot_be_opened_at_any_picture(
    empty, exe, talking, tmp_path, name, how, late
):
    ffmpeg("-i", talking, *how.split(), tmp_path / name)
    media.take(empty.project, tmp_path / name)
    places = [(0, 5), (50, 56), (85, 95), (112, 118)]
    empty.edit(
        *({"op": "add_clip", "src": "s1", "in": a, "out": b, "after": "end"} for a, b in places)
    )
    out, _ = make(empty, exe)
    assert seen(out) == [max(0, frame - late) for a, b in places for frame in range(a, b)]
    stills = [media.still(tmp_path / name, frame) for frame in (0, 45)]
    assert [number(still.convert("L").tobytes()) for still in stills] == [0, 45 - late]


def test_a_still_screen_is_a_picture_for_the_sheet_however_long_it_stands(talking, tmp_path):
    """Ten times slower: nothing moves for twenty seconds, and then for the last nineteen."""
    import av

    slow = tmp_path / "slow.mp4"
    keep = "select='eq(n,0)+eq(n,10)+eq(n,70)',setpts='PTS*10'"
    how = ("-fps_mode", "vfr", "-enc_time_base", "1:90000", "-c:v", "libx264", "-bf", 0)
    ffmpeg("-i", talking, "-vf", keep, *how, "-an", tmp_path / "short.mp4")
    with av.open(str(tmp_path / "short.mp4")) as read, av.open(str(slow), "w") as write:
        track = write.add_stream_from_template(read.streams.video[0])
        packets = [p for p in read.demux(video=0) if p.dts is not None]
        packets[-1].duration = int(19 / packets[-1].time_base)
        for packet in packets:
            packet.stream = track
            write.mux(packet)

    def at(seconds: int) -> int:
        return number(media.still(slow, seconds * 30).convert("L").tobytes())

    assert [at(1), at(20), at(40)] == [0, 10, 70]
    with pytest.raises(media.BadFile, match="shorter"):
        media.still(slow, 60 * 30)


@pytest.mark.parametrize("kind", ["mp4", "mkv"])
def test_a_picture_that_begins_long_after_the_sound_is_found_at_once(
    talking, tmp_path, kind, monkeypatch
):
    """Before it there is nothing to find, and it was looked for in every millisecond."""
    import av

    late = tmp_path / f"late.{kind}"
    begin = ("-itsoffset", 3, "-i", talking, "-i", talking, "-map", "0:v", "-map", "1:a")
    ffmpeg(*begin, "-c", "copy", late)
    seeks, real = [], av.open

    class Counted:
        def __init__(self, *arguments, **more):
            self.file = real(*arguments, **more)

        def __enter__(self):
            self.file.__enter__()
            return self

        def __exit__(self, *error):
            return self.file.__exit__(*error)

        def __getattr__(self, name):
            return getattr(self.file, name)

        def seek(self, *arguments, **more):
            seeks.append(arguments)
            return self.file.seek(*arguments, **more)

    monkeypatch.setattr(av, "open", Counted)
    assert media.before(late, 2.5) == 0
    assert len(seeks) < 20


def test_the_frame_clock_is_even_and_the_colours_are_named(bench, exe):
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"})
    bench.edit({"op": "add_clip", "src": "s2", "out": 31, "after": "end"})
    out, _ = make(bench, exe)
    probe = ["ffprobe", "-v", "error", "-select_streams", "v", "-of", "json"]
    show = [*probe, "-show_entries", "packet=pts:stream=color_space,color_range", str(out)]
    answer = json.loads(subprocess.run(show, capture_output=True, check=True).stdout)
    times = sorted(int(packet["pts"]) for packet in answer["packets"])
    assert len(times) == 67
    assert {b - a for a, b in zip(times, times[1:], strict=False)} == {512}
    assert answer["streams"][0]["color_space"] == "bt709"
    assert answer["streams"][0]["color_range"] == "tv"


def test_a_reel_without_a_word(empty, exe, talking, tmp_path):
    """A photo, a piece of video with its own sound off and a photo that moves. Nobody speaks."""
    Image.new("RGB", (1600, 900), "#205090").save(tmp_path / "wide.png")
    media.take(empty.project, tmp_path / "wide.png")
    media.take(empty.project, talking)
    empty.edit(
        {"op": "add_clip", "src": "s1", "out": 20, "after": "end", "fit": "contain"},
        {"op": "add_clip", "src": "s2", "in": 40, "out": 60, "after": "end", "sound": "off"},
        {"op": "add_clip", "src": "s1", "out": 20, "after": "end", "move": "push"},
    )
    out, made = make(empty, exe, "final")
    assert made["frames"] == 60
    shown = pictures(out)
    assert [number(picture) for picture in shown[20:40]] == list(range(40, 60))
    # The wide photo is whole, with black above it; pushed in, it fills the picture.
    assert shown[5][1080 * 20 + 540] < 25 < shown[5][1080 * 960 + 540]
    assert shown[50][1080 * 20 + 540] > 50
    sound = array.array("h", ffmpeg("-i", out, "-map", "0:a", "-ac", 1, "-f", "s16le", "-"))
    assert max(map(abs, sound)) < 20


def test_an_insert_covers_its_phrase_and_nothing_more(bench, exe):
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w4", "after": "end"})
    at = {"clip": "c1", "from": "w2", "to": "w3"}
    bench.edit({"op": "add_insert", "src": "s2", "in": 0, "out": 90, "at": at})
    out, _ = make(bench, exe)
    # In grey the photo is 73, the film 97.
    dark = [i for i, picture in enumerate(pictures(out, 54, 96)) if max(picture[:1000]) < 85]
    assert dark == list(range(12, 36))


def test_a_caption_ends_with_its_clip_and_does_not_stand_on_the_next_photo(bench, exe):
    bench.edit(
        {"op": "add_clip", "src": "s2", "out": 30, "after": "end"},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"},
        {"op": "add_clip", "src": "s2", "out": 30, "after": "end"},
    )
    job = render.job_of(bench.project, bench.reel)
    stage = render.Stage(exe, job["stage"], job["fonts"], bench.project.folder)
    try:
        page = stage.open()
        drawn = [bool(page.js(f"S.seek({frame}, 'front').box")) for frame in range(96)]
    finally:
        stage.close()
    assert drawn == [False] * 30 + [True] * 36 + [False] * 30


def test_the_words_of_the_person_are_text_and_not_markup(bench, exe):
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"})
    bench.edit({"op": "caption", "clip": "c1", "words": ["w3"], "text": "<img src=x> &amp;"})
    job = render.job_of(bench.project, bench.reel)
    stage = render.Stage(exe, job["stage"], job["fonts"], bench.project.folder)
    try:
        page = stage.open()
        lines = " ".join(" ".join(block["lines"]) for block in page.js("S.blocks"))
        assert "<img src=x> &amp;" in lines
        assert "<b>три</b>" in lines
        # What is really on the plates, without the hidden line that measures the text.
        shown = "[...document.querySelectorAll('#stage div')].filter(e => !e.children.length"
        shown += " && e.getClientRects().length).map(e => e.textContent).join(' ')"
        drawn = ""
        for frame in range(96):
            page.js(f"S.seek({frame}, 'front'), 1")
            drawn += page.js(shown)
            assert page.js("document.querySelectorAll('img, b').length") == 0
        assert "<b>три</b>" in drawn
        assert "<img" in drawn
    finally:
        stage.close()


def test_a_reel_of_many_clips_is_made_from_one_reading_of_the_sound(bench, exe):
    """After the pauses a long talk is a hundred clips; clips may also stand in another order."""
    order = [("w8", "w8"), *[(f"w{i}", f"w{i}") for i in range(1, 8)]]
    for first, last in order:
        bench.edit({"op": "add_clip", "src": "s1", "from": first, "to": last, "after": "end"})
    from reelsmaker import sound

    work = bench.project.folder / "work"
    work.mkdir()
    voice, speech = sound.spoken(render.job_of(bench.project, bench.reel), work)
    assert len(voice) == 96 * sound.PER_FRAME
    assert [name for name, _, _ in speech] == ["s1", "s1"], "w8, and then one take"
    assert len(list(work.glob("track-*"))) == 1
    # The beep of frame 90 is said in w8, which now comes first: 90 - 84 = 6.
    loud = abs(voice[:, 0]).reshape(96, -1).max(axis=1)
    assert loud[6] > 0.4 > loud[5]


def test_a_corrected_word_costs_only_its_own_piece(bench, exe):
    for first, last in (("w1", "w2"), ("w4", "w5"), ("w7", "w8")):
        bench.edit({"op": "add_clip", "src": "s1", "from": first, "to": last, "after": "end"})
    _, made = make(bench, exe)
    assert (made["pieces"], made["reused"]) == (3, 0)
    for clip, word in (("c2", "w4"), ("c3", "w8")):  # the last phrase of the reel is no exception
        bench.edit({"op": "caption", "clip": clip, "words": [word], "text": "Вчера"})
        _, made = make(bench, exe)
        assert made["reused"] == 2


def test_another_text_of_the_card_leaves_every_other_piece(bench, exe):
    """The page keeps every title from the start: one that is hidden must not name the picture."""
    for first, last in (("w1", "w3"), ("w4", "w5"), ("w7", "w8")):
        bench.edit({"op": "add_clip", "src": "s1", "from": first, "to": last, "after": "end"})
    bench.edit({"op": "add_scene", "type": "cta", "at": "end", "props": {"text": "Приходите"}})
    out, made = make(bench, exe)
    assert (made["pieces"], made["reused"]) == (4, 0)
    before = pictures(out, 540, 960)
    card = bench.reel.data["scenes"][0]["id"]
    bench.edit({"op": "change_scene", "scene": card, "props": {"text": "Заходите"}})
    out, made = make(bench, exe)
    after = pictures(out, 540, 960)
    assert made["reused"] == 3
    assert after[0] == before[0]
    assert after[-1] != before[-1]  # and the card is the new one


def test_the_base_is_the_same_reel_without_graphics_and_outlives_a_caption(bench, exe):
    for first, last in (("w1", "w3"), ("w6", "w8")):
        bench.edit({"op": "add_clip", "src": "s1", "from": first, "to": last, "after": "end"})
    at = {"clip": "c1", "from": "w2", "to": "w2"}
    bench.edit({"op": "add_insert", "src": "s2", "in": 0, "out": 12, "at": at})
    base = bench.project.folder / "base.mp4"
    heard = []
    out, _ = make(bench, exe, base=base, say=lambda **news: heard.append(news.get("ready")))
    assert [ready for ready in heard if ready is not None] == [[], ["c1"], ["c1", "c2"]]
    plain, drawn = pictures(base, 540, 960), pictures(out, 540, 960)
    assert len(plain) == len(drawn) == 72
    # The place of the captions: white plates in the reel, only the film in the base.
    place = slice(540 * 650, 540 * 700)
    assert max(drawn[30][place]) > 220
    assert max(max(picture[place]) for picture in plain) < 130
    assert max(plain[15][:1000]) < 85  # the photo over the speech is in the base too
    probe = ["ffprobe", "-v", "error", "-select_streams", "v", "-of", "csv=p=0"]
    probe += ["-show_entries", "packet=pts_time,flags", str(base)]
    packets = subprocess.run(probe, capture_output=True, text=True, check=True).stdout.split()
    keys = sorted(float(row.split(",")[0]) for row in packets if ",K" in row)
    assert max(b - a for a, b in zip(keys, keys[1:], strict=False)) <= 1.001
    before = sorted(file.name for file in bench.project.folder.glob("work/pieces/*.mp4"))
    bench.edit({"op": "caption", "clip": "c2", "words": ["w6"], "text": "вдруг"})
    make(bench, exe, base=base)
    after = sorted(file.name for file in bench.project.folder.glob("work/pieces/*.mp4"))
    assert len(before) == 4
    assert len(set(after) - set(before)) == 1


def test_the_browser_starts_when_many_files_are_open(exe, tmp_path):
    """The descriptors of its pipe have two digits then; the shell of Debian cannot pass them."""
    from reelsmaker.chrome import Chrome

    files = [open(tmp_path / f"{i}", "w") for i in range(20)]
    try:
        chrome = Chrome(exe, tmp_path)
        try:
            assert chrome.js("1 + 1") == 2
        finally:
            chrome.close()
    finally:
        for file in files:
            file.close()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only Linux takes the sandbox")
def test_the_browser_starts_where_the_system_refuses_its_sandbox(exe, tmp_path):
    """A server of root, Docker, Ubuntu since 23.10. There the profile of AppArmor lets only the
    Chrome of the system have a sandbox, and that of Hermes, as this copy, lies elsewhere."""
    from reelsmaker.chrome import start

    own = exe.resolve()
    shutil.copytree(own.parent, tmp_path / "chrome", symlinks=True)
    chrome = start(tmp_path / "chrome" / own.name, tmp_path)
    try:
        assert chrome.js("1 + 1") == 2
    finally:
        chrome.close()


def windows_of(pid: int) -> set[str]:
    """The kinds of windows a process has, hidden ones too."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    found = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(window, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
        if owner.value == pid:
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(wintypes.HWND(window), name, len(name))
            found.add(name.value)
        return True

    user32.EnumWindows(look, 0)
    return found


@pytest.mark.skipif(os.name != "nt", reason="only Windows keeps the icon of a killed program")
def test_the_browser_puts_no_icon_beside_the_clock(exe, tmp_path):
    """We kill the browser, so its icon would stay until the mouse passes over it.

    The icon itself comes a little late or not at all; the hidden window that serves it is there
    within half a second of every start.
    """
    from reelsmaker.chrome import Chrome

    chrome = Chrome(exe, tmp_path)
    try:
        seen = set()
        end = time.monotonic() + 3
        while time.monotonic() < end and "Chrome_StatusTrayWindow" not in seen:
            seen |= windows_of(chrome.process.pid)
            time.sleep(0.1)
    finally:
        chrome.close()
    assert seen  # its other windows are there: we looked at the right process
    assert "Chrome_StatusTrayWindow" not in seen


def test_the_studio_gets_the_graphics_without_opening_a_single_film(bench):
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"})
    bench.edit({"op": "add_scene", "type": "hook", "at": "start", "props": {"text": "Раз"}})
    job = render.job_of(bench.project, bench.reel)
    shutil.rmtree(bench.project.folder / "sources")
    assert render.stage_of(bench.project, bench.reel) == job["stage"]


def test_a_cut_at_the_beginning_keeps_the_later_pieces(bench, exe):
    for first, last in (("w1", "w3"), ("w4", "w5"), ("w7", "w8")):
        bench.edit({"op": "add_clip", "src": "s1", "from": first, "to": last, "after": "end"})
    make(bench, exe)
    bench.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w1"})
    _, made = make(bench, exe)
    assert made["reused"] == 2


@pytest.mark.skipif(os.name != "nt", reason="only Windows keeps a file that is being read")
def test_the_studio_may_be_reading_the_video_that_is_made_anew(bench, exe, monkeypatch):
    """The same edit is made once more when the work was cut off at its very end."""
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w1", "after": "end"})
    bench.edit({"op": "set", "cover": {"text": "Чай"}})
    base, cover = bench.project.folder / "base.mp4", bench.project.folder / "cover.jpg"
    out, _ = make(bench, exe, base=base, cover=cover)
    reading = {path: open(path, "rb") for path in (base, out, cover)}  # noqa: SIM115
    refused, real = [], os.replace

    def replace(source, target):
        try:
            real(source, target)
        except PermissionError:
            refused.append(target)
            reading[target].close()  # the player has got its piece
            raise

    monkeypatch.setattr(os, "replace", replace)
    make(bench, exe, base=base, cover=cover)
    assert refused == [cover, base, out], "each was busy, and each is there"


def test_killed_ffmpeg_and_killed_browser_do_not_spoil_the_reel(bench, exe):
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"})
    victims = iter(["ffmpeg", "browser"])
    browsers = {}
    calls = 0

    def hook(piece, process, page):
        nonlocal calls
        calls += 1
        browsers[page.process.pid] = page.process
        if calls in (2, 4):
            (process if next(victims) == "ffmpeg" else page.process).kill()

    out, made = make(bench, exe, hook=hook)
    assert len(made["retries"]) == 2
    assert len(pictures(out, 54, 96)) == 96
    assert len(browsers) == 3
    assert all(process.poll() is not None for process in browsers.values())
    assert not list(bench.project.folder.glob("work/**/reelsmaker-chrome-*"))


@pytest.mark.parametrize("joined", ["base.mp4", "reel.mp4"])
def test_a_stop_while_the_files_are_joined_leaves_neither(bench, exe, joined):
    """Neither the first of the two files alone, nor both when the second is ready as well."""
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"})
    bench.edit({"op": "set", "style": "none"})
    work = bench.project.folder / "work"
    base = work / "base.mp4"

    def say(**news):
        if list(work.glob(f"run-*/{joined}")):
            raise Stopped

    with pytest.raises(Stopped):
        make(bench, exe, base=base, say=say)
    assert not base.exists()
    assert not (work / "draft.mp4").exists()
    if joined == "base.mp4":  # heard at once, not when all the joining is over
        assert not list(work.glob("run-*/reel.mp4"))
    # What was made before the stop is not lost.
    out, made = make(bench, exe, base=base)
    assert (made["reused"], out.exists(), base.exists()) == (made["pieces"], True, True)


def test_a_stop_ends_a_running_ffmpeg_at_once():
    asked = []

    def say():
        asked.append(1)
        if len(asked) > 1:
            raise Stopped

    began = time.monotonic()
    with pytest.raises(Stopped):  # ten seconds of silence, read as slowly as they sound
        silence = ["-re", "-f", "lavfi", "-i", "anullsrc", "-t", "10", "-f", "null", "-"]
        render.run(silence, 60, "silence", say)
    assert time.monotonic() - began < 5


def test_the_final_file_is_loud_as_the_networks_want(bench, exe):
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"})
    out, _ = make(bench, exe, "final")
    meter = ["ffmpeg", "-nostats", "-hide_banner", "-nostdin", "-i", str(out)]
    meter += ["-af", "ebur128=peak=true", "-f", "null", "-"]
    said = subprocess.run(meter, capture_output=True, check=True).stderr.decode()
    assert abs(float(re.findall(r"I:\s+(-?[\d.]+) LUFS", said)[-1]) + 14) <= 1
    assert float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", said)[-1]) <= -1


def test_what_cannot_be_drawn_is_said_and_not_left_out(bench):
    """A caption style nobody has made, and a scene in a project of a newer version."""
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"})
    bench.edit({"op": "set", "style": "neon"})
    with pytest.raises(render.NotYet, match="neon"):
        render.job_of(bench.project, bench.reel)
    bench.undo()
    path = bench.project.folder / "reel.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["scenes"].append({"id": "g1", "type": "sticker", "at": "start", "props": {}})
    data["ids"]["g"] = 1
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(render.NotYet, match="sticker"):
        render.job_of(bench.project, bench.reel)


def test_captions_follow_the_cut_and_the_corrections(bench):
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"})
    bench.edit({"op": "caption", "clip": "c1", "words": ["w2"], "text": "запустили большую"})
    bench.edit({"op": "caption", "clip": "c1", "words": ["w8"], "text": ""})
    bench.edit({"op": "cut", "clip": "c1", "from": "w4", "to": "w5"})
    words = render.caption_words(bench.reel)
    shown = [(word["text"], word["start"], word["end"]) for word in words]
    assert shown == [
        ("Мы", 0, 0.4),
        ("запустили", 0.4, 0.625),  # 9 letters of 16: said longer than the other
        ("большую", 0.625, 0.8),
        ("школу", 0.8, 1.2),
        ("сделали", 1.2, 1.6),
        ("<b>три</b>", 1.6, 2.0),
    ]


# --- the copy for Telegram --------------------------------------------------------------------


@pytest.fixture(scope="module")
def heavy_film(tmp_path_factory):
    """Six seconds that compress badly, 1080 wide, with sound."""
    file = tmp_path_factory.mktemp("copy") / "Готовый ролик.mp4"
    noise = "nullsrc=s=540x960:r=30,geq=random(1)*255:128:128,scale=1080:1920:flags=neighbor"
    ffmpeg(
        *("-f", "lavfi", "-i", noise, "-f", "lavfi", "-i", "sine=440:r=48000", "-t", 6),
        *("-c:v", "libx264", "-preset", "ultrafast", "-crf", 30, "-pix_fmt", "yuv420p"),
        *("-c:a", "aac", "-b:a", "192k", file),
    )
    return file


@pytest.mark.parametrize(("most", "width"), [(6_000_000, 1080), (1_200_000, 720)])
def test_the_copy_for_telegram_fits_and_loses_nothing(heavy_film, tmp_path, most, width):
    before = heavy_film.read_bytes()
    assert len(before) > most
    out = tmp_path / "copy.mp4"
    assert render.lighten(heavy_film, out, most, tmp_path / "work", lambda **state: None)
    assert 0.5 * most < out.stat().st_size <= most, "the room is used"
    assert heavy_film.read_bytes() == before
    facts = media.probe(out)
    assert (facts.frames, facts.width) == (180, width)
    sound = [
        ffmpeg("-i", file, "-map", "0:a", "-c", "copy", "-f", "adts", "-")
        for file in (heavy_film, out)
    ]
    assert sound[0] == sound[1], "its loudness has been measured, nobody encodes it again"
    assert list((tmp_path / "work").iterdir()) == []


def test_a_reel_too_long_for_telegram_gets_no_unwatchable_copy(heavy_film, tmp_path):
    out = tmp_path / "copy.mp4"
    assert not render.lighten(heavy_film, out, 300_000, tmp_path / "work", lambda **state: None)
    assert not out.exists()


def test_a_copy_that_came_out_too_large_is_not_given(heavy_film, tmp_path, monkeypatch):
    """The encoder misses its bitrate every time."""
    monkeypatch.setattr(render, "SOUND_RATE", -3_000_000)
    out = tmp_path / "copy.mp4"
    assert not render.lighten(heavy_film, out, 1_200_000, tmp_path / "work", lambda **state: None)
    assert not out.exists()


def test_a_work_cut_off_at_the_copy_makes_only_the_copy(heavy_film, stock, monkeypatch):
    """The final is there already: it is neither drawn again nor touched."""
    monkeypatch.setattr(jobs, "TELEGRAM", 6_000_000)
    monkeypatch.setattr(jobs, "_draw", lambda *arguments: pytest.fail("drawn again"))
    project = stock.project
    final = jobs.result_path(project, "final", stock.reel)
    base = jobs.result_path(project, "base", stock.reel)
    final.parent.mkdir()
    shutil.copy(heavy_film, final)
    base.write_bytes(b"0")
    jobs._write(base.with_suffix(".json"), {"drawn": []})
    state = {"rev": stock.reel.rev, "kind": "final", "options": {"telegram": True}}
    done = jobs._render(project, state, lambda **news: None)
    assert (done["file"], done["copied"]) == (str(final), True)
    assert jobs.light(final).stat().st_size <= 6_000_000
    assert final.read_bytes() == heavy_film.read_bytes()
