"""Generated films for the tests: the number of the frame is drawn in the picture as 12 blocks.

film(path, seconds)      upright 1080x1920, a flash and a beep together once a second
number(picture)          the frame number read back from a grey picture of the same size
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not in PATH")
SIDE = 60
LEFT, TOP = 180, 930
BEEP = "aevalsrc='0.1*sin(2*PI*180*t)+0.5*sin(2*PI*1000*t)*lt(mod(t,1),0.0666)*gte(t,1)':s=48000"


def ffmpeg(*arguments: object) -> bytes:
    command = ["ffmpeg", "-y", "-v", "error", "-nostdin", *map(str, arguments)]
    return subprocess.run(command, check=True, capture_output=True).stdout


def blocks(frame: str) -> str:
    """Filters that draw the number; `frame` is an ffmpeg expression."""
    draw = [f"drawbox=x={LEFT}:y={TOP}:w={12 * SIDE}:h={SIDE}:c=black:t=fill"]
    for i in range(12):
        on = f"mod(floor(({frame})/{2 ** (11 - i)}),2)"
        place = f"x={LEFT + i * SIDE}:y={TOP}:w={SIDE}:h={SIDE}"
        draw.append(f"drawbox={place}:c=white:t=fill:enable='{on}'")
    return ",".join(draw)


def film(path: Path, seconds: float, *, rate: int = 30, late: float = 0, more: tuple = ()) -> Path:
    """`late`: the sound track starts later than the picture, as in files from phones."""
    flash = "drawbox=x=340:y=700:w=400:h=120:c=white:t=fill"
    picture = (
        f"drawbox=x=340:y=700:w=400:h=120:c=black:t=fill,"
        f"{flash}:enable='lt(mod(t+0.001,1),0.066)*gte(t,0.9)',"
        f"{blocks(f'floor(n*30/{rate})')},format=yuv420p,"
        "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
    )
    ffmpeg(
        *("-f", "lavfi", "-i", f"color=c=0x7A5C4A:s=1080x1920:r={rate}"),
        *("-f", "lavfi", "-ss", late, "-i", BEEP),
        *("-t", seconds, "-vf", picture, "-c:v", "libx264", "-preset", "ultrafast"),
        *("-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"),
        *("-c:a", "aac", *more, path),
    )
    if late:  # moved without encoding: an encoder would fill the hole with silence
        whole = path.with_name(f"whole-{path.name}")
        path.rename(whole)
        apart = ("-i", whole, "-itsoffset", late, "-i", whole, "-map", "0:v", "-map", "1:a")
        ffmpeg(*apart, "-c", "copy", path)
        whole.unlink()
    return path


def pictures(path: Path, width: int = 1080, height: int = 1920) -> list[bytes]:
    """Every picture in grey. Keep the film short: one full picture is 2 MB."""
    size = width * height
    scale = f"scale={width}:{height}:flags=neighbor,format=gray"
    raw = ffmpeg("-i", path, "-map", "0:v:0", "-vf", scale, "-f", "rawvideo", "-")
    return [raw[i : i + size] for i in range(0, len(raw), size)]


def number(picture: bytes, width: int = 1080, height: int = 1920) -> int:
    value = 0
    for i in range(12):
        x = (LEFT + (i + 0.5) * SIDE) * width / 1080
        y = (TOP + SIDE / 2) * height / 1920
        value = value * 2 + (picture[int(y) * width + int(x)] > 128)
    return value


def standing(path: Path, moves: float = 3, sounds: float = 8, rate: int = 30) -> Path:
    """A recording of a screen that stands still from `moves` on while somebody goes on talking:
    not one picture more is written. A name with "browser" is written without any length in it, as
    a browser does that sends it out while it records. `rate`: so many different pictures a second,
    each with the next number."""
    whole = film(path.with_name(f"moving-{path.stem}.mp4"), moves * rate / 30)
    small, plain = path.suffix == ".webm", path.suffix == ".avi"
    how = "-c:v libvpx -deadline realtime -cpu-used 8 -b:v 4M -c:a libopus" if small else ""
    how = how or f"-c:v libx264 -preset ultrafast -c:a {'pcm_s16le' if plain else 'aac'}"
    if rate != 30:
        how += f" -vf setpts=N/{rate}/TB,fps={rate}"
    kind = {".mp4": "mp4", ".mkv": "matroska", ".webm": "webm", ".avi": "avi"}[path.suffix]
    tracks = ("-i", whole, "-f", "lavfi", "-t", sounds, "-i", BEEP, "-map", "0:v", "-map", "1:a")
    if "browser" in path.name:
        path.write_bytes(ffmpeg(*tracks, *how.split(), "-f", kind, "-"))
    else:
        ffmpeg(*tracks, *how.split(), "-f", kind, path)
    whole.unlink()
    return path
