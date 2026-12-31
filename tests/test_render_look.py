"""The look of the finished file: the frame, the camera, titles, the card, the cover, the music.

Like test_render: needs ffmpeg and a Chromium. What the page draws is asked from the page, and
what ends up in the file is read back from its pictures.
"""

import math
import subprocess

import pytest
from films import ffmpeg, film, needs_ffmpeg, number, pictures
from test_faces import box, saw
from test_render import bench, exe, make, talking  # noqa: F401  the same film and browser

np = pytest.importorskip("numpy", reason="the sound needs numpy")
Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")

from reelsmaker import brand, framing, media, render, sound  # noqa: E402
from reelsmaker.project import FINAL_CARD, _write  # noqa: E402

pytestmark = needs_ffmpeg


def shot(path, frame: int):
    """One frame of a finished file in colour."""
    pick = f"select=eq(n\\,{frame}),scale=1080:1920:in_color_matrix=bt709:out_range=pc,format=rgb24"
    raw = ffmpeg("-i", path, "-vf", pick, "-frames:v", 1, "-f", "rawvideo", "-")
    return Image.frombytes("RGB", (1080, 1920), raw)


def near(pixel: tuple, colour: str, by: int = 6) -> bool:
    want = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    return all(abs(a - b) <= by for a, b in zip(pixel, want, strict=True))


def page(bench, exe):  # noqa: F811
    job = render.job_of(bench.project, bench.reel)
    return render.Stage(exe, job["stage"], job["fonts"], bench.project.folder)


@pytest.fixture
def green(bench):  # noqa: F811
    """The made-up brand of the tests, in the folder where the project looks for it."""
    home = brand.home_of(bench.project)
    brand.save(home, "kettle", {"colors": {"primary": "#1F6F5C", "accent": "#F4C95D"}})
    bench.edit({"op": "set", "brand": "kettle"})
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"})
    return bench


def scene(kind: str, text: str, at="start", **props) -> dict:
    return {"op": "add_scene", "type": kind, "at": at, "props": {"text": text, **props}}


# --- the whole file ---


def test_a_framed_reel_in_a_brand_with_its_card_and_cover(green, exe):  # noqa: F811
    green.edit(
        {"op": "set", "layout": "framed", "cover": {"text": "Чай\nбез спешки"}},
        {"op": "set", "cover": {"at": {"clip": "c1", "frame": 40}}},
        scene("cta", "Заходите", "end"),
    )
    base, cover = green.project.folder / "base.mp4", green.project.folder / "cover.jpg"
    out, made = make(green, exe, base=base, cover=cover)
    assert made["frames"] == 96 + FINAL_CARD
    left, top, wide, high = framing.WINDOW
    for path in (out, base):
        seen = shot(path, 50)
        assert near(seen.getpixel((540, 100)), "#1F6F5C"), "the field of the brand"
        assert near(seen.getpixel((540, top + 20)), "#7A5C4A", 14), "the film in the window"
    corner = (left + 5, top + 5)
    assert near(shot(out, 50).getpixel(corner), "#1F6F5C"), "round corners"
    for frame in (96, 155):  # nothing of the film under the card, in the base either
        for path in (out, base):
            assert near(shot(path, frame).getpixel((30, 1000)), "#1F6F5C")
    letters = np.asarray(shot(out, 150).convert("L"))[800:1100]
    assert letters.max() > 230, "the words of the card"
    picture = Image.open(cover)
    assert (picture.format, picture.size) == ("JPEG", (1080, 1920))
    grey = picture.convert("L").tobytes()
    assert number(grey) == 40, "the frame that was named, over the whole screen"
    assert any(
        near(picture.getpixel((x, y)), "#F4C95D", 8) for x in (70,) for y in range(420, 1500)
    )
    assert {text["kind"] for text in made["title"]["texts"]} == {"cover"}


def test_the_camera_in_the_file_stands_where_the_titles_think_it_does(bench, exe, tmp_path):  # noqa: F811
    """`framing` works out where a face is, ffmpeg moves the picture: they have to agree, also after
    a cut in the middle of a zoom. The mark is the left end of the white bar of the film."""
    saw(bench, "s1", [[box(0.35, 0.55)]] * 20)
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"})
    bench.edit({"op": "look", "clip": "c1", "camera": {"zoom": [1.0, 1.3]}})
    bench.edit(
        {"op": "cut", "clip": "c1", "from": "w4", "to": "w5"}, {"op": "set", "style": "none"}
    )
    out, _ = make(bench, exe, "final")
    reel, seen = bench.reel, pictures(out)
    for clip in reel.data["clips"]:
        first, last = reel.span(clip)
        shown = framing.shot(bench.project, reel, clip, first, last, "full")
        for source in (first, (first + last) // 2, last - 1):
            # The bar of the frame number: 180..900 across, 930..990 down, black around the ones.
            want = framing.on_screen(
                (180 / 1080, 930 / 1920, 900 / 1080, 990 / 1920), shown, source
            )
            picture = np.frombuffer(seen[reel.starts[clip["id"]] + source - first], np.uint8)
            row = picture.reshape(1920, 1080)[round((want[1] + want[3]) / 2)].astype(int)
            wall = 97  # grey of the film beside the bar
            edge = np.flatnonzero(np.abs(row - wall) > 40)
            assert edge[0] == pytest.approx(want[0], abs=2), (clip["id"], source)
            assert edge[-1] + 1 == pytest.approx(min(1080, want[2]), abs=2), (clip["id"], source)
    assert framing.zoom_at(shown["camera"], reel.span(clip)[0]) > 1.1


def test_a_horizontal_film_shows_the_speaker_at_its_edge(empty, exe, tmp_path):  # noqa: F811
    wide = tmp_path / "wide.png"
    picture = Image.new("RGB", (1920, 1080), "#7A5C4A")
    picture.paste("#205090", (1500, 300, 1700, 600))
    picture.save(wide)
    media.take(empty.project, wide)
    empty.edit({"op": "add_clip", "src": "s1", "out": 5, "after": "end"})
    middle = empty.project.folder / "middle.mp4"
    render.render(job_of(empty), work_of(empty), middle, "draft", exe=exe)
    assert near(shot(middle, 2).getpixel((540, 800)), "#7A5C4A", 10)
    saw(empty, "s1", [[box(1600 / 1920, 450 / 1080, 0.1, 0.27)]], size=(1920, 1080))
    out = empty.project.folder / "aimed.mp4"
    render.render(job_of(empty), work_of(empty), out, "draft", exe=exe)
    assert near(shot(out, 2).getpixel((540, 800)), "#205090", 10)


def job_of(bench):  # noqa: F811
    return render.job_of(bench.project, bench.reel)


def work_of(bench):  # noqa: F811
    work = bench.project.folder / "work"
    work.mkdir(exist_ok=True)
    return work


# --- what the page draws ---


def test_a_hook_takes_the_place_of_the_captions_and_a_title_does_not(green, exe):  # noqa: F811
    green.edit(scene("title", "Адрес", {"clip": "c1", "from": "w4", "to": "w7"}))
    green.edit(scene("hook", "Чай", {"clip": "c1", "from": "w1", "to": "w3"}))
    stage = page(green, exe)
    try:
        texts = stage.open().js("S.texts()")
    finally:
        stage.close()
    kinds = {text["kind"]: text for text in texts}
    assert set(kinds) == {"hook", "title", "captions"}
    assert min(text["from"] for text in texts if text["kind"] == "captions") == 36
    title, captions = kinds["title"]["box"], kinds["captions"]["box"]
    assert title[3] < captions[1], "one above the other"
    assert kinds["hook"]["under"] == "#F4C95D" and kinds["title"]["under"] == "#1F6F5C"


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("Почему кофе горчит", 2),
        ("Почему ваш кофе всегда горчит и что с этим делать дома", 3),
        ("Свой\nперенос", 2),
        ("Непереносимоедлинноесловобезпробеловсовсем", 1),
    ],
)
def test_a_hook_is_large_and_whole_whatever_its_length(green, exe, text, lines):  # noqa: F811
    saw(green, "s1", [[box(0.5, 0.4)]] * 20)
    green.edit(scene("hook", text, small="Коротко"))
    stage = page(green, exe)
    try:
        view = stage.open()
        hook = view.js("S.texts()")[0]
        plates = view.js("S.root.querySelectorAll('div[style*=\"-0.01em\"]').length")
    finally:
        stage.close()
    assert plates == lines
    left, top, right, bottom = hook["box"]
    assert left >= 59 and right <= 941, "nothing is cut off at the side"
    assert top >= 250 and bottom <= 0.325 * 1920 - 55, "above the face"
    assert hook["size"] >= (60 if lines > 1 else 30)
    assert "Коротко" in hook["text"]


@pytest.mark.parametrize(
    ("small", "least"),
    [
        ("Запись по телефону и в мессенджерах, ежедневно с десяти утра до десяти вечера", 40),
        ("Запись по телефону и в мессенджерах каждый день\nБез выходных", 40),
        ("Каждый день с 10 до 22", 43),  # it fits: as large as beside this title it always was
        ("https://kettle-and-friends.example/very-long-address/of-the-page/with-tea", 20),
        ("每天早上十点到晚上十点都可以通过电话或者即时通讯软件预约我们的茶会活动欢迎光临", 40),
    ],
)
def test_the_small_line_of_the_card_stays_in_the_picture(green, exe, small, least):  # noqa: F811
    green.edit(scene("cta", "Заходите", "end", small=small))
    stage = page(green, exe)
    try:
        view = stage.open()
        view.js("S.seek(150, 'front'), 1")
        line = view.js(
            """(() => {
              const box = [...S.root.querySelectorAll('div')].filter((e) => !e.children.length
                && e.style.fontWeight === '500' && e.textContent).pop();
              const range = document.createRange(); range.selectNodeContents(box);
              const all = [...range.getClientRects()];
              return { left: Math.min(...all.map((r) => r.left)), text: box.textContent,
                right: Math.max(...all.map((r) => r.right)), size: parseFloat(box.style.fontSize) };
            })()"""
        )
        card = next(text for text in view.js("S.texts()") if text["kind"] == "cta")
    finally:
        stage.close()
    assert line["text"].replace("\u00a0", " ") == small
    assert line["left"] >= 60 and line["right"] <= 1020
    assert line["size"] >= least
    assert card["box"][0] >= 60 and card["box"][2] <= 1020


def test_a_logo_is_drawn_on_the_card_before_the_picture_is_taken(green, exe, tmp_path):  # noqa: F811
    Image.new("RGB", (400, 200), "#C02020").save(tmp_path / "logo.png")
    home = brand.home_of(green.project)
    brand.save(home, "kettle", {"logos": {"on_dark": str(tmp_path / "logo.png")}})
    green.edit(scene("cta", "Заходите", "end"))
    out, _ = make(green, exe)
    seen = np.asarray(shot(out, 96 + 40)).astype(int)
    red = (seen[..., 0] > 160) & (seen[..., 1] < 70)
    assert red.sum() > 20000


def test_a_logo_of_another_colour_is_another_picture(green, exe, tmp_path):  # noqa: F811
    """Its name is a part of the name of the finished piece: with the same one the card with the
    old logo was taken again."""
    home, logo = brand.home_of(green.project), tmp_path / "logo.svg"
    green.edit(scene("cta", "Заходите", "end"))
    keys = set()
    for colour in ("#000000", "#f00000", "#0f0000", "#00f000", "#000f00", "#0000f0", "#00000f"):
        logo.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50">'
            f'<rect width="50" height="50" fill="{colour}"/></svg>'
        )
        brand.save(home, "kettle", {"logos": {"on_dark": str(logo)}})
        opened = page(green, exe)
        try:
            keys.add(opened.open().js("S.plan(130, 131)")["runs"][0]["key"])
        finally:
            opened.close()
    assert len(keys) == 7


# --- the sound, without a picture ---


def tone(path, hertz: int, seconds: float, loud: float):
    source = f"aevalsrc='{loud}*sin(2*PI*{hertz}*t)':s=48000:d={seconds}"
    ffmpeg("-f", "lavfi", "-i", source, "-c:a", "pcm_s16le", path)
    return path


def heard(track, hertz: int) -> list[float]:
    """The level of one tone in dB, for every tenth of a second."""
    raw = ffmpeg("-i", track, "-ac", 1, "-ar", 48000, "-f", "f32le", "-")
    samples = np.frombuffer(raw, "<f4")
    turn = np.exp(-2j * math.pi * hertz * np.arange(4800) / 48000)
    parts = samples[: len(samples) // 4800 * 4800].reshape(-1, 4800)
    return [20 * math.log10(2 * abs((part * turn).mean()) + 1e-6) for part in parts]


@pytest.fixture
def spoken(tmp_path):
    """Ten seconds: a voice of 300 Hz at 1-3 s and 6-8 s, and a card of two seconds at the end."""
    voice = "0.2*sin(2*PI*300*t)*(between(t,1,3)+between(t,6,8))"
    talk = tmp_path / "talk.wav"
    source = f"aevalsrc='{voice}':s=48000:d=10"
    ffmpeg("-f", "lavfi", "-i", source, "-c:a", "pcm_s16le", talk)
    clip = {"file": str(talk), "src": "s1", "in": 0, "out": 300, "sound": True, "speech": True}
    return {"clips": [clip], "inserts": [], "card": 60}


def music(path, **more) -> dict:
    return {"file": str(path), "level": sound.LEVEL, "at": 0, "skip": 0, **more}


def lufs(path) -> float:
    return float(sound.loudness(path)["input_i"])


@pytest.mark.parametrize("loud", [0.9, 0.03])
def test_music_lies_under_the_voice_however_loud_the_track_is(spoken, tmp_path, loud):
    track = tone(tmp_path / "m.wav", 1000, 15, loud)
    out = sound.make({**spoken, "music": music(track)}, tmp_path)
    voice, song = heard(out, 300), heard(out, 1000)
    assert abs(lufs(out) + 14) <= 1
    assert 12 <= voice[20] - song[20] <= 32, "the speech is understood"
    assert 5 <= song[45] - song[20] <= 12, "and in the pause the music comes up"
    assert song[45] > -45


def test_music_goes_on_under_the_card_and_dies_away(spoken, tmp_path):
    track = tone(tmp_path / "m.wav", 1000, 15, 0.3)
    song = heard(sound.make({**spoken, "music": music(track)}, tmp_path), 1000)
    assert len(song) == 120
    assert song[102] == pytest.approx(song[95], abs=2), "nothing breaks where the card begins"
    assert song[112] < song[104] - 2 and song[118] < song[104] - 15


def test_music_comes_in_where_it_was_put_and_from_the_named_place(spoken, tmp_path):
    first, second = tone(tmp_path / "1.wav", 1000, 5, 0.3), tone(tmp_path / "2.wav", 2000, 10, 0.3)
    track = tmp_path / "m.wav"
    ffmpeg("-i", first, "-i", second, "-filter_complex", "[0][1]concat=n=2:v=0:a=1", track)
    out = sound.make({**spoken, "music": music(track, at=120, skip=120)}, tmp_path)
    low, high = heard(out, 1000), heard(out, 2000)
    assert max(low[:39]) < -70 < -45 < low[43], "silent until its place"
    assert low[55] < -60 < -45 < high[55], "after 4 of its 5 first seconds the second tone comes"


def test_an_insert_is_heard_when_it_was_asked_for(spoken, tmp_path):
    track = tone(tmp_path / "waves.wav", 700, 6, 0.002)
    insert = {"file": str(track), "in": 30, "at": 120, "n": 45, "sound": True}
    out = sound.make({**spoken, "inserts": [insert]}, tmp_path)
    waves = heard(out, 700)
    assert max(waves[:39] + waves[56:]) < -70
    assert waves[47] > -45, "quiet waves are brought up to be heard"
    quiet = sound.make({**spoken, "inserts": [{**insert, "sound": False}]}, tmp_path)
    assert max(heard(quiet, 700)) < -70


def test_clips_without_words_come_to_the_voice(tmp_path):
    """The voice was recorded quietly. After it a loud interruption, somebody quiet whose words
    were not recognised, and two clips that are right as they are."""
    levels = {  # hertz: amplitude, whether somebody speaks there
        300: 0.0178,  # -38 dB, the voice
        700: 0.28,  # 24 dB louder
        500: 0.0040,  # 13 dB quieter, speech
        1100: 0.0112,  # 4 dB quieter
        1500: 0.0020,  # 19 dB quieter, the noise of a room
    }
    clips = []
    for hertz, loud in levels.items():
        file = tone(tmp_path / f"{hertz}.wav", hertz, 3, loud)
        clip = {"file": str(file), "src": str(hertz), "in": 0, "out": 90, "sound": True}
        talk = [(9, 81)] if hertz in (500, 1100) else []
        clips.append({**clip, "speech": hertz == 300, "talk": talk})
    out = sound.make({"clips": clips, "inserts": []}, tmp_path)
    voice = heard(out, 300)[15]
    beside = [heard(out, h)[30 * n + 15] - voice for n, h in enumerate(levels)]
    assert abs(lufs(out) + 14) <= 1
    assert beside[1] == pytest.approx(0, abs=1), "the interruption is no louder than the voice"
    assert beside[2] == pytest.approx(sound.INSERT, abs=1), "and the quiet one can be heard"
    assert beside[3] == pytest.approx(-4, abs=1), "what was right has not changed"
    assert beside[4] == pytest.approx(-19, abs=1), "nor is the noise of a room raised"


def test_the_renderer_knows_where_somebody_speaks_without_words(bench):  # noqa: F811
    """As `prepare` has written it down: seconds of the film."""
    source = bench.reel.sources["s1"]
    note = {"sha256": source["sha256"], "transcript": source["transcript"]}
    spoken = {**note, "speech": [[0.5, 1.0], [2.0, 2.9], [3.8, 3.9]], "unheard": [[2.0, 2.9]]}
    path = bench.project.folder / "analysis" / "s1.json"
    path.parent.mkdir(exist_ok=True)
    _write(path, spoken)
    bench.edit(
        {"op": "add_clip", "src": "s1", "in": 45, "out": 81, "after": "end"},
        {"op": "add_clip", "src": "s1", "in": 100, "out": 118, "after": "end"},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w8", "after": "end"},
    )
    clips = render.job_of(bench.project, bench.reel)["clips"]
    assert [clip["talk"] for clip in clips] == [[(15, 36)], [], []], "a cough is no speech"


def test_a_draft_from_before_the_speech_was_heard_is_not_given_again(bench):  # noqa: F811
    """The clip without words is quiet in it: nobody knew yet that somebody speaks there."""
    from reelsmaker import jobs

    def names():
        kinds = ("draft", "final")
        return {kind: jobs.result_path(bench.project, kind, bench.reel) for kind in kinds}

    source = bench.reel.sources["s1"]
    note = {"sha256": source["sha256"], "transcript": source["transcript"], "unheard": []}
    path = bench.project.folder / "analysis" / "s1.json"
    path.parent.mkdir(exist_ok=True)
    bench.edit({"op": "add_clip", "src": "s1", "in": 45, "out": 81, "after": "end"})
    before = names()
    _write(path, {**note, "speech": [[5.0, 5.9]]})
    assert names() == before, "what is spoken outside of the clip changes nothing in the reel"
    _write(path, {**note, "speech": [[2.0, 2.9]]})
    after = names()
    assert all(after[kind] != before[kind] for kind in before)


def test_the_loudness_of_a_film_is_measured_without_its_pictures(tmp_path, monkeypatch):
    path, said, real = film(tmp_path / "a.mp4", 1), [], sound.ffmpeg

    def ffmpeg_of_the_plugin(*arguments, **more):
        said.append(real(*arguments, **more))
        return said[-1]

    monkeypatch.setattr(sound, "ffmpeg", ffmpeg_of_the_plugin)
    assert -40 < sound.track_loudness(path) < 0
    assert b"Audio:" in said[0].stderr
    assert b"h264 (native) -> " not in said[0].stderr


def test_a_reel_with_nothing_but_music(tmp_path):
    track = tone(tmp_path / "m.wav", 1000, 4, 0.1)
    silent = {"file": "none", "src": "s1", "in": 0, "out": 150, "sound": False, "speech": False}
    job = {"clips": [silent], "inserts": [], "music": music(track, level=sound.ALONE)}
    out = sound.make(job, tmp_path)
    assert abs(lufs(out) + 14) <= 1
    levels = [round(level) for level in heard(out, 1000)]
    assert min(levels[36:42]) > levels[30] - 6, f"no hole where it begins anew: {levels}"
    assert levels[46] > -30, f"a short track begins anew: {levels}"


# --- music as a file ---


def test_music_is_heard_to_its_end_every_time(tmp_path):
    """It is read apart from the voice, and in some runs of ffmpeg 8.0 the end of one ended the
    other too: the final card was silent."""
    track = tone(tmp_path / "m.wav", 1000, 4, 0.1)
    silent = {"file": "none", "src": "s1", "in": 0, "out": 150, "sound": False, "speech": False}
    job = {"clips": [silent], "inserts": [], "music": music(track, level=sound.ALONE)}
    ends = [round(heard(sound.make(job, tmp_path), 1000)[46]) for _ in range(30)]
    assert min(ends) > -30, ends


def test_music_comes_into_the_project_and_a_broken_one_does_not(empty, tmp_path):
    tone(tmp_path / "Песня.wav", 1000, 3, 0.1)
    ffmpeg("-i", tmp_path / "Песня.wav", "-b:a", "96k", tmp_path / "Песня.mp3")
    source = media.take(empty.project, tmp_path / "Песня.mp3")
    assert (source["kind"], source["file"][-4:]) == ("music", ".mp3")
    assert source["frames"] == pytest.approx(90, abs=3)
    whole = (tmp_path / "Песня.wav").read_bytes()
    (tmp_path / "half.wav").write_bytes(b"RIFF" + b"\0" * 400)
    (tmp_path / "list.m4a").write_text("ffconcat version 1.0\nfile 'secret.wav'\n")
    for name in ("half.wav", "list.m4a"):
        with pytest.raises(media.BadFile):
            media.take(empty.project, tmp_path / name)
    assert len(empty.reel.data["sources"]) == 1 and whole


def test_a_film_without_sound_is_not_taken_for_music(empty, tmp_path):
    film(tmp_path / "a.mp4", 1)
    ffmpeg("-i", tmp_path / "a.mp4", "-an", "-c", "copy", tmp_path / "mute.m4a.mp4")
    (tmp_path / "mute.m4a.mp4").rename(tmp_path / "mute.m4a")
    with pytest.raises(media.BadFile, match="no sound"):
        media.take(empty.project, tmp_path / "mute.m4a")


def test_the_sheet_keeps_the_numbers_and_leaves_the_music_out(empty, tmp_path):
    tone(tmp_path / "a.wav", 1000, 1, 0.1)
    Image.new("RGB", (90, 160), "#205090").save(tmp_path / "p.png")
    media.take(empty.project, tmp_path / "a.wav")
    with pytest.raises(media.BadFile, match="only music"):
        media.sheet(empty.project, empty.reel.data["sources"])
    media.take(empty.project, tmp_path / "p.png")
    assert subprocess and media.sheet(empty.project, empty.reel.data["sources"])[:2] == b"\xff\xd8"
