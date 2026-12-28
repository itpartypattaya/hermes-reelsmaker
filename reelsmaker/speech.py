"""What is said in a video, and where exactly each word can be cut out of it.

Two different questions with two different answers. The words come from Whisper. The edges do not:
Whisper is off by 0.1 to 0.5 seconds at the ends of phrases, so they come from the sound itself,
from the speech detector (Silero, it ships inside faster-whisper) and the loudness around it.

Whisper also swallows a phrase that repeats the one before it. Places that sound but have hardly
any letters are heard a second time, each alone.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from statistics import median
from typing import Any, NamedTuple

from .project import FPS, ProjectError

RATE = 16000
HOP = 160  # samples in a 10 ms window of loudness
# From the best to the least: what each one costs to download, in megabytes.
MODELS = {"large-v3-turbo": 1620, "medium": 1530, "small": 480}
# "small" loses one similar phrase in three: it works only together with the second hearing.
# Memory a model takes while it listens, MB, measured; without it the whole machine starts to swap.
TAKES = {"large-v3-turbo": 2600, "medium": 2900, "small": 1000}
DOUBT = 0.6  # words less certain than this are shown to the person


class LittleMemory(ProjectError):
    """The machine has less free memory than the model takes. The person chooses what to do."""

    code = "little_memory"


class NoModel(ProjectError):
    """No speech model on this machine; downloading one needs the person's yes."""

    code = "no_model"


class NoSound(ProjectError):
    code = "no_sound"


class Heard(NamedTuple):
    text: str
    start: float
    end: float
    sure: float


def installed() -> list[str]:
    """The models that are already on this machine, the best first."""
    from faster_whisper.utils import download_model

    # Without its tokenizer the library would fetch one from the network by itself.
    found = []
    for name in MODELS:
        try:
            folder = download_model(name, local_files_only=True)
            if (Path(folder) / "tokenizer.json").exists():
                found.append(name)
        except Exception:  # not there: each version of the hub library says it by its own error
            continue
    return found


def download(name: str) -> None:
    from faster_whisper.utils import download_model

    download_model(name)


def sound_of(path: Path) -> Any:
    """Mono 16 kHz samples on the clock of the picture: a phone may start the sound later."""
    import numpy as np

    command = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error"]
    command += ["-protocol_whitelist", "file,pipe", "-i", str(path), "-map", "0:a:0"]
    command += ["-af", f"aresample={RATE}:async=1:first_pts=0", "-ac", "1", "-f", "f32le", "-"]
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=1800)
    if done.returncode:
        reason = done.stderr.decode("utf-8", "replace").strip()[-300:]
        raise NoSound(f"The sound of {path.name} cannot be read: {reason}")
    return np.frombuffer(done.stdout, "<f4")


def stretches(sound: Any) -> list[tuple[float, float]]:
    """Where somebody speaks, in seconds."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(
        threshold=0.5, min_silence_duration_ms=250, speech_pad_ms=0, min_speech_duration_ms=100
    )
    found = get_speech_timestamps(sound, options)
    return [(part["start"] / RATE, part["end"] / RATE) for part in found]


def hear(
    sound: Any,
    speech: list[tuple[float, float]],
    model_name: str,
    language: str | None,
    progress: Callable[[float], None] = lambda share: None,
) -> tuple[list[Heard], str]:
    """The words in order and the language they are in."""
    from faster_whisper import WhisperModel

    model = WhisperModel(model_name, device="cpu", compute_type="int8", local_files_only=True)
    length = len(sound) / RATE

    def listen(piece: Any, shift: float, language: str | None, whole: bool) -> tuple[list, str]:
        segments, info = model.transcribe(
            piece, language=language, word_timestamps=True, beam_size=5
        )
        words = []
        for segment in segments:
            for word in segment.words or []:
                text = word.word.strip()
                if text:
                    start = max(0.0, word.start + shift)
                    end = max(start, word.end + shift)
                    words.append(Heard(text, start, end, word.probability))
            if whole:
                progress(min(0.9, 0.9 * segment.end / length))
        return words, info.language

    words, language = listen(sound, 0.0, language, True)
    for start, end in missed(speech, words):
        first = max(0.0, start - 0.2)
        again, _ = listen(
            sound[int(first * RATE) : int((end + 0.3) * RATE)], first, language, False
        )
        # The piece was taken a little wider: what belongs to the neighbours is known already.
        again = [word for word in again if _inside(word, start, end)]
        before = [word for word in words if _inside(word, start, end)]
        progress(0.95)
        if _letters(again) > _letters(before):
            if not _said(before) <= _said(again):  # it says something else: the person decides
                again = [word._replace(sure=min(word.sure, DOUBT / 2)) for word in again]
            words = [word for word in words if word not in before] + again
    progress(1.0)
    return sorted(words, key=lambda word: (word.start, word.end)), language


def _letters(words: list[Heard]) -> int:
    return sum(char.isalnum() for word in words for char in word.text)


def _said(words: list[Heard]) -> set[str]:
    return {"".join(char for char in word.text.lower() if char.isalnum()) for word in words}


def _inside(word: Heard, start: float, end: float) -> bool:
    return start <= (word.start + word.end) / 2 <= end


def missed(speech: list[tuple[float, float]], words: list[Heard]) -> list[tuple[float, float]]:
    """Stretches of speech that have no words, or far fewer letters than usual for this voice."""
    rows = []
    for start, end in speech:
        said = _letters([word for word in words if _inside(word, start, end)])
        rows.append((start, end, said / (end - start)))
    spoken = [rate for start, end, rate in rows if rate and end - start >= 0.8]
    usual = median(spoken) if spoken else 0
    return [
        (start, end)
        for start, end, rate in rows
        if end - start >= 0.3 and (not rate or (end - start >= 0.8 and rate < 0.55 * usual))
    ]


def unowned(speech: list[tuple[float, float]], words: list[Heard]) -> list[tuple[float, float]]:
    """All that sounds like speech and has no words or too few: what the person has to hear about.
    Shorter places than `missed` would listen to again."""
    empty = [
        (start, end)
        for start, end in speech
        if not any(_inside(word, start, end) for word in words)
    ]
    return sorted({*missed(speech, words), *empty})


# --- edges by the sound -----------------------------------------------------------------------


def loudness(sound: Any) -> Any:
    """Level of every 10 ms in dB, with the rumble taken down and the consonants up."""
    import numpy as np

    crisp = np.append(sound[:1], sound[1:] - 0.95 * sound[:-1])
    windows = crisp[: len(crisp) // HOP * HOP].reshape(-1, HOP)
    return 10 * np.log10((windows**2).mean(1) + 1e-12)


def widened(speech: list[tuple[float, float]], level: Any) -> list[tuple[float, float]]:
    """The same stretches with the quiet ends of words the detector leaves out: a final "s", a
    "p" before its vowel. They only grow, by up to a quarter of a second, never into each other."""
    import numpy as np

    if not len(level) or not speech:
        return speech
    floor, top = np.percentile(level, 8), np.percentile(level, 95)
    loud = level > max(floor + 12, top - 38)
    out = []
    for i, (start, end) in enumerate(speech):
        lowest = max(out[-1][1] if out else 0.0, start - 0.2)
        highest = min(speech[i + 1][0] if i + 1 < len(speech) else len(level) / 100, end + 0.25)
        first, last = round(start * 100), round(end * 100)
        while first - 1 >= lowest * 100 and loud[max(0, first - 4) : first].any():
            first -= 1
        while last + 1 <= highest * 100 and loud[last : last + 4].any():
            last += 1
        out.append((min(start, first / 100), max(end, last / 100)))
    return out


def edges(
    words: list[Heard], speech: list[tuple[float, float]], level: Any, frames: int
) -> list[tuple[int, int]]:
    """For each word the frames between which it can be cut out; see `project.Word`."""
    if not words:
        return []
    speech = _with_quiet_words(widened(speech, level), words)
    owners: list[int] = []
    for word in words:
        overlap = [min(word.end, end) - max(word.start, start) for start, end in speech]
        best = max(range(len(speech)), key=overlap.__getitem__)
        owners.append(max(best, owners[-1] if owners else 0))
    # Speech before the first word or after the last one that nobody recognised stays outside.
    borders: list[tuple[int, int]] = []
    for i in range(len(words) - 1):
        here, there = owners[i], owners[i + 1]
        if here == there:
            cut = _to_frame(_quietest(words[i], words[i + 1], speech[here], level))
            borders.append((cut, cut))
            continue
        # Several gaps: there is speech without words between these two. The widest one is the
        # pause, so the unrecognised speech stays with its neighbours and is not lost unseen.
        gap = max(range(here, there), key=lambda k: speech[k + 1][0] - speech[k][1])
        last, first = _pads(speech[gap][1], speech[gap + 1][0])
        borders.append((last, first))
    begin = max(0, _pads(0.0, speech[owners[0]][0])[1])
    finish = min(frames, _pads(speech[owners[-1]][1], frames / FPS + 1)[0])
    firsts = [begin, *(first for _, first in borders)]
    lasts = [*(last for last, _ in borders), finish]
    return _in_order(firsts, lasts, frames)


def _with_quiet_words(
    speech: list[tuple[float, float]], words: list[Heard]
) -> list[tuple[float, float]]:
    """The detector may miss a quiet word that the recogniser has. Its place counts as speech:
    a little silence too much is better than a word cut out as a pause."""
    quiet = [
        (word.start, max(word.end, word.start + 0.1))
        for word in words
        if not any(word.start < end and start < word.end for start, end in speech)
    ]
    out: list[tuple[float, float]] = []
    for start, end in sorted([*speech, *quiet]):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def _to_frame(seconds: float) -> int:
    return int(seconds * FPS + 0.5)


def _pads(end: float, start: float) -> tuple[int, int]:
    """Whole frames around a silence that leave every sound outside of it, with a little air."""
    last = -int(-(end + 0.03) * FPS // 1)
    first = int((start - 0.02) * FPS // 1)
    if last > first:
        last = first = _to_frame((end + start) / 2)
    return last, first


def _quietest(before: Heard, after: Heard, stretch: tuple[float, float], level: Any) -> float:
    """Where running speech is easiest to divide: the quietest moment about the end of a word."""
    low, high = sorted((before.end, after.start))
    first = round(max(stretch[0], low - 0.08) * 100)
    last = round(min(stretch[1], high + 0.08) * 100)
    if last <= first or first >= len(level):
        return (low + high) / 2
    return (first + int(level[first:last].argmin()) + 0.5) / 100


def _in_order(firsts: list[int], lasts: list[int], frames: int) -> list[tuple[int, int]]:
    """Every word gets at least one frame and none runs into the next one."""
    count, free = len(firsts), 0
    out = []
    for i in range(count):
        first = min(max(firsts[i], free), max(free, frames - (count - i)))
        last = max(first + 1, min(lasts[i], max(first + 1, frames - (count - i - 1))))
        out.append((first, last))
        free = last
    return out
