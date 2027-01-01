"""What is said in a video, and where exactly each word can be cut out of it.

Two different questions with two different answers. The words come from a recogniser: TinyASR for
Russian and English, Whisper for any other language or when the person names it. The edges do not:
Whisper is off by 0.1 to 0.5 seconds at the ends of phrases, so they come from the sound itself,
from the speech detector (Silero, it ships inside faster-whisper) and the loudness around it.

Whisper also swallows a phrase that repeats the one before it. Places that sound but have hardly
any letters are heard a second time, each alone.

TinyASR loses a few words in a row now and then and never says how sure it is of the rest. So all
that it has heard is heard once more, by a Whisper that is here already or by TinyASR itself in
another way. Where the second hearing has several words more, its version is taken; what the two do
not agree about are the doubtful words. That finds a third of the mistakes, with Whisper about a
half: nobody may be told that the rest is right.

What the largest Whisper has heard in such a place is told too, and never taken by itself: of 39
such places it was nearer to the truth in 24 and TinyASR in 13. Who knows what is meant can mostly
tell. The small one was nearer in 21 of 91: its words are only a reason to doubt.
"""

from __future__ import annotations

import contextlib
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from statistics import median
from typing import Any, NamedTuple

from . import environment, letters, repeats, tinyasr
from .media import LONGEST
from .project import FPS, ProjectError

RATE = 16000
HOP = 160  # samples in a 10 ms window of loudness
# Whisper from the best to the least: what each one costs to download, in megabytes.
WHISPER = {"large-v3-turbo": 1620, "medium": 1530, "small": 480}
MODELS = {tinyasr.NAME: tinyasr.MEGABYTES, **WHISPER}
# "small" loses one similar phrase in three: it works only together with the second hearing.
# Memory a model takes while it listens, MB, measured; without it the whole machine starts to swap.
TAKES = {tinyasr.NAME: 300, "large-v3-turbo": 2600, "medium": 2900, "small": 1000}
DOUBT = 0.6  # words less certain than this are shown to the person
CHECKED = (
    180  # s of recordings at most that Whisper hears after TinyASR: it is no quicker than they
)
TEMPO = 1.07  # of the second hearing of TinyASR: the same way at the same speed errs the same
BEFORE = (1.5, 3.0, 6.0)  # s of speech before an empty place, to hear it with
APART = 2.0  # s between the times two hearings give to one word; those of Whisper are rough
OFFERS = "large-v3-turbo"  # whose words are shown beside those of TinyASR
LOST = 3  # so many words more in one place of the second hearing were lost by the first one
# Languages that Whisper cuts by its tokens and not by words. Where its next piece begins without a
# space, a word of another writing goes on ("i" and "Phone", "3." and "5"), or a vowel of Thai.
BY_TOKENS = ("zh", "yue", "ja", "th", "lo", "my")
GOES_ON = re.compile(rf"[^\W{letters.SIGNS}][.,]?\n(?:%|(?![{letters.SIGNS}])\w)")
MARKS = ' .,!?…:;«»„“”"()—–'  # around words; a minus is not one of them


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
    other: str = ""  # what the second hearing has instead of this word
    run: int = 1  # and of the words after it: so many in all


def installed(home: Path) -> list[str]:
    """The models that are already on this machine: TinyASR, then Whisper, the best first."""
    from faster_whisper.utils import download_model

    # Without its tokenizer the library would fetch one from the network by itself.
    found = [tinyasr.NAME] if tinyasr.installed(home) else []
    for name in WHISPER:
        try:
            folder = download_model(name, local_files_only=True)
            if (Path(folder) / "tokenizer.json").exists():
                found.append(name)
        except Exception:  # not there: each version of the hub library says it by its own error
            continue
    return found


def download(name: str, home: Path, tick: Callable[[int], None] = lambda have: None) -> None:
    """`tick` hears twice a second how many bytes have come, and raises when the person has stopped
    it. What has come stays, the next download goes on from there."""
    if name == tinyasr.NAME:
        return tinyasr.download(home, tick)

    # The library of the hub says nothing of its progress and cannot be told to stop: in a process
    # of its own it is watched from outside.
    bring = "import sys; from faster_whisper.utils import download_model as get; get(sys.argv[1])"
    place = _place(name)

    def say() -> None:
        sizes = []
        for path in place.rglob("*"):
            with contextlib.suppress(OSError):  # it gets its last name at this moment
                if path.is_file() and not path.is_symlink():
                    sizes.append(path.stat().st_size)
        tick(sum(sizes))

    try:
        done = environment.watched([sys.executable, "-P", "-c", bring, name], say, 4 * 3600)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ProjectError(f"The speech model {name} did not come: {error}") from error
    if done.returncode:
        said = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no reason"]
        raise ProjectError(f"The speech model {name} did not come: {said[0][:300]}")


def _place(name: str) -> Path:
    """Where the library of the hub puts the files of a model, the unfinished ones too. Windows
    often allows no links, and then a finished file is moved from one folder there to another."""
    from faster_whisper.utils import _MODELS
    from huggingface_hub.constants import HF_HUB_CACHE

    return Path(HF_HUB_CACHE) / f"models--{_MODELS[name].replace('/', '--')}"


def sound_of(path: Path) -> Any:
    """Mono 16 kHz samples on the clock of the picture: a phone may start the sound later."""
    import numpy as np

    command = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error"]
    command += ["-protocol_whitelist", "file,pipe", "-i", str(path), "-map", "0:a:0"]
    command += ["-af", f"aresample={RATE}:async=1:first_pts=0", "-t", str(LONGEST)]
    command += ["-ac", "1", "-f", "f32le", "-"]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=1800)
    except FileNotFoundError as error:
        raise ProjectError(
            "ffmpeg is not found. It comes with Hermes: run hermes doctor"
        ) from error
    except subprocess.TimeoutExpired:
        raise NoSound(f"The sound of {path.name} took more than half an hour to read") from None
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


def language_of(sound: Any, home: Path) -> str:
    """Which language is spoken, like "ru"; "" when that cannot be heard."""
    return tinyasr.recogniser(home).language(sound)


def hear(
    sound: Any,
    speech: list[tuple[float, float]],
    model_name: str,
    language: str | None,
    home: Path,
    hint: str = "",
    checker: str | None = None,
    progress: Callable[[float], None] = lambda share: None,
) -> tuple[list[Heard], str]:
    """The words in order and the language they are in. For TinyASR: `hint` is a text with the names
    that may be said, `checker` the Whisper that hears after it."""
    if model_name == tinyasr.NAME and not language:
        return [], ""  # somebody speaks, and it cannot be told in what language

    def again(start: float, end: float, before: float) -> list[Heard]:
        """The words of one place, heard with so many seconds before it."""
        first = max(0.0, start - before)
        piece = sound[int(first * RATE) : int((end + 0.3) * RATE)]
        found, _ = listen(piece, language, lambda share: None)
        found = [word._replace(start=word.start + first, end=word.end + first) for word in found]
        # The piece was taken a little wider: what belongs to the neighbours is known already.
        return [word for word in found if _inside(word, start, end)]

    if model_name != tinyasr.NAME:
        listen = _whisper(model_name)
        words, language = listen(sound, language, lambda share: progress(0.9 * share))
        for start, end in missed(speech, words):
            found = again(start, end, 0.2)
            known = [word for word in words if _inside(word, start, end)]
            progress(0.95)
            if _letters(found) > _letters(known):
                if not _said(known) <= _said(found):  # something else: the person decides
                    found = [_unsure(word) for word in found]
                words = [word for word in words if word not in known] + found
    else:
        listen = _tiny(home, tinyasr.CAREFUL, hint)
        second = _whisper(checker) if checker else _tiny(home, tinyasr.QUICK, tempo=TEMPO)
        words, _ = listen(sound, language, lambda share: progress(0.5 * share))
        others, _ = second(sound, language, lambda share: progress(0.5 + 0.4 * share))
        words = _compared(words, others)
        if checker != OFFERS:
            words = [word._replace(other="", run=1) for word in words]
        # A place may stay without a word in both hearings and in any way of hearing it alone, and
        # give them together with what was said before it, sometimes less of that, sometimes more.
        listen = _tiny(home, tinyasr.QUICK)
        for start, end in missed(speech, words):
            for before in BEFORE:
                if any(_inside(word, start, end) for word in words):
                    break
                progress(0.95)
                words += [_unsure(word) for word in again(start, end, before)]
    progress(1.0)
    return sorted(words, key=lambda word: (word.start, word.end)), language


Listen = Callable[[Any, "str | None", Callable[[float], None]], "tuple[list[Heard], str]"]


def _whisper(name: str) -> Listen:
    from faster_whisper import WhisperModel

    model = WhisperModel(name, device="cpu", compute_type="int8", local_files_only=True)

    def listen(
        sound: Any, language: str | None, progress: Callable[[float], None]
    ) -> tuple[list[Heard], str]:
        segments, info = model.transcribe(
            sound, language=language, word_timestamps=True, beam_size=5
        )
        words = []
        for segment in segments:
            for word in segment.words or []:
                if text := word.word.strip():
                    if words and _goes_on(words[-1].text, word.word, info.language):
                        last = words[-1]
                        sure = min(last.sure, word.probability)
                        words[-1] = Heard(last.text + text, last.start, word.end, sure)
                        continue
                    start = max(0.0, word.start)
                    words.append(Heard(text, start, max(start, word.end), word.probability))
            progress(min(1.0, segment.end * RATE / len(sound)))
        return words, info.language

    return listen


def _goes_on(before: str, piece: str, language: str) -> bool:
    """Whether this piece of Whisper is no word of its own."""
    if piece[0] == "-" and piece.strip() != "-":  # "где" and "-то"
        return True
    if language not in BY_TOKENS or piece[0].isspace():
        return False
    return unicodedata.category(piece[0])[0] == "M" or bool(
        GOES_ON.search(f"{before[-2:]}\n{piece[0]}")
    )


def _tiny(home: Path, weighed: int, hint: str = "", tempo: float = 1.0) -> Listen:
    def listen(
        sound: Any, language: str | None, progress: Callable[[float], None]
    ) -> tuple[list[Heard], str]:
        ears = tinyasr.recogniser(home)
        found = ears.words(sound, language or "", weighed, progress, hint, tempo)
        return [Heard(*word, 1.0) for word in found], language or ""

    return listen


def _compared(words: list[Heard], others: list[Heard]) -> list[Heard]:
    """The words of the first hearing, corrected and doubted by the second one."""
    mine, theirs = _rows(words), _rows(others)
    met: dict[tuple[int, int], int] = {}  # how many tokens two words have in common
    for i, j in _same(mine, theirs):
        both = mine[i][1], theirs[j][1]
        met[both] = met.get(both, 0) + 1
    size, other_size = Counter(i for _, i, _ in mine), Counter(j for _, j, _ in theirs)
    whole = [(i, j) for (i, j), n in met.items() if n == size[i] == other_size[j]]
    doubtful: set[int] = set()
    lost: set[int] = set()
    found: list[Heard] = []
    instead: dict[int, tuple[str, int]] = {}
    first = other_first = 0
    for last, other_last in [*whole, (len(words), len(others))]:
        here = [i for i in range(first, last) if i in size]
        there = [j for j in range(other_first, other_last) if j in other_size]
        text = " ".join(others[j].text for j in there)
        said = _tokens(" ".join(words[i].text for i in here)), _tokens(text)
        if not here and not there:
            pass
        elif (
            "".join(said[0]) == "".join(said[1])
            and abs(words[here[0]].start - others[there[0]].start) <= APART
        ):
            pass  # "что-то" and "что то", "1500" and "тысяча пятьсот" are the same words
        elif len(said[1]) - len(said[0]) >= LOST:
            lost |= set(here)
            found += [_unsure(others[j]) for j in there]
        elif here:
            doubtful |= set(here)
            # Whisper swallows what is said twice: its silence tells nothing.
            if there and said[0] != said[1]:
                head, tail = _ends(words[here[0]].text)[0], _ends(words[here[-1]].text)[1]
                bare = text[len(_ends(text)[0]) : len(text) - len(_ends(text)[1])]
                instead[here[0]] = f"{head}{bare}{tail}", here[-1] - here[0] + 1
        else:  # nothing here: the doubt is about the words it would stand between
            around = [i for i in (first - 1, last) if i in size]
            doubtful |= set(around)
            if around:
                near = words[around[0]].text
                after = around[0] < first
                instead[around[0]] = f"{near} {text}" if after else f"{text} {near}", 1
        first, other_first = last + 1, other_last + 1
    kept = []
    for i, word in enumerate(words):
        if i in instead:
            word = word._replace(other=instead[i][0], run=instead[i][1])
        if i not in lost:
            kept.append(_unsure(word) if i in doubtful else word)
    return sorted([*kept, *found], key=lambda word: word.start + word.end)


def _rows(heard: list[Heard]) -> list[tuple[str, int, float]]:
    """(token, its word, the middle of that word) of everything heard."""
    return [
        (token, i, (word.start + word.end) / 2)
        for i, word in enumerate(heard)
        for token in _tokens(word.text)
    ]


def _ends(text: str) -> tuple[str, str]:
    """The marks before and after the words: "«дом»," gives "«" and "»,"."""
    start, end = len(text) - len(text.lstrip(MARKS)), len(text.rstrip(MARKS))
    return text[:start], text[end:]


def _same(mine: list, theirs: list) -> list[tuple[int, int]]:
    """Which places of the two rows hold the same word said at the same time: as many as go in one
    order, of equal choices the closest. A repeated phrase is told from the first by its time."""
    places: dict[str, list[int]] = {}
    for j, (token, _, _) in enumerate(theirs):
        places.setdefault(token, []).append(j)
    # `best[k]` is the best chain that ends among some places before k (a Fenwick tree).
    best: list[tuple[float, int]] = [(0.0, -1)] * (len(theirs) + 1)
    chain: list[tuple[int, int, int]] = []  # a place here, one there, the link before
    for i, (token, _, at) in enumerate(mine):
        ends = []
        for j in places.get(token, ()):
            if (apart := abs(at - theirs[j][2])) <= APART:
                score, before, k = 0.0, -1, j
                while k:
                    score, before = max((score, before), best[k])
                    k &= k - 1
                chain.append((i, j, before))
                ends.append((score + 1 - apart / APART / 10, len(chain) - 1, j + 1))
        for score, link, k in ends:
            while k < len(best):
                best[k] = max(best[k], (score, link))
                k += k & -k
    out = []
    link = max(best)[1]
    while link >= 0:
        i, j, link = chain[link]
        out.append((i, j))
    return out[::-1]


def _unsure(word: Heard) -> Heard:
    return word._replace(sure=min(word.sure, DOUBT / 2))


def _letters(words: list[Heard]) -> int:
    return sum(char.isalnum() for word in words for char in word.text)


def _tokens(text: str) -> list[str]:
    """Whisper mostly writes "е" for "ё", TinyASR does not: "всё" and "все" are one word here."""
    text = text.lower().replace("ё", "е")
    return [token for token in repeats.tokens(text) if any(char.isalnum() for char in token)]


def _said(words: list[Heard]) -> set[str]:
    return {"".join(char for char in word.text.lower() if char.isalnum()) for word in words}


def _inside(word: Heard, start: float, end: float) -> bool:
    """With a little room: TinyASR puts a short word at the very edge of a phrase, or just outside.
    Two stretches of speech are at least 0.25 s apart, so a word never belongs to both."""
    return start - 0.1 <= (word.start + word.end) / 2 <= end + 0.1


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
