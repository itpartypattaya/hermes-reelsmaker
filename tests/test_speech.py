"""Turning a file into words, with the recogniser replaced and everything around it real."""

import sys
import time
from types import SimpleNamespace

import pytest
from films import ffmpeg, film, needs_ffmpeg, standing

pytest.importorskip("av", reason="files are read with PyAV")
np = pytest.importorskip("numpy", reason="comes with faster-whisper")
pytest.importorskip("faster_whisper", reason="the speech library is not installed")

from reelsmaker import jobs, media, speech  # noqa: E402
from reelsmaker.project import ProjectError  # noqa: E402

pytestmark = needs_ffmpeg


def test_the_sound_is_read_on_the_clock_of_the_picture(tmp_path):
    """A phone starts the sound 0.2 s after the picture; the beep still belongs to frame 30."""
    sound = speech.sound_of(film(tmp_path / "phone.mp4", 2, late=0.2))
    level = np.abs(sound[: len(sound) // 160 * 160]).reshape(-1, 160).max(axis=1)
    begins = int(np.argmax(level > 0.4 * level.max())) / 100
    assert begins == pytest.approx(1.0, abs=0.03)


def test_a_file_without_sound_is_noted_once_and_needs_no_model(empty, tmp_path, monkeypatch):
    film(tmp_path / "a.mp4", 1)
    ffmpeg("-i", tmp_path / "a.mp4", "-an", "-c", "copy", tmp_path / "mute.mp4")
    source = media.take(empty.project, tmp_path / "mute.mp4")
    monkeypatch.setattr(speech, "installed", lambda home: pytest.fail("no speech, no model"))
    answer = jobs._prepare(empty.project, {"options": {}}, lambda **state: None)
    assert (answer["heard"], answer["files"]) == ([], 1)
    assert jobs.analysis(empty.project, source["id"])["words"] == 0
    assert jobs._prepare(empty.project, {"options": {}}, lambda **state: None)["files"] == 0


@pytest.mark.parametrize(
    ("free", "options", "takes"),
    [
        (4000, {}, "medium"),
        (1500, {}, None),
        (1500, {"model": "medium"}, None),  # named, but nobody has said that memory is short
        (1500, {"model": "small"}, "small"),
        (1500, {"anyway": True}, "medium"),
        (500, {"model": "small"}, None),
    ],
)
def test_a_model_that_does_not_fit_into_memory_is_a_question(
    monkeypatch, tmp_path, free, options, takes
):
    """With `medium` and a browser open an 8 GB machine lost a tab. Nothing is chosen silently."""
    monkeypatch.setattr(speech, "installed", lambda home: ["medium", "small"])
    monkeypatch.setattr(jobs, "_free_memory", lambda: free)
    given = (options, "de", [], tmp_path, lambda **state: None)
    if takes:
        assert jobs._model(*given) == (takes, "de")
        return
    with pytest.raises(speech.LittleMemory) as said:
        jobs._model(*given)
    assert "tinyasr" not in str(said.value), "it does not know this language"
    assert f"{free} MB" in str(said.value) and "close other programs" in str(said.value)
    if options.get("model") != "small":
        assert "model=small: it is here" in str(said.value)


def test_free_memory_is_a_real_number():
    assert 50 < jobs._free_memory() < 4_000_000


def test_a_named_whisper_that_does_not_fit_gives_way_to_tinyasr_in_russian(monkeypatch, tmp_path):
    monkeypatch.setattr(speech, "installed", lambda home: ["tinyasr", "medium"])
    monkeypatch.setattr(jobs, "_free_memory", lambda: 500)
    with pytest.raises(speech.LittleMemory, match="model=tinyasr"):
        jobs._model({"model": "medium"}, "ru", [], tmp_path, lambda **state: None)


def test_nothing_is_downloaded_without_a_yes(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "_free_memory", lambda: 8000)
    monkeypatch.setattr(speech, "installed", lambda home: [])
    monkeypatch.setattr(speech, "download", lambda *given: pytest.fail("downloaded unasked"))
    given = ("de", [], tmp_path, lambda **state: None)
    with pytest.raises(speech.NoModel, match=r"1\.6 GB"):
        jobs._model({}, *given)
    monkeypatch.setattr(speech, "installed", lambda home: ["small"])
    with pytest.raises(speech.NoModel, match="medium"):
        jobs._model({"model": "medium"}, *given)
    assert jobs._model({}, *given) == ("small", "de")


def test_a_swallowed_phrase_is_heard_again_alone(monkeypatch, tmp_path):
    """The first hearing gives one of two similar phrases, the second one is found in its place."""

    def word(text, start, end):
        return SimpleNamespace(word=f" {text}", start=start, end=end, probability=0.9)

    class Model:
        def __init__(self, *args, **options):
            pass

        def transcribe(self, piece, **options):
            info = SimpleNamespace(language="ru")
            if len(piece) > 3 * speech.RATE:
                words = [word("работаем", 0.5, 1.0), word("завтра", 1.0, 1.5)]
            else:  # the end of the phrase before gets into the piece as well
                words = [word("ой", 0.0, 0.1), word("не", 0.3, 0.4)]
                words += [word("работаем", 0.4, 0.8), word("завтра", 0.8, 1.2)]
            return [SimpleNamespace(words=words, end=1.5)], info

    monkeypatch.setattr(sys.modules["faster_whisper"], "WhisperModel", Model)
    sound = np.zeros(5 * speech.RATE, np.float32)
    words, lang = speech.hear(sound, [(0.5, 1.5), (3.0, 4.0)], "small", None, tmp_path)
    assert lang == "ru"
    assert " ".join(word.text for word in words) == "работаем завтра не работаем завтра"
    assert words[2].start == pytest.approx(3.1)


def test_a_word_whisper_gives_in_two_pieces_is_one_word(monkeypatch):
    pieces = [(" где", 0.9), ("-то", 0.5), (" там", 0.9), (" -", 0.9), (" 5", 0.9), ("-10", 0.8)]
    said = [
        SimpleNamespace(word=text, start=i / 2, end=i / 2 + 0.4, probability=sure)
        for i, (text, sure) in enumerate(pieces)
    ]

    class Model:
        def __init__(self, *args, **options):
            pass

        def transcribe(self, piece, **options):
            return [SimpleNamespace(words=said, end=3.0)], SimpleNamespace(language="ru")

    monkeypatch.setattr(sys.modules["faster_whisper"], "WhisperModel", Model)
    listen = speech._whisper("small")
    words, _ = listen(np.zeros(3 * speech.RATE, np.float32), "ru", lambda share: None)
    assert words == [
        speech.Heard("где-то", 0.0, 0.9, 0.5),
        speech.Heard("там", 1.0, 1.4, 0.9),
        speech.Heard("-", 1.5, 1.9, 0.9),
        speech.Heard("5-10", 2.0, 2.9, 0.8),
    ]


def test_a_file_whose_clock_starts_late_keeps_sound_and_picture_together(tmp_path):
    whole = film(tmp_path / "a.mp4", 2)
    ffmpeg("-i", whole, "-c", "copy", "-output_ts_offset", 5, tmp_path / "late.mkv")
    assert len(speech.sound_of(tmp_path / "late.mkv")) == pytest.approx(2 * speech.RATE, rel=0.05)
    assert media.probe(tmp_path / "late.mkv").frames == pytest.approx(60, abs=2)


def test_a_work_cut_off_between_the_words_and_the_transcript_listens_again(empty, tmp_path):
    source = media.take(empty.project, film(tmp_path / "a.mp4", 1))
    note = {"sha256": source["sha256"], "words": 5, "speech": [[0, 1]]}
    jobs._write(jobs._analysis_path(empty.project, source["id"]), note)
    assert [each["id"] for each in jobs.unheard(empty.project)] == ["s1"]


def test_a_word_the_detector_did_not_hear_is_not_cut_as_a_pause(empty):
    """Quiet "no" between two loud words: the recogniser has it, the detector has not."""
    heard = [
        speech.Heard("да", 0, 1, 1),
        speech.Heard("нет", 1.65, 1.85, 1),
        speech.Heard("спасибо", 3, 4, 1),
    ]
    level = speech.loudness(np.full(5 * speech.RATE, 1e-4, np.float32))
    cuts = speech.edges(heard, [(0, 1), (3, 4)], level, 150)
    assert cuts[1][0] <= 1.65 * 30
    assert cuts[1][1] >= 1.85 * 30


def test_a_second_hearing_that_says_something_else_is_doubted(monkeypatch, tmp_path):
    def word(text, start, end):
        return SimpleNamespace(word=text, start=start, end=end, probability=0.99)

    class Model:
        def __init__(self, *args, **options):
            pass

        def transcribe(self, piece, **options):
            whole = len(piece) > 3 * speech.RATE
            words = [word("расскажу", 0.5, 1.5), word("нет", 3.1, 3.4)]
            if not whole:
                words = [word("возвращаем", 0.4, 1.1)]
            return [SimpleNamespace(words=words, end=1.5)], SimpleNamespace(language="ru")

    monkeypatch.setattr(sys.modules["faster_whisper"], "WhisperModel", Model)
    sound = np.zeros(5 * speech.RATE, np.float32)
    words, _ = speech.hear(sound, [(0.5, 1.5), (3.0, 4.0)], "small", None, tmp_path)
    (changed,) = [word for word in words if word.start > 2]
    assert changed.text == "возвращаем"
    assert changed.sure < speech.DOUBT


def test_a_short_sound_at_the_edge_that_nobody_understood_is_named():
    words = [speech.Heard("привет", 1, 2, 1)]
    assert speech.unowned([(0.2, 0.4), (1, 2)], words) == [(0.2, 0.4)]


def test_words_over_a_standing_screen_come_into_the_reel(empty, tmp_path, monkeypatch):
    """The pictures of the recording end at 3 s, its sound at 8 s."""
    source = media.take(empty.project, standing(tmp_path / "screen.mp4"))
    said = [speech.Heard("вот", 1, 1.5, 1), speech.Heard("итог", 6, 6.5, 1)]
    heard = {}

    def hear(sound, *others):
        heard["seconds"] = len(sound) / speech.RATE
        return said, "ru"

    monkeypatch.setattr(speech, "stretches", lambda sound: [(1, 1.5), (6, 6.5)])
    monkeypatch.setattr(speech, "installed", lambda home: ["tinyasr"])
    monkeypatch.setattr(speech, "language_of", lambda sound, home: "ru")
    monkeypatch.setattr(speech, "hear", hear)
    monkeypatch.setattr(jobs, "_free_memory", lambda: 8000)
    jobs._prepare(empty.project, {"options": {}}, lambda **state: None)
    assert heard["seconds"] == pytest.approx(8, abs=0.1)
    empty.edit({"op": "add_clip", "src": source["id"], "from": "w2", "to": "w2", "after": "end"})
    first, last = empty.reel.span(empty.reel.data["clips"][0])
    assert first <= 180, "the whole word is there"
    assert last >= 195


def test_speech_without_a_single_word_is_not_called_silence(empty, tmp_path, monkeypatch):
    source = media.take(empty.project, film(tmp_path / "a.mp4", 1))
    monkeypatch.setattr(speech, "stretches", lambda sound: [(0.1, 0.9)])
    monkeypatch.setattr(speech, "installed", lambda home: ["tinyasr"])
    monkeypatch.setattr(speech, "language_of", lambda sound, home: "en")
    monkeypatch.setattr(speech, "hear", lambda *arguments: ([], "ru"))
    monkeypatch.setattr(jobs, "_free_memory", lambda: 8000)
    jobs._prepare(empty.project, {"options": {}}, lambda **state: None)
    known = jobs.analysis(empty.project, source["id"])
    assert known["words"] == 0
    assert known["unheard"] == [[0.1, 0.9]]
    # Not again by itself, but again when the person names the language or a model.
    assert jobs.unheard(empty.project) == []
    assert jobs.unheard(empty.project, again=True) != []


def test_a_model_without_its_tokenizer_does_not_count(tmp_path, monkeypatch):
    """The library would fetch the tokenizer from the network by itself."""
    monkeypatch.setattr("faster_whisper.utils.download_model", lambda *a, **o: str(tmp_path))
    assert speech.installed(tmp_path) == []
    (tmp_path / "tokenizer.json").touch()
    assert speech.installed(tmp_path) == list(speech.WHISPER)


SLOWLY = """
import os, time
def download_model(name, **more):
    if name == "small":
        raise OSError("the disk is full")
    for _ in range(60):
        with open(os.environ["BLOBS"] + "/model.incomplete", "ab") as file:
            file.write(bytes(100_000))
        time.sleep(0.1)
"""


@pytest.fixture
def hub(tmp_path, monkeypatch):
    """The library that brings Whisper, in its place a slow one: 1 MB a second, for six seconds."""
    utils = pytest.importorskip("faster_whisper.utils")
    blobs, fake = tmp_path / "blobs", tmp_path / "path" / "faster_whisper"
    blobs.mkdir()
    fake.mkdir(parents=True)
    (fake / "__init__.py").touch()
    (fake / "utils.py").write_text(SLOWLY, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(fake.parent))
    monkeypatch.setenv("BLOBS", str(blobs))
    monkeypatch.setattr(speech, "_place", lambda name: blobs, raising=False)
    here: dict = {}
    exec(SLOWLY, here)
    monkeypatch.setattr(utils, "download_model", here["download_model"])
    return blobs


def test_a_large_model_shows_how_far_it_is_and_can_be_stopped(hub, tmp_path):
    """1.6 GB over half an hour: "Stop" did nothing, and the line stood at 0 %."""
    seen = []

    def tick(have: int) -> None:
        seen.append(have)
        if have > 300_000:
            raise jobs.Stopped

    with pytest.raises(jobs.Stopped):
        speech.download("large-v3-turbo", tmp_path, tick)
    assert seen == sorted(seen) and seen[0] < 300_000
    came = (hub / "model.incomplete").stat().st_size
    time.sleep(0.5)
    assert (hub / "model.incomplete").stat().st_size == came, "it is stopped, what has come stays"


def test_a_large_model_that_did_not_come_is_told_in_words(hub, tmp_path):
    with pytest.raises(ProjectError, match="small did not come: .*the disk is full"):
        speech.download("small", tmp_path)


def test_the_silence_before_a_late_sound_has_an_end(tmp_path, monkeypatch):
    """A file says what it likes of its length, and the whole sound stands in the memory."""
    late = tmp_path / "late.mkv"
    sound = ["-itsoffset", 30, "-f", "lavfi", "-i", "sine=d=2"]
    ffmpeg("-f", "lavfi", "-i", "color=s=64x64:r=30:d=2", *sound, late)
    assert len(speech.sound_of(late)) / speech.RATE > 31
    monkeypatch.setattr(speech, "LONGEST", 5, raising=False)
    assert len(speech.sound_of(late)) / speech.RATE <= 5
