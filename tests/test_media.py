"""Files of the person coming into a project."""

import hashlib
import io

import pytest
from films import ffmpeg, film, needs_ffmpeg, number, standing

pytest.importorskip("av", reason="files are read with PyAV")
Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")

from reelsmaker import media  # noqa: E402

pytestmark = needs_ffmpeg


@pytest.fixture(scope="session")
def films(tmp_path_factory):
    folder = tmp_path_factory.mktemp("films")
    film(folder / "Видео 1.mp4", 2)
    film(folder / "sixty.mp4", 2, rate=60)
    ffmpeg("-display_rotation", -90, "-i", folder / "sixty.mp4", "-c", "copy", folder / "turn.mov")
    return folder


def test_a_video_is_copied_byte_for_byte_and_the_original_is_left_alone(empty, films):
    original = films / "Видео 1.mp4"
    before = original.read_bytes()
    source = media.take(empty.project, original)
    assert original.read_bytes() == before
    assert (empty.project.folder / source["file"]).read_bytes() == before
    assert source["sha256"] == hashlib.sha256(before).hexdigest()
    assert source["frames"] == 60


def test_the_same_file_sent_twice_is_one_source(empty, films):
    first = media.take(empty.project, films / "Видео 1.mp4")
    again = media.take(empty.project, films / "Видео 1.mp4")
    assert (first["new"], again["new"]) == (True, False)
    assert first["id"] == again["id"]
    assert len(empty.reel.data["sources"]) == 1


def test_a_phone_at_60_frames_a_second_is_counted_on_the_grid(empty, films):
    assert media.take(empty.project, films / "sixty.mp4")["frames"] == 60


def test_a_turned_phone_video_is_seen_as_it_is_shown(films):
    video = media.probe(films / "turn.mov")
    assert (video.width, video.height) == (1920, 1080)
    assert media.still(films / "turn.mov", 10).size == (1920, 1080)


def test_a_still_is_turned_the_same_way_as_ffmpeg_turns_the_video(films, tmp_path):
    ffmpeg("-i", films / "turn.mov", "-frames:v", 1, tmp_path / "shown.png")
    ours = media.still(films / "turn.mov", 0).convert("L").resize((96, 54))
    theirs = Image.open(tmp_path / "shown.png").convert("L").resize((96, 54))
    apart = [abs(a - b) for a, b in zip(ours.tobytes(), theirs.tobytes(), strict=True)]
    assert max(apart) < 40


def test_a_copy_that_broke_off_is_refused_and_leaves_nothing(empty, films, tmp_path):
    """Half of an upload: the index stands at the front, so the file opens and looks whole."""
    whole = tmp_path / "whole.mp4"
    ffmpeg(
        *("-stream_loop", 4, "-i", films / "Видео 1.mp4", "-c", "copy"),
        *("-movflags", "+faststart", whole),
    )
    half = tmp_path / "half.mp4"
    half.write_bytes(whole.read_bytes()[: whole.stat().st_size // 2])
    with pytest.raises(media.BadFile, match="half.mp4"):
        media.take(empty.project, half)
    assert empty.reel.data["sources"] == []
    assert list((empty.project.folder / "sources").iterdir()) == []


def test_a_broken_off_copy_with_one_key_picture_at_the_front_is_refused(empty, tmp_path):
    """The seek for the last second lands on the only key picture, which is whole."""
    whole = film(tmp_path / "whole.mp4", 6, more=("-g", 600, "-movflags", "+faststart"))
    half = tmp_path / "half.mp4"
    half.write_bytes(whole.read_bytes()[: whole.stat().st_size // 2])
    with pytest.raises(media.BadFile, match="half.mp4"):
        media.take(empty.project, half)


def test_the_last_second_and_the_sound_have_to_be_there_too(empty, tmp_path):
    for seconds, share in ((2, 0.6), (6, 0.93)):
        whole = film(tmp_path / f"{seconds}.mp4", seconds, more=("-movflags", "+faststart"))
        part = tmp_path / f"part-{seconds}.mp4"
        part.write_bytes(whole.read_bytes()[: int(whole.stat().st_size * share)])
        with pytest.raises(media.BadFile, match=part.name):
            media.take(empty.project, part)


def test_a_silent_film_has_to_be_there_to_its_last_picture(empty, tmp_path):
    """No sound track to notice the loss, and the only key picture is the first one."""
    loud = film(tmp_path / "loud.mp4", 3, more=("-g", 600))
    whole = tmp_path / "whole.mp4"
    ffmpeg("-i", loud, "-an", "-c", "copy", "-movflags", "+faststart", whole)
    part = tmp_path / "part.mp4"
    part.write_bytes(whole.read_bytes()[: int(whole.stat().st_size * 0.95)])
    with pytest.raises(media.BadFile, match="part.mp4"):
        media.take(empty.project, part)
    assert media.take(empty.project, whole)["frames"] == 90


def test_a_screen_that_stands_still_at_the_end_is_not_a_broken_file(empty, tmp_path):
    """A recorder writes no pictures while nothing moves: here none in the last three seconds."""
    still = tmp_path / "still.mp4"
    late = "select='lt(t,3)+gte(t,5.96)',setpts='if(gte(T,5),3,T)/TB'"
    ffmpeg(
        "-f", "lavfi", "-i", "testsrc=s=320x240:r=25:d=6", "-vf", late, "-fps_mode", "vfr", still
    )
    ffmpeg("-i", still, "-f", "lavfi", "-i", "anullsrc=d=6", "-c:v", "copy", tmp_path / "s.mp4")
    assert media.take(empty.project, tmp_path / "s.mp4")["new"]


def test_half_of_a_screen_recording_is_refused(empty, tmp_path):
    """MKV keeps its length at the front and nothing else tells that the end is missing."""
    whole = tmp_path / "whole.mkv"
    ffmpeg("-i", film(tmp_path / "a.mp4", 6), "-c", "copy", whole)
    half = tmp_path / "half.mkv"
    half.write_bytes(whole.read_bytes()[: whole.stat().st_size // 2])
    with pytest.raises(media.BadFile, match="half.mkv"):
        media.take(empty.project, half)
    assert media.take(empty.project, whole)["frames"] == pytest.approx(180, abs=2)


RECORDINGS = [f"still.{kind}" for kind in ("mp4", "mkv", "webm", "avi")]
RECORDINGS += ["browser.webm", "browser.mkv"]


@pytest.mark.parametrize("name", RECORDINGS)
def test_what_is_said_over_a_standing_screen_belongs_to_the_film(empty, tmp_path, name):
    """Three seconds of pictures and eight of sound: the last picture stands there to the end."""
    path = standing(tmp_path / name)
    assert media.take(empty.project, path)["frames"] == pytest.approx(240, abs=2)
    for frame in (100, 200, 235):
        shown = media.still(path, frame).convert("L")
        assert number(shown.tobytes()) == 89
    with pytest.raises(media.BadFile, match="shorter"):
        media.still(path, 300)


def test_a_picture_from_the_standing_end_does_not_read_the_whole_film(tmp_path, monkeypatch):
    """The Studio asks for one after another, and a recording may be an hour long."""
    path = standing(tmp_path / "long.mkv")
    monkeypatch.setattr(media, "probe", lambda path: pytest.fail("that reads all of it"))
    assert number(media.still(path, 200).convert("L").tobytes()) == 89


@pytest.mark.parametrize("missing", [0.7, 0.2])
def test_a_recording_with_a_standing_end_that_broke_off_is_refused(empty, tmp_path, missing):
    """It says how long it is, and the sound ends long before: with the pictures or after them."""
    import av

    whole = standing(tmp_path / "whole.mkv")
    with av.open(str(whole)) as file:
        places = [(p.time_base * p.pts, p.pos) for p in file.demux() if p.pts is not None]
    part = tmp_path / "part.mkv"
    part.write_bytes(
        whole.read_bytes()[: next(at for time, at in places if time >= 8 * (1 - missing))]
    )
    with pytest.raises(media.BadFile, match="part.mkv"):
        media.take(empty.project, part)


def test_half_of_an_avi_is_not_a_standing_screen(tmp_path):
    """Its header still names all of the sound, and the pictures are counted by what has come."""
    whole = tmp_path / "whole.avi"
    ffmpeg("-i", film(tmp_path / "a.mp4", 6), "-c:v", "copy", "-c:a", "pcm_s16le", whole)
    half = tmp_path / "half.avi"
    half.write_bytes(whole.read_bytes()[: whole.stat().st_size * 6 // 10])
    known = media.probe(half)
    assert known.frames == known.moves < 120


def test_a_sound_that_is_a_little_longer_adds_no_frame(empty, tmp_path):
    """As in nearly every file of a phone."""
    path = standing(tmp_path / "phone.mp4", 3, 3.8)
    assert media.take(empty.project, path)["frames"] == 90


def test_a_list_of_files_in_the_clothes_of_a_video_is_refused(films, tmp_path):
    """It would lead the reader to any other file of this machine."""
    (tmp_path / "secret.mp4").write_bytes((films / "Видео 1.mp4").read_bytes())
    listing = tmp_path / "video.mp4"
    listing.write_text("ffconcat version 1.0\nfile secret.mp4\n", encoding="utf-8")
    with pytest.raises(media.BadFile, match="video.mp4"):
        media.probe(listing)


def test_a_film_of_days_in_a_small_file_is_refused(empty, films, tmp_path):
    """Two seconds of picture, and the sound begins in a hundred hours. All the silence before it
    would be read into the memory of this machine: 23 GB."""
    odd = tmp_path / "late.mp4"
    both = ["-i", films / "Видео 1.mp4", "-itsoffset", 360_000, "-i", films / "Видео 1.mp4"]
    ffmpeg(*both, "-map", "0:v", "-map", "1:a", "-c", "copy", odd)
    with pytest.raises(media.BadFile, match="late.mp4 is 100 hours long.*6 hours"):
        media.take(empty.project, odd)
    assert list((empty.project.folder / "sources").iterdir()) == []


def test_a_refusal_names_the_file_of_the_person_and_no_path_of_ours(empty, tmp_path):
    for name in ("письмо.mp3", "письмо.mp4"):
        (tmp_path / name).write_bytes(b"#EXTM3U\n#EXTINF:2.0,\nsong.mp3\n" * 40)
        with pytest.raises(media.BadFile) as refused:
            media.take(empty.project, tmp_path / name)
        said = str(refused.value)
        assert name in said
        assert "sources" not in said and ".part" not in said, said


def test_a_moment_after_the_end_is_said_in_words(films):
    with pytest.raises(media.BadFile, match="shorter"):
        media.still(films / "Видео 1.mp4", 9000)


@pytest.mark.parametrize("name", ["empty.mp4", "text.mp4", "list.m3u8", "letter.pdf"])
def test_what_is_not_a_video_is_refused_in_words(empty, tmp_path, name):
    file = tmp_path / name
    content = {"empty.mp4": b"", "text.mp4": b"#EXTM3U\nhttp://127.0.0.1/a.ts\n"}
    file.write_bytes(content.get(name, b"something else"))
    with pytest.raises(media.BadFile, match=name):
        media.take(empty.project, file)


def photo(tmp_path, name: str, image, **options):
    image.save(tmp_path / name, **options)
    return tmp_path / name


def test_a_photo_taken_sideways_stands_upright(empty, tmp_path):
    image = Image.new("RGB", (300, 400), "#305090")
    image.paste("#D03030", (0, 0, 300, 60))  # red at the top
    exif = Image.Exif()
    exif[0x0112] = 6
    lying = photo(tmp_path, "p.jpg", image.rotate(90, expand=True), exif=exif, quality=95)
    source = media.take(empty.project, lying)
    kept = Image.open(empty.project.folder / source["file"])
    assert kept.size == (300, 400)
    red, green, _ = kept.getpixel((150, 20))
    assert red > 180
    assert green < 90


def test_a_transparent_logo_gets_a_white_ground_not_a_black_one(tmp_path):
    image = Image.new("RGBA", (50, 50), (0, 0, 0, 0))
    png = media.upright(photo(tmp_path, "logo.png", image))
    assert Image.open(io.BytesIO(png)).getpixel((25, 25)) == (255, 255, 255)


def test_a_huge_photo_is_brought_down_to_what_the_reel_can_show(tmp_path):
    image = Image.new("RGB", (6000, 8000), "gray")
    png = media.upright(photo(tmp_path, "big.jpg", image))
    assert Image.open(io.BytesIO(png)).size == (2160, 2880)


def test_a_photo_beyond_all_measure_is_refused_in_plain_words(tmp_path, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1_000_000)  # Pillow refuses twice as many
    path = photo(tmp_path, "поле.jpg", Image.new("RGB", (2000, 1500)))
    with pytest.raises(media.BadFile, match="поле.jpg is too large a photo.*2 megapixels") as said:
        media.upright(path)
    assert "attack" not in str(said.value)


def test_the_sheet_shows_every_material(empty, films, tmp_path):
    media.take(empty.project, films / "Видео 1.mp4")
    media.take(empty.project, photo(tmp_path, "p.png", Image.new("RGB", (300, 200), "#20C040")))
    page = Image.open(io.BytesIO(media.sheet(empty.project, empty.reel.data["sources"])))
    assert page.width > page.height / 2
    green = page.getpixel((page.width - 12 - 135, page.height // 2))
    assert green[1] > 150 > green[0]


def test_a_file_from_the_studio_is_brought_by_the_person(empty, films):
    media.take(empty.project, films / "Видео 1.mp4", "person")
    assert empty.project.entry(empty.reel.rev)["by"] == "person"


def test_a_file_comes_in_while_the_person_edits_in_the_studio(empty, films, monkeypatch):
    """Copying takes a while. Three edits of the person land right before the file is added."""
    from reelsmaker import ops

    real, left = ops.edit, [1, 2, 3]

    def edit(project, base_rev, by, edits):
        if left:
            left.pop()
            real(
                project,
                project.load().rev,
                "person",
                [{"op": "set", "max_frames": 600 + len(left)}],
            )
        return real(project, base_rev, by, edits)

    monkeypatch.setattr(ops, "edit", edit)
    source = media.take(empty.project, films / "Видео 1.mp4")
    assert source["new"]
    assert [each["id"] for each in empty.reel.data["sources"]] == [source["id"]]
    assert empty.reel.data["max_frames"] == 600


POSTSCRIPT = b"""%!PS-Adobe-3.0 EPSF-3.0
%%BoundingBox: 0 0 40 40
%%EndComments
0 0 40 40 rectfill
showpage
%%EOF
"""


@pytest.mark.parametrize("what", ["photo", "logo"])
def test_a_program_under_the_name_of_a_picture_is_never_run(tmp_path, monkeypatch, what):
    """PostScript is a program: Pillow gives it to Ghostscript when that is on the machine."""
    from PIL import EpsImagePlugin

    from reelsmaker import brand

    given = []

    def ghostscript(*each, **more):
        given.append(each)
        raise OSError("this test has none")

    monkeypatch.setattr(EpsImagePlugin, "Ghostscript", ghostscript)
    path = tmp_path / "holiday.jpg"
    path.write_bytes(POSTSCRIPT)
    with pytest.raises((media.BadFile, brand.BadBrand), match="holiday.jpg cannot be opened"):
        media.upright(path) if what == "photo" else brand._logo(path)
    assert given == []


@pytest.mark.parametrize("kind", ["PNG", "WEBP", "GIF", "BMP", "TIFF", "AVIF", "HEIF"])
def test_a_picture_under_a_wrong_name_is_still_a_picture(tmp_path, kind):
    """Sites and messengers name anything .jpg, and an iPhone makes HEIC."""
    from reelsmaker import brand

    if kind == "HEIF":
        pytest.importorskip("pillow_heif").register_heif_opener()
    Image.init()
    if kind not in Image.SAVE:
        pytest.skip(f"this Pillow cannot write {kind}")
    path = tmp_path / "picture.jpg"
    Image.new("RGB", (30, 20), "#20C040").save(path, kind)
    for made in (media.upright(path), brand._logo(path)):
        picture = Image.open(io.BytesIO(made))
        assert (picture.format, picture.size) == ("PNG", (30, 20))
        colour = picture.convert("RGB").getpixel((15, 10))
        assert max(abs(a - b) for a, b in zip(colour, (0x20, 0xC0, 0x40), strict=True)) < 12
