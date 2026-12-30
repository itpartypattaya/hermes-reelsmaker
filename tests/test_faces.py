"""Where faces are taken to be, and what follows for the crop and the camera.

The measurement itself needs a face; here its answers are written by hand. That the model finds
what OpenCV finds was compared on real films, which stay on the machine they were filmed for.
"""

import pytest
from conftest import words

from reelsmaker import checks, faces, framing, render
from reelsmaker.project import _write


def saw(bench, source: str, looks: list, size=(1080, 1920)) -> None:
    """Write down a measurement: `looks` hold boxes in parts of the picture."""
    known = bench.reel.sources[source]
    note = {"sha256": known["sha256"], "width": size[0], "height": size[1], "step": faces.STEP}
    path = bench.project.folder / "analysis" / f"{source}-faces.json"
    path.parent.mkdir(exist_ok=True)
    _write(path, {**note, "looks": looks})


def box(middle_x: float, middle_y: float, wide=0.2, high=0.15, sure=0.95) -> list:
    return [middle_x - wide / 2, middle_y - high / 2, wide, high, sure]


def shot(bench, clip: dict, layout="full") -> dict:
    return framing.shot(bench.project, bench.reel, clip, *bench.reel.span(clip), layout)


def test_one_person_several_and_nobody(talk):
    one, two = [box(0.4, 0.3)], [box(0.3, 0.3), box(0.7, 0.3)]
    note = {"step": 8, "looks": [one] * 10 + [two] * 10 + [[]] * 10}
    assert faces.subject(note, 0, 80).people == 1
    assert faces.subject(note, 0, 80).middle == pytest.approx((0.4, 0.3))
    assert faces.subject(note, 80, 160).people == 2
    assert faces.subject(note, 80, 160).middle == pytest.approx((0.5, 0.3))
    assert faces.subject(note, 160, 240) is None
    assert faces.subject(None, 0, 80) is None


def test_a_passer_by_and_one_jerk_of_the_head_do_not_move_the_camera():
    looks = [[box(0.4, 0.3), box(0.8, 0.3, wide=0.05)]] * 30
    looks[7] = [box(0.9, 0.8)]
    who = faces.subject({"step": 8, "looks": looks}, 0, 240)
    assert who.people == 1
    assert who.middle == pytest.approx((0.4, 0.3))
    assert who.box[3] < 0.4


def test_knees_and_hands_are_not_people():
    face, knee = [200, 200, 100, 137, 0.94], [180, 420, 220, 200, 0.7]
    alone = [400, 500, 90, 60, 0.62]  # wide, and seen once
    looks = [[face, knee], [face], [face, alone], [face]]
    assert faces._without_false(looks, 360, alone=False) == [[face]] * 4
    second = [330, 230, 90, 125, 0.7]  # a real one, a little unsure, in every look
    assert faces._without_false([[face, second]] * 3, 640, alone=False) == [[face, second]] * 3


def test_a_measurement_of_another_film_is_not_used(talk):
    saw(talk, "s1", [[box(0.3, 0.3)]] * 30)
    source = talk.reel.sources["s1"]
    assert faces.known(talk.project, source)
    assert faces.known(talk.project, {**source, "sha256": "f" * 64}) is None


@pytest.mark.parametrize("face", [0.2, 0.5, 0.93])
def test_a_wide_film_is_cropped_around_the_speaker(talk, face):
    """A horizontal film on a vertical screen shows a third of its width: that with the face."""
    saw(talk, "s1", [[box(face, 0.4, wide=0.08)]] * 30, size=(1920, 1080))
    shown = shot(talk, talk.reel.data["clips"][0])
    left, _, right, _ = framing.on_screen((face - 0.04, 0.3, face + 0.04, 0.5), shown, 0)
    assert 0 <= left < right <= 1080
    if face != 0.93:  # there the film ends
        assert (left + right) / 2 == pytest.approx(540, abs=2)


def test_the_zoom_brings_the_face_to_the_middle_as_far_as_the_picture_reaches(talk):
    saw(talk, "s1", [[box(0.3, 0.55)]] * 30)
    clip = {**talk.reel.data["clips"][0], "camera": {"zoom": [1.0, 1.25], "focus": "face"}}
    shown = shot(talk, clip)
    before = framing.on_screen((0.3, 0.55, 0.3, 0.55), shown, 0)
    after = framing.on_screen((0.3, 0.55, 0.3, 0.55), shown, 236)
    assert before[:2] == pytest.approx((324, 1056), abs=1)
    assert 324 < after[0] <= 540
    assert after[1] < before[1]
    corner = framing.on_screen((0, 0, 1, 1), shown, 236)
    assert corner[0] <= 0.5 and corner[1] <= 0.5 and corner[2] >= 1079 and corner[3] >= 1919


def test_two_people_stay_in_the_picture_however_close_the_camera_was_asked_to_come(talk):
    saw(talk, "s1", [[box(0.2, 0.4), box(0.8, 0.4)]] * 30)
    clip = {**talk.reel.data["clips"][0], "camera": {"zoom": [1.0, 1.8], "focus": "face"}}
    shown = shot(talk, clip)
    for middle in (0.2, 0.8):
        seen = framing.on_screen((middle - 0.1, 0.3, middle + 0.1, 0.5), shown, 236)
        assert seen[0] >= 0 and seen[2] <= 1080


def test_of_two_who_do_not_fit_one_is_shown_whole_and_the_agent_may_choose(talk):
    """An interview filmed wide: the window shows half of it, and a half of each is nobody."""
    left, right = box(0.25, 0.4, 0.08, 0.2), box(0.75, 0.4, 0.1, 0.25)
    looks = [[left, right], [right], [left, right], [left]] * 8  # now and then one is not found
    saw(talk, "s1", looks, size=(1920, 1080))
    clip = talk.reel.data["clips"][0]

    def middle(focus: str) -> float:
        given = {**clip, "camera": {"zoom": [1, 1], "focus": focus}}
        shown = shot(talk, given, "framed")
        at = {"left": 0.25, "right": 0.75}[shown["only"]]
        return framing.on_screen((at, 0.4, at, 0.4), shown, 0)[0]

    assert shot(talk, clip, "framed")["only"] == "right", "the larger one"
    for focus in ("face", "left", "right"):
        assert middle(focus) == pytest.approx(540, abs=3), focus
    offered = framing.offer(talk.project, talk.reel, "framed")
    assert offered[0]["camera"]["focus"] == "right"


def test_without_a_measurement_everything_stays_in_the_middle(talk):
    clip = {**talk.reel.data["clips"][0], "camera": {"zoom": [1.0, 1.2], "focus": "face"}}
    shown = shot(talk, clip)
    assert (shown["aim"], shown["camera"]["focus"], shown["who"]) == ([0.5, 0.5], [0.5, 0.5], None)


# --- texts keep clear of the face ---


def stage(bench) -> dict:
    return render.stage_of(bench.project, bench.reel)


def hook(at="start", **props) -> dict:
    return {"op": "add_scene", "type": "hook", "at": at, "props": {"text": "Три ошибки", **props}}


@pytest.mark.parametrize(("face", "above"), [(0.5, True), (0.18, False)])
def test_a_hook_gets_the_room_that_the_face_leaves(talk, face, above):
    saw(talk, "s1", [[box(0.5, face)]] * 30)
    talk.edit(hook())
    top, bottom = stage(talk)["scenes"][0]["zones"][0]
    if above:
        assert (top, bottom) == (250, round((face - 0.075) * 1920) - 60)
    else:
        assert (top, bottom) == (round((face + 0.075) * 1920) + 60, 1500)


def test_the_person_may_send_the_hook_down(talk):
    saw(talk, "s1", [[box(0.5, 0.4)]] * 30)
    talk.edit(hook(place="bottom"))
    assert stage(talk)["scenes"][0]["zones"][0][0] > 0.475 * 1920


@pytest.mark.parametrize(
    ("face", "place", "zone"),
    [
        ((300, 900), "top", [250, 875]),  # no room above: the upper half, over the face
        ((300, 900), "bottom", [960, 1500]),  # under the face and not on its chin
        ((800, 1100), "top", [250, 740]),
        ((800, 1100), "bottom", [1160, 1500]),
        ((900, 1450), "bottom", [875, 1500]),  # no room below: the lower half
    ],
)
def test_a_place_that_was_asked_for_is_the_place(talk, face, place, zone):
    """One zone and no other: with two the page could take the other side again."""
    top, bottom = face
    middle, high = (top + bottom) / 2 / 1920, (bottom - top) / 1920
    saw(talk, "s1", [[box(0.5, middle, high=high)]] * 38)
    talk.edit(hook(place=place))
    assert stage(talk)["scenes"][0]["zones"] == [zone]


def test_a_title_put_over_a_face_is_named(talk):
    saw(talk, "s1", [[box(0.5, 0.3125, high=0.3125)]] * 38)
    talk.edit(hook(place="top"))
    drawn = {"id": "g1", "kind": "hook", "from": 0, "to": 75, "box": [60, 330, 900, 600]}
    drawn |= {"text": "Три ошибки", "color": "#000000", "under": "#FFFFFF", "size": 90}
    found = checks.drawn(talk.project, talk.reel, [drawn])
    assert "on_face" in {each["code"] for each in found}


def test_the_captions_go_down_under_a_low_chin(talk):
    assert stage(talk)["captions"]["top"] == 1290
    saw(talk, "s1", [[box(0.5, 0.62)]] * 30)
    assert stage(talk)["captions"]["top"] == round((0.62 + 0.075) * 1920 + 30)
    saw(talk, "s1", [[box(0.5, 0.8)]] * 30)
    assert stage(talk)["captions"]["top"] == 1390, "lower there is the interface of the app"


def test_an_insert_hides_the_face_under_it(talk):
    saw(talk, "s1", [[box(0.5, 0.3)]] * 30)
    saw(talk, "s3", [[]])
    talk.edit({"op": "add_insert", "src": "s3", "in": 0, "out": 90, "at": words("c1", 1, 3)})
    seen = framing.Faces(talk.project, talk.reel, "full")
    assert seen.at(10) == []
    assert len(seen.at(60)) == 1


def test_the_offered_cameras_change_the_size_from_clip_to_clip(talk):
    assert framing.offer(talk.project, talk.reel, "full") == []
    saw(talk, "s1", [[box(0.5, 0.3)]] * 30)
    talk.edit({"op": "cut", "clip": "c1", "from": "w8", "to": "w9"})
    offered = framing.offer(talk.project, talk.reel, "full")
    assert [edit["clip"] for edit in offered] == ["c1", "c3"]
    assert offered[0]["camera"]["zoom"][1] != offered[1]["camera"]["zoom"][0]
    talk.edit(*offered)
    assert framing.offer(talk.project, talk.reel, "full") == [], "what the person has is left alone"


def test_the_model_is_not_fetched_by_itself(talk, monkeypatch, tmp_path):
    monkeypatch.setenv("REELSMAKER_FACE_MODEL", str(tmp_path / "none.onnx"))
    monkeypatch.setattr(faces.urllib.request, "urlopen", lambda *a, **k: pytest.fail("network"))
    with pytest.raises(faces.NoFaceModel):
        faces.Finder(faces.model_path(talk.project))
    monkeypatch.delenv("REELSMAKER_FACE_MODEL")
    assert faces.model_path(talk.project).parent.parent == talk.project.folder.parent.parent


def test_a_damaged_model_is_not_kept(tmp_path, monkeypatch):
    import io

    monkeypatch.setattr(faces.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"<html>"))
    with pytest.raises(faces.NoFaceModel, match="damaged"):
        faces.download(tmp_path / "models" / faces.MODEL)
    assert list((tmp_path / "models").iterdir()) == []


def test_the_cover_takes_a_large_face_between_two_words(talk):
    """A mouth in the middle of a word is no picture for a cover."""
    small, large = [box(0.5, 0.3, wide=0.2)], [box(0.5, 0.3, wide=0.3)]
    looks = [small] * 30
    looks[3] = large  # frame 24: the largest face, in the middle of a word
    saw(talk, "s1", looks)
    clip, frame = render.cover_moment(talk.project, talk.reel)
    assert clip["id"] == "c1"
    begins = [word.shown[0] for word in talk.reel.words_of(clip).words]
    ends = [word.shown[1] for word in talk.reel.words_of(clip).words]
    assert frame != 24
    assert not any(a <= frame < b for a, b in zip(begins, ends, strict=True))
    talk.edit({"op": "set", "cover": {"at": {"clip": "c1", "frame": 24}}})
    assert render.cover_moment(talk.project, talk.reel)[1] == 24


def test_without_faces_the_cover_is_still_a_frame_of_the_reel(talk):
    clip, frame = render.cover_moment(talk.project, talk.reel)
    first, last = talk.reel.span(clip)
    assert first <= frame < last


@pytest.mark.parametrize("side", ["left", "right"])
def test_the_cover_shows_the_one_the_reel_shows(talk, side):
    """In a look where the other one alone was found, the cover once took the other one."""
    two = [box(0.25, 0.3, wide=0.1, high=0.2), box(0.8, 0.3, wide=0.12, high=0.22)]
    looks = [two] * 30
    looks[2], looks[9] = [two[0]], [two[1]]
    saw(talk, "s1", looks, size=(1920, 1080))
    talk.edit({"op": "look", "clip": "c1", "camera": {"zoom": [1, 1.1], "focus": side}})
    talk.edit({"op": "set", "cover": {"text": "Чай"}})
    look = render.Look(talk.project, None)
    clip, frame = render.cover_moment(talk.project, talk.reel)
    made = render._cover(talk.project, talk.reel, look, [{"id": "c1"}])
    his = two[0 if side == "left" else 1]
    assert his in looks[frame // faces.STEP]
    left, _, right, _ = made["faces"][0]
    assert 0.35 * 1080 < (left + right) / 2 < 0.65 * 1080, "in the middle of the cover"
