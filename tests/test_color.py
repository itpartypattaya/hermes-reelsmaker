"""The colour: the setting and what stands above what, and the choice of the auto correction."""

import pytest

from reelsmaker import color, jobs
from reelsmaker.ops import EditRefused
from reelsmaker.project import _write


def set_reel(**fields) -> dict:
    return {"op": "set", "color": fields}


def set_clip(clip: str, **fields) -> dict:
    return {"op": "look", "clip": clip, "color": fields}


def of(bench, clip="c1") -> dict:
    reel = bench.reel
    item = reel.clips[clip]
    return color.of(bench.project, reel, item, *reel.span(item))


def filmed(bench, *looks, source="s1") -> None:
    """As if the film had been measured: (warmth, tint, level) for each of its seconds. Without
    any the film could not be read."""
    found = bench.reel.sources[source]
    path = color._note_path(bench.project, source)
    path.parent.mkdir(exist_ok=True)
    note = {"looks": [list(look) for look in looks]} if looks else {"failed": "broken"}
    _write(path, {"sha256": found["sha256"], **note})


# --- the setting ---


def test_a_clip_stands_above_the_reel_field_by_field(twice):
    twice.edit(set_reel(warmth=20, brightness=10), set_clip("c1", brightness=-30))
    assert of(twice, "c1") == {"warmth": 20, "brightness": -30}
    assert of(twice, "c2") == {"warmth": 20, "brightness": 10}
    twice.edit(set_clip("c1", warmth=0))
    assert of(twice, "c1") == {"brightness": -30}, "a zero of the clip takes the reel's away"


def test_a_field_is_changed_without_the_others_and_null_takes_it_back(talk):
    talk.edit(set_clip("c1", warmth=20, contrast=5))
    talk.edit(set_clip("c1", warmth=35))
    assert talk.reel.clips["c1"]["color"] == {"warmth": 35, "contrast": 5}
    talk.edit(set_clip("c1", contrast=None))
    assert talk.reel.clips["c1"]["color"] == {"warmth": 35}
    talk.edit(set_clip("c1", warmth=None))
    assert "color" not in talk.reel.clips["c1"]


def test_all_of_it_goes_back_to_the_ordinary(talk):
    before = talk.content()
    talk.edit(set_reel(auto=True, warmth=10), set_clip("c1", tint=5))
    talk.edit({"op": "set", "color": None}, {"op": "look", "clip": "c1", "color": None})
    assert talk.content() == before
    talk.edit(set_reel(warmth=10))
    talk.edit(set_reel(warmth=0, auto=False))
    assert talk.content() == before, "the reel is again the one that was rendered already"


def test_an_insert_has_a_colour_of_its_own(talk):
    at = {"clip": "c1", "from": "w2", "to": "w4"}
    talk.edit({"op": "add_insert", "src": "s3", "in": 0, "out": 90, "at": at})
    change = {"op": "change_insert", "insert": "i1"}
    talk.edit(set_reel(saturation=30), {**change, "color": {"saturation": -100}})
    insert = talk.reel.data["inserts"][0]
    assert color.of(talk.project, talk.reel, insert, 0, 30) == {"saturation": -100}
    talk.edit({**change, "color": {"warmth": 15}})
    insert = talk.reel.data["inserts"][0]
    assert insert["color"] == {"saturation": -100, "warmth": 15}, "the other field stays"
    talk.edit({**change, "color": None})
    insert = talk.reel.data["inserts"][0]
    assert "color" not in insert
    assert color.of(talk.project, talk.reel, insert, 0, 30) == {"saturation": 30}


def test_the_person_hears_which_clips_keep_their_own_colour(twice):
    twice.edit(set_clip("c1", warmth=20))
    notes = twice.edit(set_reel(warmth=-10))["notes"]
    assert [(note["code"], note["ids"]) for note in notes] == [("own_color", ["c1"])]
    assert twice.edit(set_reel(contrast=10))["notes"] == [], "c1 has no contrast of its own"


@pytest.mark.parametrize(
    "wrong", [{"warmth": 101}, {"warmth": 2.5}, {"tint": "more"}, {"hue": 5}, {"auto": 1}]
)
def test_a_colour_that_means_nothing_is_refused(talk, wrong):
    for edit in (set_reel(**wrong), set_clip("c1", **wrong)):
        with pytest.raises(EditRefused):
            talk.edit(edit)
    assert "color" not in talk.reel.data


def test_a_cut_keeps_the_colour_and_an_undo_takes_it_back(talk):
    talk.edit(set_clip("c1", warmth=20))
    talk.edit({"op": "cut", "clip": "c1", "from": "w5", "to": "w6"})
    assert [clip["color"] for clip in talk.reel.data["clips"]] == [{"warmth": 20}] * 2
    talk.edit(set_reel(auto=True))
    talk.undo()
    assert "color" not in talk.reel.data


# --- what auto chooses ---


def test_auto_is_off_until_it_is_asked_for(talk):
    filmed(talk, *[(60, 0, 0.2)] * 10)
    assert of(talk) == {}
    talk.edit(set_reel(auto=True))
    assert of(talk)["warmth"] < 0 < of(talk)["brightness"]


def test_what_was_set_by_hand_is_added_to_what_auto_has_chosen(talk):
    filmed(talk, *[(20, 0, 0.45)] * 10)
    talk.edit(set_reel(auto=True, warmth=10, contrast=15))
    assert of(talk) == {"warmth": -10, "contrast": 15}


def test_all_clips_of_one_light_get_the_same_correction(talk):
    """The light flickers a little and a person comes and goes: a joint must not show it."""
    filmed(talk, *[(30, 4, 0.30), (38, 0, 0.36), (None, None, 0.25), (26, 2, 0.31)] * 3)
    talk.edit(
        set_reel(auto=True),
        {"op": "cut", "clip": "c1", "from": "w5", "to": "w6"},
        {"op": "cut", "clip": "c3", "from": "w11", "to": "w12"},
    )
    clips = [clip["id"] for clip in talk.reel.data["clips"]]
    assert len(clips) == 3
    assert len({str(of(talk, clip)) for clip in clips}) == 1
    assert of(talk, clips[0])["warmth"] < -20


def test_a_street_and_a_room_in_one_film_are_corrected_apart(talk):
    filmed(talk, *[(24, 0, 0.45)] * 5, *[(0, 60, 0.45)] * 5)
    talk.edit(set_reel(auto=True), {"op": "cut", "clip": "c1", "from": "w12", "to": "w14"})
    first, last = (clip["id"] for clip in talk.reel.data["clips"])
    assert of(talk, first) == {"warmth": -24}
    assert of(talk, last) == {"tint": -12}


def test_an_hour_of_film_is_read_once_for_all_its_clips(talk, monkeypatch):
    """The Studio asks for every clip once a second, in the process of Hermes itself."""
    filmed(talk, *[(20, 0, 0.45)] * 3600)
    talk.edit(set_reel(auto=True))
    read, real = [], color.gathered
    monkeypatch.setattr(color, "gathered", lambda looks: read.append(1) or real(looks))
    assert [of(talk) for _ in range(50)] == [{"warmth": -20}] * 50
    assert len(read) == 1
    filmed(talk, *[(10, 0, 0.45)] * 3599)
    assert of(talk) == {"warmth": -10}, "measured anew"


def test_a_damaged_measurement_is_none_and_does_not_break_the_reel(talk):
    filmed(talk, *[(20, 0, 0.45)] * 10)
    talk.edit(set_reel(auto=True))
    for wrong in (b'{"sha', b"[]", b'{"looks": [5]}', b""):
        color._note_path(talk.project, "s1").write_bytes(wrong)
        assert of(talk) == {}
        assert not color.failed(talk.project, talk.reel.sources["s1"])


def test_a_reel_made_while_the_light_was_unknown_is_made_again_once_it_is_known(talk):
    """The measuring breaks once, the draft comes without the correction, and the next work of
    another kind measures the film: that draft is no longer what the reel looks like."""

    def drafts():
        return jobs.result_path(talk.project, "draft", talk.reel)

    for edit, again in ((set_reel(warmth=10), False), (set_reel(warmth=None, auto=True), True)):
        talk.edit(edit)
        filmed(talk)  # it could not be read
        before = drafts()
        filmed(talk, *[(20, 0, 0.45)] * 10)
        assert (drafts() != before) is again
    talk.edit({"op": "look", "clip": "c1", "color": {"auto": False}})
    known = drafts()
    filmed(talk)
    assert drafts() == known, "nothing of this reel is corrected by itself"


def test_a_clip_gets_the_light_of_most_of_its_frames(talk):
    """One frame of the dark room stood before a second of the street and decided for it."""
    filmed(talk, (60, 0, 0.45), (0, 0, 0.45))
    source = talk.reel.sources["s1"]
    assert color.light(talk.project, source, 29, 59).warmth == 0
    assert color.light(talk.project, source, 5, 35).warmth == 60


def test_auto_has_limits(talk):
    filmed(talk, *[(300, -200, 0.15)] * 10)
    talk.edit(set_reel(auto=True))
    assert of(talk) == {"warmth": -18, "tint": 12, "brightness": 40}


def test_a_strong_light_is_taken_out_by_halves_in_both_ways_alike(talk):
    filmed(talk, *[(100, -30, 0.45)] * 10)
    talk.edit(set_reel(auto=True))
    assert of(talk) == {"warmth": -25, "tint": 8}


@pytest.mark.parametrize(
    ("look", "tones"),
    [
        ((-65, -35, 0.4, 2, 0.05, 0.28), {}),  # a blue sky in a dark window
        ((-12, 0, 0.5), {}),  # a little blue, not corrected either
        ((-3, -12, 0.6, 1.2, 0.34, 0.13), {"contrast": 14, "saturation": 18}),  # haze
        ((None, None, 0.55, 1.3, 0.47, 0.34), {}),  # little contrast, and colour enough
        ((25, -7, 0.5, 1.4, 0.2, 0.3, 0.15, 0.48, -0.3), {"warmth": -12}),  # a face
        ((None, None, 0.16, 4, 0.05, 0.5), {}),  # a stage
        ((None, None, 0.23, 2.9, 0.07, 0.67), {"brightness": 40}),  # an evening at home
    ],
)
def test_what_is_done_with_what_phones_film(look, tones):
    """Round numbers of the kind that films from phones give; what is right was judged by eye."""
    assert color.correction(color.Look(*look)) == tones


@pytest.mark.parametrize(
    "look", [(3, -4, 0.45), (None, None, 0.6), (0, 0, 0.8), (0, 0, 0.05)], ids=str
)
def test_auto_leaves_an_ordinary_picture_and_a_night_alone(talk, look):
    filmed(talk, *[look] * 10)
    talk.edit(set_reel(auto=True))
    assert of(talk) == {}


# --- what is seen in a picture ---

np = pytest.importorskip("numpy", reason="pictures are measured with numpy")


def scene(*parts, light=(1, 1, 1), dim=1.0):
    """(share of the picture, its colour) with some grain, under a light."""
    grain = np.random.default_rng(7)
    rows = []
    for share, rgb in parts:
        count = round(share * 2304)
        rows.append(np.array(rgb) * grain.uniform(0.85, 1.15, (count, 1)))
    lit = np.concatenate(rows) * light * dim + grain.normal(0, 2, (sum(map(len, rows)), 3))
    return np.clip(lit, 0, 255).round().astype(np.uint8)


ROOM = ((0.35, (205, 205, 205)), (0.25, (120, 120, 120)), (0.2, (45, 45, 45)), (0.2, (60, 90, 150)))
SKIN = (205, 150, 125)
YELLOW, GREEN = (1.08, 1.0, 0.78), (0.94, 1.0, 0.92)


def fix(picture) -> dict:
    return color.correction(color.look_at(picture))


def test_the_light_of_a_room_is_found_and_an_ordinary_one_is_not():
    assert fix(scene(*ROOM)) == {}
    yellow, blue, green = (
        fix(scene(*ROOM, light=light)) for light in (YELLOW, (0.9, 1, 1.2), GREEN)
    )
    assert -25 <= yellow["warmth"] <= -20
    assert green["tint"] == 12
    assert blue == {}, "a sky in the window looks the same: a person asks for it in words"


@pytest.mark.parametrize(
    "parts",
    [
        ((0.5, (250, 140, 60)), (0.2, (220, 100, 70)), (0.3, (30, 26, 30))),  # a sunset
        ((0.45, (228, 206, 170)), (0.3, (110, 110, 112)), (0.25, (40, 40, 42))),  # a beige wall
        ((0.45, (165, 200, 238)), (0.35, (80, 110, 50)), (0.2, (45, 60, 35))),  # sky and leaves
        ((0.6, SKIN), (0.2, (235, 235, 235)), (0.2, (40, 40, 40))),  # a face close by
        ((1.0, SKIN),),
    ],
    ids=["sunset", "beige wall", "sky and leaves", "face", "nothing but skin"],
)
def test_colours_of_the_things_themselves_are_no_light(parts):
    assert not {"warmth", "tint"} & set(fix(scene(*parts)))
    assert color.told(color.look_at(scene(*parts))) in ([], ["dark"])


WALL, SHIRT, WOOD = (206, 206, 204), (70, 92, 130), (150, 105, 70)
MIXED = ((0.38, WALL), (0.12, (122, 120, 118)), (0.1, (50, 50, 52)), (0.2, SHIRT), (0.12, SKIN))
MIXED += ((0.08, WOOD),)


@pytest.mark.parametrize(
    "light", [(1.05, 1.0, 0.86), (1.1, 1.0, 0.74), (0.93, 1.0, 0.9), (0.88, 0.98, 1.18)], ids=str
)
def test_the_whole_colour_of_the_light_is_taken_away_and_not_a_half_of_it(light):
    """Among coloured things too. Only the green of a yellow lamp taken out leaves a pink room."""
    found = color.look_at(scene(*MIXED, light=light))
    red, blue = (np.log2(light[i] / light[1]) for i in (0, 2))
    warmth = 100 * (red - blue) / 0.65
    assert abs(found.warmth - warmth) < 12
    assert abs(found.tint - 100 * (red - 0.0025 * warmth) / 0.25) < 12


def test_the_sky_of_an_evening_is_no_light():
    sky = [(70, 60, 120), (125, 80, 104), (180, 100, 87), (240, 120, 70), (248, 155, 80)]
    parts = [(0.14, rgb) for rgb in [*sky, (255, 190, 90)]] + [(0.16, (32, 23, 32))]
    assert fix(scene(*parts)) == {}


def test_a_dim_room_is_made_lighter_and_a_night_is_not():
    dim, night = scene(*ROOM, dim=0.35), scene((0.9, (12, 12, 16)), (0.1, (250, 210, 140)))
    assert fix(dim)["brightness"] > 25
    assert color.told(color.look_at(dim)) == ["dark"]
    assert fix(night) == {}


def test_a_person_before_a_dark_wall_is_not_made_lighter():
    assert "brightness" not in fix(scene((0.25, SKIN), (0.75, (40, 40, 44))))


# Scenes like filmed ones, in several variants: what holds for one drawing may be luck.


def seen_in(scene, **light) -> list[dict]:
    from scenes import SIDE

    small = (SIDE // 2, 2, SIDE // 2, 2, 3)
    return [fix(scene(seed, **light).reshape(small).mean((1, 3))) for seed in range(1, 7)]


def test_haze_gets_contrast_and_colour_and_the_air_stays_blue():
    from scenes import day, haze

    for tones in seen_in(haze):
        assert 15 <= tones["contrast"] <= 35 and 10 <= tones["saturation"] <= 25
        assert not {"warmth", "tint"} & set(tones)
    for tones in seen_in(day):
        assert not {"contrast", "saturation", "brightness"} & set(tones), "clear as it is"
        assert abs(tones.get("warmth", 0)) <= 15 and abs(tones.get("tint", 0)) <= 15


def test_a_blue_sky_in_a_window_is_not_the_light_of_the_room():
    from scenes import sky_in_the_window

    for tones in seen_in(sky_in_the_window):
        assert abs(tones.get("warmth", 0)) <= 12 and abs(tones.get("tint", 0)) <= 12


def test_warm_walls_do_not_make_a_face_lilac():
    """The skin of all people has one hue: its blue falls by about 0.6 of what its red rises."""
    from scenes import X, Y, talk

    face = np.hypot(X - 0.48, (Y - 0.44) / 1.3) < 0.1
    for seed, tones in enumerate(seen_in(talk), 1):
        rgb = np.median(talk(seed)[face], axis=0)
        ways = [tones.get("warmth", 0) / 100, tones.get("tint", 0) / 100]
        red, blue = (
            np.log2(rgb[i] / rgb[1]) + ways[0] * color.WARM[k] + ways[1] * color.PINK[k]
            for k, i in enumerate((0, 2))
        )
        assert -blue / red > 0.5


def test_a_face_under_a_yellow_lamp_does_not_stand_in_the_way():
    from scenes import evening

    for tones in seen_in(evening):
        assert tones["warmth"] <= -20 and tones["brightness"] >= 25


def test_a_grey_day_is_made_lighter_and_gets_no_colour_of_its_own():
    from scenes import quay

    for tones in seen_in(quay):
        assert tones["brightness"] >= 25
        assert not {"warmth", "tint"} & set(tones)


def screen(paper, ink, share: float = 0.3):
    """A recording of a screen: most of it is of one colour, and lines of text stand on it."""
    from scenes import SIDE

    out = np.empty((SIDE, SIDE, 3))
    out[:] = paper
    dice = np.random.default_rng(3)
    for row in range(8, SIDE - 8, 6):
        out[row : row + 3, 6 : 6 + int(dice.uniform(0.3, 1.6) * share * SIDE)] = ink
    return out


@pytest.mark.parametrize(
    ("paper", "ink"),
    [((30, 30, 30), (200, 200, 190)), ((40, 42, 54), (120, 200, 140)), ((250,) * 3, (60, 90, 160))],
    ids=["a dark editor", "a tinted one", "a white page"],
)
def test_a_screen_is_not_a_film_and_keeps_its_colours(paper, ink):
    """A dark editor was called a dark picture, and the correction made it grey."""
    for share in (0.05, 0.3):  # a few lines, and a screen full of them
        small = screen(paper, ink, share).reshape(48, 2, 48, 2, 3).mean((1, 3))
        look = color.look_at(small)
        assert color.correction(look) == {} and color.told(look) == [], share


def test_a_person_before_a_burnt_out_wall_is_not_a_screen():
    """The wall is of one white to the last pixel, as a page is."""
    from scenes import X, Y, talk

    picture = talk() * 0.4  # too dark for all but the window
    picture[~((abs(X - 0.48) < 0.25) & (Y > 0.15))] = 255
    small = picture.reshape(48, 2, 48, 2, 3).mean((1, 3))
    look = color.look_at(small)
    assert look.people >= color.SEEN and look.flat < color.SCREEN
    empty = np.where((np.abs(small - 255) < 1).all(2, keepdims=True), 255.0, 30.0)
    assert color.look_at(empty).flat >= color.SCREEN, "without a person it is a page"


def test_a_stage_in_the_dark_stays_dark_and_blue():
    from scenes import concert

    assert seen_in(concert) == [{}] * 6


# --- the filter ---


def through(tones: dict, *pixels) -> list[tuple[int, int, int]]:
    from films import ffmpeg

    boxes = enumerate(bytes(rgb).hex() for rgb in pixels)
    shown = ",".join(f"drawbox=x={i * 8}:w=8:h=8:t=fill:c=0x{rgb}" for i, rgb in boxes)
    size = f"color=c=black:s={8 * len(pixels)}x8,format=gbrp,{shown}"
    chain = ",".join(filter(None, [size, "format=gbrp10le", color.filters(tones), "format=rgb24"]))
    raw = ffmpeg("-f", "lavfi", "-i", chain, "-frames:v", 1, "-f", "rawvideo", "-")
    return [tuple(raw[i * 24 + 12 : i * 24 + 15]) for i in range(len(pixels))]


BLACK, GREY, WHITE, RED = (0, 0, 0), (128, 128, 128), (255, 255, 255), (180, 60, 60)


@pytest.fixture
def ff():
    from films import shutil

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is not in PATH")


@pytest.mark.parametrize("value", [-100, -40, 40, 100])
@pytest.mark.parametrize("name", ["brightness", "contrast"])
def test_black_stays_black_and_white_white(ff, name, value):
    assert through({name: value}, BLACK, WHITE) == [BLACK, WHITE]


def test_every_knob_turns_the_way_it_is_called(ff):
    assert color.filters({}) == "" == color.in_film({"warmth": 0})
    r, g, b = through({"warmth": 40}, GREY)[0]
    assert r > g > b
    r, g, b = through({"warmth": -40}, GREY)[0]
    assert r < g < b
    r, g, b = through({"tint": 40}, GREY)[0]
    assert r > g < b
    r, g, b = through({"tint": -40}, GREY)[0]
    assert r < g > b
    assert through({"brightness": 40}, GREY)[0][0] > 145
    assert through({"brightness": -40}, GREY)[0][0] < 111
    dark, light = through({"contrast": 50}, (64, 64, 64), (192, 192, 192))
    assert dark[0] < 56 and light[0] > 199
    r, g, b = through({"saturation": 50}, RED)[0]
    assert r > 185 and g < 52
    r, g, b = through({"saturation": -100}, RED)[0]
    assert max(r, g, b) - min(r, g, b) <= 1


def test_warmth_does_not_make_the_picture_lighter_or_darker(ff):
    for tones in ({"warmth": 100}, {"warmth": -100}, {"tint": 100}, {"tint": -100}):
        rgb = through(tones, GREY)[0]
        assert abs(sum(a * b for a, b in zip(color.LUMA, rgb, strict=True)) - 128) <= 2


def test_a_still_of_the_studio_goes_through_the_same_filter(ff):
    Image = pytest.importorskip("PIL.Image", reason="stills are made with Pillow")
    tones = {"warmth": -40, "brightness": 25, "saturation": 10}
    assert color.from_short(color.in_short(tones)) == {**dict.fromkeys(color.TONES, 0), **tones}
    assert color.from_short(color.in_short({})) == {}
    for rgb in (BLACK, GREY, WHITE, RED):
        still = color.painted(
            Image.new("RGB", (16, 8), rgb), color.from_short(color.in_short(tones))
        )
        assert still.size == (16, 8)
        assert still.getpixel((8, 4)) == through(tones, rgb)[0]
