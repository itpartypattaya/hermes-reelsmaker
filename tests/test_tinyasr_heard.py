"""TinyASR itself, on phrases that the voice of this system reads aloud.

Its files are not in the repository. Bring them once, 40 MB, and name the folder:

    python -c "from pathlib import Path; from reelsmaker import tinyasr; tinyasr.download(Path('data'))"
    REELSMAKER_DATA=data python -m pytest tests/test_tinyasr_heard.py
"""  # noqa: E501

import os
import shutil
import sys
from pathlib import Path

import pytest
from films import ffmpeg, needs_ffmpeg

pytest.importorskip("av", reason="files are read with PyAV")
pytest.importorskip("numpy", reason="comes with faster-whisper")
pytest.importorskip("faster_whisper", reason="the speech library is not installed")
pytest.importorskip("wasmtime", reason="it is what TinyASR runs in")

from reelsmaker import cutting, jobs, media, speech, tinyasr  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from make_sample import speak  # noqa: E402

DATA = Path(os.environ.get("REELSMAKER_DATA", ""))
pytestmark = [
    needs_ffmpeg,
    pytest.mark.skipif(
        "REELSMAKER_DATA" not in os.environ or not tinyasr.installed(DATA),
        reason="REELSMAKER_DATA names no folder with the files of TinyASR",
    ),
]
PAUSE = 900  # ms before each phrase
SAID = {
    "en": [
        "We are open on Monday.",
        "We are not open on Monday.",
        "The coffee is free today for everybody who comes to our shop near the old bridge.",
    ],
    "ru": [
        "Мы открыты в понедельник.",
        "Мы не открыты в понедельник.",
        "Кофе сегодня бесплатный для всех, кто придёт в нашу кофейню у старого моста.",
    ],
}


@pytest.fixture
def filmed(empty, tmp_path, monkeypatch):
    """A project beside the files of TinyASR, on a machine that has no Whisper."""
    home = empty.project.folder.parent.parent
    shutil.copytree(tinyasr.folder(DATA), tinyasr.folder(home))
    monkeypatch.setattr("faster_whisper.utils.download_model", lambda *a, **o: str(tmp_path))

    def film(lang: str) -> dict:
        given: list = []
        for number, phrase in enumerate(SAID[lang]):
            try:
                speak(phrase, lang, tmp_path / f"{number}.wav")
            except SystemExit as error:
                pytest.skip(f"no voice for {lang}: {error}")
            given += ["-i", tmp_path / f"{number}.wav"]
        # The voice adds silence of its own at both ends: off with it, so that the pauses are known.
        bare = "silenceremove=start_periods=1:start_threshold=-50dB,areverse"
        ready = f"aresample=48000,{bare},{bare},adelay={PAUSE}:all=1"
        each = "".join(f"[{i}:a]{ready}[a{i}];" for i in range(3))
        sound = f"{each}[a0][a1][a2]concat=n=3:v=0:a=1,apad=pad_dur=0.8[a]"
        picture = ["-f", "lavfi", "-i", "color=c=gray:s=180x320:r=30"]
        joined = ["-filter_complex", sound, "-map", "3:v", "-map", "[a]", "-shortest"]
        ffmpeg(*given, *picture, *joined, "-c:v", "libx264", tmp_path / f"{lang}.mp4")
        return media.take(empty.project, tmp_path / f"{lang}.mp4")

    empty.project_film = film
    empty.edit({"op": "set", "lang": None})
    return empty


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_from_a_film_to_words_and_a_cut_without_whisper(filmed, lang):
    source = filmed.project_film(lang)
    shares = []
    done = jobs._prepare(
        filmed.project, {"options": {}}, lambda **state: shares.append(state.get("percent", 0))
    )
    assert done["heard"] == [source["id"]]
    known = jobs.analysis(filmed.project, source["id"])
    assert (known["model"], known["lang"], known["checked_by"]) == ("tinyasr", lang, None)
    assert filmed.reel.data["lang"] == lang
    assert any(0 < share < 100 for share in shares), "it shows how far it is"

    words = filmed.project.transcript(filmed.reel.sources[source["id"]]["transcript"])
    said = " ".join(word.text for word in words.words)
    denial = {"en": "not open", "ru": "не открыты"}[lang]
    day = {"en": "Monday", "ru": "понедельник"}[lang]
    assert said.count(denial) == 1 and said.count(day) == 2, "the similar phrase is not swallowed"
    first, second = {"en": (5, 11), "ru": (4, 9)}[lang]
    assert cutting.phrases(words)[:2] == [(0, first), (first, second)], "each can be cut alone"
    offer = cutting.offer(source["id"], words, lang)
    filmed.edit(*offer["edits"])
    assert filmed.reel.length > 60


def test_a_place_between_phrases_is_cut_by_the_sound(filmed):
    filmed.project_film("en")
    jobs._prepare(filmed.project, {"options": {}}, lambda **state: None)
    words = filmed.project.transcript(filmed.reel.sources["s1"]["transcript"])
    (_, end), (begin, _) = cutting.phrases(words)[:2]
    silence = words.words[begin].first - words.words[end - 1].last
    # A little air stays around the words, and not a frame more than the silence is ever cut.
    assert 15 <= silence <= PAUSE * 30 / 1000 + 1


def test_a_quicker_hearing_keeps_the_clock_of_the_film(filmed, tmp_path):
    filmed.project_film("en")
    sound = speech.sound_of(tmp_path / "en.mp4")
    ears = tinyasr.recogniser(DATA)
    plain, quick = (
        ears.words(sound, "en", tinyasr.QUICK, lambda share: None, tempo=tempo)
        for tempo in (1.0, speech.TEMPO)
    )
    assert plain[-1][2] > 8, "late enough for a wrong clock to be seen"
    assert quick[-1][2] == pytest.approx(plain[-1][2], abs=0.25)


def test_the_language_is_told_by_the_sound(tmp_path):
    for lang, phrases in SAID.items():
        try:
            speak(" ".join(phrases), lang, tmp_path / f"{lang}.wav")
        except SystemExit as error:
            pytest.skip(f"no voice for {lang}: {error}")
        assert speech.language_of(speech.sound_of(tmp_path / f"{lang}.wav"), DATA) == lang
    import numpy as np

    assert speech.language_of(np.zeros(3 * speech.RATE, np.float32), DATA) == ""
