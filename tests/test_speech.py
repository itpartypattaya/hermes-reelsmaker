"""Turning a file into words, with the recogniser replaced and everything around it real."""

import sys
from types import SimpleNamespace

import pytest
from films import ffmpeg, film, needs_ffmpeg

pytest.importorskip("av", reason="files are read with PyAV")
np = pytest.importorskip("numpy", reason="comes with faster-whisper")
pytest.importorskip("faster_whisper", reason="the speech library is not installed")

from reelsmaker import jobs, media, speech  # noqa: E402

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
    monkeypatch.setattr(speech, "installed", lambda: pytest.fail("no speech, no model"))
    answer = jobs._prepare(empty.project, {"options": {}}, lambda **state: None)
    assert answer == {"heard": [], "files": 1}
    assert jobs.analysis(empty.project, source["id"])["words"] == 0
    assert jobs._prepare(empty.project, {"options": {}}, lambda **state: None)["files"] == 0


def test_nothing_is_downloaded_without_a_yes(monkeypatch):
    monkeypatch.setattr(speech, "installed", lambda: [])
    monkeypatch.setattr(speech, "download", lambda name: pytest.fail("downloaded unasked"))
    with pytest.raises(speech.NoModel, match=r"1\.6 GB"):
        jobs._model({}, lambda **state: None)
    monkeypatch.setattr(speech, "installed", lambda: ["small"])
    with pytest.raises(speech.NoModel, match="medium"):
        jobs._model({"model": "medium"}, lambda **state: None)
    assert jobs._model({}, lambda **state: None) == "small"


def test_a_swallowed_phrase_is_heard_again_alone(monkeypatch):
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
    words, lang = speech.hear(sound, [(0.5, 1.5), (3.0, 4.0)], "small", None)
    assert lang == "ru"
    assert " ".join(word.text for word in words) == "работаем завтра не работаем завтра"
    assert words[2].start == pytest.approx(3.1)


def test_a_file_whose_clock_starts_late_keeps_sound_and_picture_together(tmp_path):
    whole = film(tmp_path / "a.mp4", 2)
    ffmpeg("-i", whole, "-c", "copy", "-output_ts_offset", 5, tmp_path / "late.mkv")
    assert len(speech.sound_of(tmp_path / "late.mkv")) == pytest.approx(2 * speech.RATE, rel=0.05)
    assert media.probe(tmp_path / "late.mkv").frames == pytest.approx(60, abs=2)


def test_a_work_cut_off_between_the_words_and_the_transcript_listens_again(empty, tmp_path):
    source = media.take(empty.project, film(tmp_path / "a.mp4", 1))
    jobs._write(jobs._analysis_path(empty.project, source["id"]), {"words": 5, "unsure": []})
    assert [each["id"] for each in jobs.unheard(empty.project)] == ["s1"]
