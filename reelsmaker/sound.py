"""The sound of a reel: speech at one level, music under it, -14 LUFS at the end.

Bringing the whole track to -14 LUFS leaves the jumps inside it: a take from the garden after a
take from a room, a speaker who turns away. So the speech is levelled first, and measured only
where somebody speaks: pauses and the noise of the room never set the gain.

The music lies under that: brought to one loudness first, whatever the track is, then put `level` dB
below, and pressed down further while somebody speaks. The sound of an insert goes the same way.

Whole samples all the way, 1600 per frame, so the sound cannot drift from the picture. AAC once.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from .project import FPS

RATE = 48000
PER_FRAME = RATE // FPS
HOP = 0.01  # seconds in a window of the envelope
MIN_SPEECH = 1.0  # s of speech in a piece; less is too little to measure, take its source's level
LOCAL, LOCAL_MIN = 1.5, 0.6  # s: half the window of the local level, and the speech it needs
LOCAL_MAX = 4.0  # dB the local level may correct inside a piece
MAX_GAIN = 8.0  # dB either way
GOES_ON = 150  # frames of a source left out between two clips of one take: a pause, a slip
HOLD = 0.3  # s without speech: a pause, the gain holds
SMOOTH = 0.4  # s: half the window that smooths the gain
SLEW = 3.0  # dB a second inside a piece
QUIETEST = -60.0  # dB: nothing quieter is speech
TARGET, PEAK = -14.0, -1.5
VOICE = -20.0  # dB the speech is brought to before anything is mixed with it
LEVEL, ALONE = -22, -8  # the usual level of the music: under a voice, and when nobody speaks
FULL = 8.0  # dB: music at level 0 is so much louder than the voice
INSERT = -6.0  # dB: the sound of an insert against the voice, before it is pressed down
MOST_UP = 12.0  # dB: what nobody has chosen words from is raised by no more, its noise comes too
FADE_IN, FADE_OUT, FADE_CARD = 0.3, 1.0, 1.5  # s; the last one when a card closes the reel


class SoundError(RuntimeError):
    pass


def ffmpeg(arguments: list[str], limit: float, what: str, feed: bytes | None = None) -> Any:
    command = ["ffmpeg", "-hide_banner", "-nostats", "-y", "-protocol_whitelist", "file,pipe"]
    source: dict = {"stdin": subprocess.DEVNULL} if feed is None else {"input": feed}
    try:
        done = subprocess.run([*command, *arguments], capture_output=True, timeout=limit, **source)
    except subprocess.TimeoutExpired:
        raise SoundError(f"{what}: no result in {limit:.0f} s") from None
    if done.returncode:
        tail = done.stderr.decode("utf-8", "replace").strip()[-400:]
        raise SoundError(f"{what}: ffmpeg exit code {done.returncode}: {tail}")
    return done


# --- one level for all the speech -------------------------------------------------------------


def envelope(samples: Any) -> Any:
    """Level in dB of every 10 ms of an array of samples by channels."""
    import numpy as np

    size = int(RATE * HOP)
    mono = samples.mean(axis=1)
    windows = mono[: len(mono) // size * size].reshape(-1, size)
    return 10 * np.log10((windows.astype(np.float64) ** 2).mean(axis=1) + 1e-12)


def gain_curve(level: Any, pieces: list[tuple[str, float, float]]) -> Any:
    """Gain in dB for every window. `pieces` are (source, start, length) of the speech, seconds."""
    import numpy as np

    count = len(level)
    gain = np.zeros(count)
    spans = []
    for source, start, length in pieces:
        first = min(count, round(start / HOP))
        spans.append((source, first, min(count, round((start + length) / HOP))))
    spans = [span for span in spans if span[2] > span[1]]
    if not spans:
        return gain
    # Speech is what stands no more than 20 dB below the loud part of its own source: with one
    # threshold for all, a take 20 dB quieter than the rest would count as silence whole.
    speaks = np.zeros(count, bool)
    heard: dict[str, list] = {}
    for source in {span[0] for span in spans}:
        own = np.concatenate([level[a:b] for name, a, b in spans if name == source])
        threshold = max(QUIETEST, min(-30.0, float(np.percentile(own, 95)) - 20))
        for name, a, b in spans:
            if name == source:
                speaks[a:b] = level[a:b] >= threshold
        if (own >= threshold).any():
            heard[source] = [_power_mean(own[own >= threshold]), int((own >= threshold).sum())]
    if not heard:
        return gain
    weight = sum(amount for _, amount in heard.values())
    # The mean in dB: a mean of the power would lean to the loudest take.
    target = sum(value * amount for value, amount in heard.values()) / weight
    power = np.where(speaks, 10 ** (level / 10), 0.0)
    powers = np.concatenate([[0.0], np.cumsum(power)])
    counts = np.concatenate([[0], np.cumsum(speaks)])

    def around(a: int, b: int, half: float) -> tuple[Any, Any]:
        at = np.arange(a, b)
        low = np.maximum(a, at - round(half / HOP))
        high = np.minimum(b, at + round(half / HOP) + 1)
        return powers[high] - powers[low], counts[high] - counts[low]

    for source, a, b in spans:
        speech = counts[b] - counts[a]
        own = heard.get(source, [target])[0]
        if speech * HOP >= MIN_SPEECH:
            own = 10 * np.log10((powers[b] - powers[a]) / speech)
        base = float(np.clip(target - own, -MAX_GAIN, MAX_GAIN))
        near_power, near = around(a, b, LOCAL)
        local = 10 * np.log10(np.maximum(near_power, 1e-12) / np.maximum(near, 1)) - own
        local = np.where(near * HOP >= LOCAL_MIN, np.clip(local, -LOCAL_MAX, LOCAL_MAX), 0.0)
        raw = np.clip(base - local, -MAX_GAIN, MAX_GAIN)
        held = _hold(raw, around(a, b, HOLD)[1] > 0, base)
        gain[a:b] = _smooth(held)
    return gain


def _power_mean(values: Any) -> float:
    import numpy as np

    return float(10 * np.log10((10 ** (values / 10)).mean()))


def _hold(raw: Any, speech: Any, base: float) -> Any:
    """Keep the gain of the speech through the pause after it, and before the first word."""
    import numpy as np

    if not speech.any():
        return np.full(len(raw), base)
    last = np.maximum.accumulate(np.where(speech, np.arange(len(raw)), -1))
    return raw[np.where(last < 0, int(speech.argmax()), last)]


def _smooth(raw: Any) -> Any:
    import numpy as np

    half, count = round(SMOOTH / HOP), len(raw)
    sums = np.concatenate([[0.0], np.cumsum(raw)])
    at = np.arange(count)
    low, high = np.maximum(0, at - half), np.minimum(count, at + half + 1)
    out = (sums[high] - sums[low]) / (high - low)
    step = SLEW * HOP
    for order in (range(1, count), range(count - 2, -1, -1)):
        side = -1 if order.step > 0 else 1
        for i in order:
            out[i] = min(max(out[i], out[i + side] - step), out[i + side] + step)
    return out


def levelled(samples: Any, pieces: list[tuple[str, float, float]]) -> Any:
    import numpy as np

    level = envelope(samples)
    if not len(level):
        return samples
    gain = 10 ** (gain_curve(level, pieces) / 20)
    centres = (np.arange(len(gain)) + 0.5) * RATE * HOP
    # At a joint the gain steps: it is silent there, and a slide would reach into both phrases.
    curve = np.empty(len(samples), np.float32)
    edges = sorted({0, len(samples), *(round(start * RATE) for _, start, _ in pieces)})
    edges = [edge for edge in edges if edge <= len(samples)]
    for a, b in zip(edges, edges[1:], strict=False):
        inside = (centres >= a) & (centres < b)
        if inside.any():
            curve[a:b] = np.interp(np.arange(a, b), centres[inside], gain[inside])
        else:
            curve[a:b] = 1
    return samples * curve[:, None]


# --- the track --------------------------------------------------------------------------------


def decoded(file: str, first: int, last: int, out: Path) -> Any:
    """Samples of a source between two frames of the grid, kept on the disk and not in memory."""
    import numpy as np

    chain = (
        f"aresample={RATE}:async=1:first_pts=0,aformat=sample_fmts=flt:channel_layouts=stereo,"
        f"atrim=start_sample={first * PER_FRAME}:end_sample={last * PER_FRAME}"
    )
    ffmpeg(["-i", file, "-map", "0:a:0", "-af", chain, "-f", "f32le", str(out)], 1800, "sound")
    if not out.stat().st_size:
        return np.zeros((0, 2), np.float32)
    return np.memmap(out, "<f4", "r").reshape(-1, 2)


def spoken(job: dict, work: Path) -> tuple[Any, list[tuple[str, float, float]]]:
    """The sound of all clips one after another, and where the speech is in it."""
    import numpy as np

    total = sum(clip["out"] - clip["in"] for clip in job["clips"]) + job.get("card", 0)
    voice = np.zeros((total * PER_FRAME, 2), np.float32)
    used: dict[str, list[int]] = {}
    for clip in job["clips"]:
        if clip["sound"]:
            first, last = used.get(clip["file"], (clip["in"], clip["out"]))
            used[clip["file"]] = [min(first, clip["in"]), max(last, clip["out"])]
    tracks = {
        file: (decoded(file, first, last, work / f"track-{number}.f32"), first)
        for number, (file, (first, last)) in enumerate(used.items())
    }
    fade = np.linspace(0, 1, RATE // 200, dtype=np.float32)[:, None]  # 5 ms against clicks
    speech, start = [], 0
    before = ("", 0, 0)  # the last speech: its source, where that was left, and where in the reel
    for clip in job["clips"]:
        frames = clip["out"] - clip["in"]
        if clip["sound"]:
            track, first = tracks[clip["file"]]
            begin = (clip["in"] - first) * PER_FRAME
            # A sound track may end before the picture does: the rest stays silent.
            piece = np.array(track[begin : begin + frames * PER_FRAME])
            ends = min(len(fade), len(piece))
            piece[:ends] *= fade[:ends]
            piece[len(piece) - ends :] *= fade[:ends][::-1]
            voice[start * PER_FRAME : start * PER_FRAME + len(piece)] = piece
            if clip["speech"]:
                src, out, end = before
                if (src, end) == (clip["src"], start) and 0 <= clip["in"] - out <= GOES_ON:
                    # A pause was taken out of one take. Levelled phrase by phrase it would lose
                    # what the speaker stresses, and the noise of the room would jump at each cut.
                    name, since, long = speech[-1]
                    speech[-1] = (name, since, long + frames / FPS)
                else:
                    speech.append((clip["src"], start / FPS, frames / FPS))
                before = (clip["src"], clip["out"], start + frames)
        start += frames
    return voice, speech


def _loudness_of(samples: Any, spans: list[tuple[int, int]]) -> float | None:
    """The mean level in dB of what is heard in these samples; None for silence."""
    import numpy as np

    levels = [envelope(samples[a:b]) for a, b in spans]
    level = np.concatenate([part for part in levels if len(part)] or [np.zeros(0)])
    if not len(level):
        return None
    heard = level[level >= max(QUIETEST, float(np.percentile(level, 95)) - 20)]
    return _power_mean(heard) if len(heard) else None


def _inserts(job: dict, count: int, voice: bool, work: Path) -> Any:
    """The sound of the inserts that have it on, each at its place; None when there is none."""
    import numpy as np

    track = None
    fade = np.linspace(0, 1, RATE // 20, dtype=np.float32)[:, None]
    for number, insert in enumerate(job["inserts"]):
        if not insert.get("sound"):
            continue
        out = work / f"insert-{number}.f32"
        piece = np.array(decoded(insert["file"], insert["in"], insert["in"] + insert["n"], out))
        level = _loudness_of(piece, [(0, len(piece))])
        if level is None:
            continue
        if voice:
            gain = float(np.clip(VOICE + INSERT - level, -12, MOST_UP))
            piece *= 10 ** (gain / 20)
        ends = min(len(fade), len(piece) // 2)
        if ends:
            piece[:ends] *= fade[:: len(fade) // ends][:ends]
            piece[-ends:] *= fade[:: len(fade) // ends][:ends][::-1]
        if track is None:
            track = np.zeros((count, 2), np.float32)
        start = insert["at"] * PER_FRAME
        piece = piece[: count - start]
        track[start : start + len(piece)] += piece
    return track


def _wordless(job: dict, track: Any) -> None:
    """Clips that nobody has chosen words from, beside the voice: none is louder than it, and
    speech in which not a word was recognised is no quieter than the sound of an insert. What lies
    between stays as it is, and so does a quiet clip where nobody speaks: that is the noise of a
    room."""
    start = 0
    for clip in job["clips"]:
        first, start = start, start + (clip["out"] - clip["in"]) * PER_FRAME
        if clip["speech"] or not clip["sound"]:
            continue
        piece = track[first:start]
        level = _loudness_of(piece, [(0, len(piece))])
        if level is None:
            continue
        more = VOICE - level
        if more > 0:
            talk = [(a * PER_FRAME, b * PER_FRAME) for a, b in clip.get("talk", ())]
            own = _loudness_of(piece, talk)
            up = 0.0 if own is None else min(VOICE + INSERT - own, MOST_UP)
            more = max(0.0, min(more, up))
        piece *= 10 ** (more / 20)


def make(job: dict, work: Path) -> Path:
    """The finished track of a job, see `render.job_of`."""
    voice, speech = spoken(job, work)
    count = len(voice)
    even = levelled(voice, speech)
    places = [(round(at * RATE), round((at + long) * RATE)) for _, at, long in speech]
    level = _loudness_of(even, places)
    if level is not None:
        even = even * 10 ** ((VOICE - level) / 20)
        _wordless(job, even)
    mix = work / "mix.wav"
    given = ["-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "pipe:0"]
    graph, under = [], []
    music = job.get("music")
    if music and music["at"] * PER_FRAME < count:
        plays = count - music["at"] * PER_FRAME
        gain = VOICE + FULL + music["level"] - track_loudness(Path(music["file"]))
        out = min(FADE_CARD if job.get("card") else FADE_OUT, plays / RATE / 2)
        given += ["-stream_loop", "-1", "-i", music["file"]]
        graph.append(
            f"[1:a:0]aresample={RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"atrim=start_sample={music['skip'] * PER_FRAME},asetpts=PTS-STARTPTS,"
            f"atrim=end_sample={plays},volume={gain:.2f}dB,afade=t=in:d={FADE_IN},"
            f"afade=t=out:st={plays / RATE - out:.3f}:d={out:.3f},"
            f"adelay={music['at'] * PER_FRAME}S:all=1[m]"
        )
        under.append("[m]")
    inserts = _inserts(job, count, bool(speech), work)
    if inserts is not None:
        path = work / "inserts.f32"
        path.write_bytes(inserts.astype("<f4").tobytes())
        given += ["-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", str(path)]
        graph.append(f"[{len(under) + 1}:a]aformat=sample_fmts=fltp:channel_layouts=stereo[i]")
        under.append("[i]")
    if under:
        joined = f"{''.join(under)}amix=inputs={len(under)}:normalize=0:duration=longest[u]"
        # Both sides of the compressor are padded without end: it stops with whichever ends first
        # and drops what the other one still has, so that now and then the last second of the music
        # was lost (seen on ffmpeg 8.0). The last step takes its length from the voice.
        graph += [
            joined if len(under) > 1 else f"{under[0]}anull[u]",
            "[u]apad[u2]",
            "[0:a]asplit[v1][v2]",
            "[v2]apad[v3]",
            "[u2][v3]sidechaincompress=threshold=0.03:ratio=3:attack=20:release=400[d]",
            "[v1][d]amix=inputs=2:normalize=0:duration=first[mix]",
        ]
        given += ["-filter_complex", ";".join(graph), "-map", "[mix]"]
    feed = even.astype("<f4").tobytes()
    ffmpeg([*given, "-c:a", "pcm_f32le", str(mix)], 600, "mix", feed=feed)
    track = work / "sound.m4a"
    chain = f"{master(mix)},atrim=end_sample={len(voice)}"
    ffmpeg(["-i", str(mix), "-af", chain, "-c:a", "aac", "-b:a", "192k", str(track)], 600, "AAC")
    return track


def loudness(path: Path, first: str = "") -> dict:
    chain = f"{first}loudnorm=I={TARGET}:TP={PEAK}:LRA=11:print_format=json"
    # Music may be taken from a film: its pictures are not to be decoded for that.
    heard = ["-i", str(path), "-vn", "-af", chain, "-f", "null", "-"]
    said = ffmpeg(heard, 600, "loudness").stderr
    found = re.search(rb"\{[^{}]*\}", said[said.rfind(b"{") :])
    if found is None:
        raise SoundError(f"{path.name}: there is no sound to measure")
    return json.loads(found.group())


def track_loudness(path: Path) -> float:
    """LUFS of a whole music file; what cannot be measured is taken for an ordinary track."""
    value = float(loudness(path)["input_i"])
    return value if value > -60 else TARGET


def master(mix: Path) -> str:
    """Filters that bring the mix to -14 LUFS with the true peak under -1.5 dB.

    Plain gain while the peaks allow it. When they do not, linear loudnorm silently misses the
    target by several LUFS, so the peaks are limited and the gain is corrected by measuring.
    """
    measured = loudness(mix)
    level, peak = float(measured["input_i"]), float(measured["input_tp"])
    if level < -70:  # silence has no loudness to bring anywhere
        return "anull"
    gain = TARGET - level
    if peak + gain <= PEAK:
        return f"volume={gain:.2f}dB"
    chain = ""
    for _ in range(5):
        chain = (
            f"volume={gain:.2f}dB,aresample=192000,"
            f"alimiter=limit=0.79:level=false:attack=2:release=60,aresample={RATE}"
        )
        miss = TARGET - float(loudness(mix, f"{chain},")["input_i"])
        if abs(miss) < 0.3:
            break
        gain += miss
    return chain
