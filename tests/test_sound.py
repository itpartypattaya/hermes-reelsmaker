"""One level for all the speech. Levels are given as an envelope: dB in every 10 ms."""

import pytest

np = pytest.importorskip("numpy", reason="the sound needs numpy, it comes with faster-whisper")

from reelsmaker import sound  # noqa: E402
from reelsmaker.sound import HOP, LOCAL_MAX, MAX_GAIN, SLEW, gain_curve  # noqa: E402


def room(*said: tuple[float, float, float], length: float, floor: float = -70.0):
    level = np.full(round(length / HOP), floor)
    for start, end, loud in said:
        level[round(start / HOP) : round(end / HOP)] = loud
    return level


def at(gain, seconds: float) -> float:
    return float(gain[round(seconds / HOP)])


def test_two_takes_recorded_at_different_volumes_meet():
    level = room((0.2, 1.8, -20), (2.2, 3.8, -20), (4.2, 5.8, -28), (6.2, 7.8, -28), length=8)
    gain = gain_curve(level, [("a", 0, 4), ("b", 4, 4)])
    assert abs((-20 + at(gain, 1)) - (-28 + at(gain, 5))) < 0.5


def test_a_take_more_than_20_db_quieter_still_counts_as_speech():
    level = room((0.2, 3.8, -20), (4.2, 7.8, -41), length=8, floor=-75)
    gain = gain_curve(level, [("a", 0, 4), ("b", 4, 4)])
    assert at(gain, 6) == pytest.approx(MAX_GAIN)
    assert at(gain, 2) == pytest.approx(-MAX_GAIN)


def test_the_noise_of_a_pause_is_not_raised():
    level = room((0.2, 1.8, -24), (2.6, 3.8, -24), length=4)
    gain = gain_curve(level, [("a", 0, 4)])
    assert gain[190:250].max() <= max(at(gain, 1), at(gain, 3)) + 0.01


def test_a_speaker_who_turns_away_is_evened_without_a_jump():
    level = room((0, 6, -20), (6, 12, -26), length=12)
    gain = gain_curve(level, [("a", 0, 12)])
    assert (-20 + at(gain, 2)) - (-26 + at(gain, 10)) < 3
    assert at(gain, 10) - at(gain, 2) <= 2 * LOCAL_MAX + 0.01
    assert np.abs(np.diff(gain)).max() <= SLEW * HOP + 1e-9


def test_one_short_word_takes_the_level_of_its_source():
    level = room((0.2, 3.8, -20), (4.1, 4.5, -32), (5, 8.8, -20), length=9)
    gain = gain_curve(level, [("a", 0, 4), ("a", 4, 0.8), ("a", 4.8, 4.2)])
    assert abs(at(gain, 4.3) - at(gain, 2)) < 1.5


@pytest.mark.parametrize("pieces", [[("a", 0, 3)], []])
def test_silence_and_reels_without_speech_are_left_alone(pieces):
    assert not gain_curve(np.full(300, -90.0), pieces).any()


def test_the_gain_steps_at_the_joint_and_not_inside_a_phrase():
    """A slide over the joint would make the end of a loud take fade and a quiet one swell."""
    time = np.arange(sound.RATE * 8) / sound.RATE
    tone = np.sin(2 * np.pi * 300 * time)
    tone[: sound.RATE * 4] *= 0.3
    tone[sound.RATE * 4 :] *= 0.075
    samples = np.repeat(tone[:, None], 2, axis=1).astype(np.float32)
    out = sound.levelled(samples, [("a", 0, 4), ("b", 4, 4)])
    before = np.abs(out[round(3.9 * sound.RATE) : 4 * sound.RATE]).max()
    after = np.abs(out[4 * sound.RATE : round(4.1 * sound.RATE)]).max()
    assert before == pytest.approx(after, rel=0.05)
