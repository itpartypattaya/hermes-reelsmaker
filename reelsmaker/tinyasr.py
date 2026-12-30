"""TinyASR: the small recogniser of Russian and English, 40 MB with everything it needs.

It gives words with their times, takes 0.3 GB of memory and does not swallow a phrase that repeats
the one before it. What it cannot do: it hears one language at a time and never says how sure it is
of a word, so the doubts are looked for in `speech`.

The files are the author's own, from one named version of his repository, checked by their sums.
The program among them is WebAssembly: wasmtime runs it inside this process, and all it is given is
a clock. It sees no files and no network.
"""

from __future__ import annotations

import functools
import gzip
import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from . import fetch
from .project import ProjectError

NAME = "tinyasr"
LANGUAGES = ("ru", "en")  # the model knows Ukrainian too; nobody has measured it here
SOURCE = (
    "https://raw.githubusercontent.com/dkaraush/tinyasr/"  # Apache-2.0, see licenses/tinyasr.txt
)
VERSION = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
PROGRAM = "web/tinyasr-relaxed.wasm"
SPEECH = "models/en-ru-uk.tzf.gz"
DETECTOR = "models/silero_vad.onnx.gz"
WHICH = "models/tinylid.bin.gz"  # tells which language is spoken
FILES = {
    PROGRAM: (881_201, "02f5b68c069a71596817992adfdfeb1657e979b39fdb9463c48ecbef7acf1e1d"),
    SPEECH: (33_400_935, "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53"),
    DETECTOR: (1_936_861, "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13"),
    WHICH: (3_878_012, "3c5a84e8ef21c8245f07a9fe1f3ea2c0bf1366b2a2db7ecc26668d491ecf8e79"),
}
MEGABYTES = 40
RATE = 16000
PIECE = 5 * RATE  # samples handed over at a time
QUICK, CAREFUL = 1, 4  # how many readings are weighed; only the careful one listens to a hint


def folder(home: Path) -> Path:
    """`home` is the data folder of the plugin."""
    return home / "models" / NAME


def _wanted(name: str) -> dict:
    """The file as `fetch.download` knows files. Its name and not its address is the `link`: files
    of another version then replace these."""
    size, checksum = FILES[name]
    return {
        "link": name,
        "url": f"{SOURCE}{VERSION}/{name}",
        "name": Path(name).name,
        "size": size,
        "sha256": checksum,
        "mark": None,
        "suffix": Path(name).suffix,
        "goes_on": True,
    }


def path_of(home: Path, name: str) -> Path:
    return fetch.parts_of(_wanted(name), folder(home))[0]


def installed(home: Path) -> bool:
    return all(path_of(home, name).exists() for name in FILES)


def download(home: Path, tick: Callable[[int], None] = lambda have: None) -> None:
    """Only after the person's yes. What has come stays, so the next try goes on from there."""
    folder(home).mkdir(parents=True, exist_ok=True)
    before = 0
    for name, (size, _) in FILES.items():

        def part(have: int, before: int = before) -> None:
            tick(before + have)

        try:
            fetch.download(_wanted(name), folder(home), part)
        except (ProjectError, OSError) as error:
            raise ProjectError(f"The speech model TinyASR did not come: {error}") from error
        before += size


def pieces(sound: Any, tempo: float) -> Iterator[Any]:
    """The sound in blocks to hand over, played so many times quicker. Never the whole of it at
    once: an hour would take a gigabyte only to be made quicker."""
    import numpy as np

    count = int(np.ceil(len(sound) / tempo))
    for first in range(0, count, PIECE):
        at = np.arange(first, min(first + PIECE, count)) * tempo
        begin = int(at[0])
        near = sound[begin : int(at[-1]) + 2]
        yield np.interp(at - begin, np.arange(len(near)), near).astype("<f4")


@functools.lru_cache(1)
def recogniser(home: Path) -> Recogniser:
    """Getting ready takes a second or two: one for all the files of a reel."""
    return Recogniser(home)


class Recogniser:
    def __init__(self, home: Path):
        import wasmtime

        config = wasmtime.Config()
        config.wasm_relaxed_simd = True
        engine = wasmtime.Engine(config)
        self.store = wasmtime.Store(engine)
        module = wasmtime.Module(engine, path_of(home, PROGRAM).read_bytes())
        clock = wasmtime.FuncType([], [wasmtime.ValType.f64()])
        given = [wasmtime.Func(self.store, clock, time.perf_counter)]
        self.inside = wasmtime.Instance(self.store, module, given).exports(self.store)
        self.memory = self.inside["memory"]
        self.trouble = self._call("tinyasr_alloc", 512)

        def model(name: str) -> tuple[int, int]:
            return self._put(gzip.decompress(path_of(home, name).read_bytes()))

        detector, speech, which = model(DETECTOR), model(SPEECH), model(WHICH)
        self.speech = self._call("tinyasr_load", *speech, *detector, self.trouble, 512)
        self.which = self._call("tinylid_load", *which)
        if (
            not self.speech
            or not self.which
            or self._call("tinylid_set_vad", self.which, *detector)
        ):
            raise ProjectError(f"TinyASR did not start: {self._text(self.trouble)}")
        for block in (detector, speech, which):  # it keeps copies of its own
            self._call("tinyasr_dealloc", *block)

    def language(self, sound: Any) -> str:
        """The language spoken, like "ru", of the many it can tell; "" when it hears no speech."""
        block = self._put(sound[: 60 * RATE].astype("<f4").tobytes())
        answer = self._put(bytes(32))
        found = self._call(
            "tinylid_detect", self.which, block[0], block[1] // 4, 0, answer[0], answer[1], 0
        )
        language = self._text(answer[0]) if found == 1 else ""
        self._call("tinyasr_dealloc", *block)
        self._call("tinyasr_dealloc", *answer)
        return language

    def words(
        self,
        sound: Any,
        language: str,
        weighed: int,
        tick: Callable[[float], None],
        hint: str = "",
        tempo: float = 1.0,
    ) -> list[tuple[str, float, float]]:
        """(text, start, end) of every word; `tick` hears the share that is done. `hint` is a text
        whose rare words are expected here: names. With `tempo` the sound is played quicker, and
        the times are still those of the sound as it is."""
        code = self._put(language.encode() + b"\0")
        work = self._call("tinyasr_file_new", self.speech, code[0], weighed, self.trouble, 512)
        self._call("tinyasr_dealloc", *code)
        if not work:
            raise ProjectError(f"TinyASR did not begin: {self._text(self.trouble)}")
        if hint:
            block = self._put(hint.encode() + b"\0")
            self._call("tinyasr_file_set_context", work, block[0], 0, 0, 0.0)
            self._call("tinyasr_dealloc", *block)
        out: list[tuple[str, float, float]] = []

        def collect(done: int) -> None:
            while said := self._call("tinyasr_file_next", work):
                for word in json.loads(self._text(said)):
                    if text := word["text"].strip():
                        out.append((text, word["start"] * tempo, word["end"] * tempo))
                tick(min(1.0, done * tempo / len(sound)))

        try:
            given = 0
            for piece in pieces(sound, tempo):
                block = self._put(piece.tobytes())
                self._call("tinyasr_file_push", work, block[0], len(piece))
                self._call("tinyasr_dealloc", *block)
                given += len(piece)
                collect(given)
            self._call("tinyasr_file_finish", work)
            collect(given)
        finally:
            self._call("tinyasr_file_free", work)
        return out

    def _call(self, name: str, *values: Any) -> Any:
        return self.inside[name](self.store, *values)

    def _put(self, content: bytes) -> tuple[int, int]:
        place = self._call("tinyasr_alloc", len(content))
        self.memory.write(self.store, content, place)
        return place, len(content)

    def _text(self, place: int) -> str:
        """A line that ends with a zero, read in blocks: its length is not known."""
        out, end = bytearray(), -1
        while end < 0:
            block = self.memory.read(self.store, place, place + 4096)
            if not block:
                raise ProjectError("TinyASR gave an answer without an end.")
            end = block.find(0)
            out += block if end < 0 else block[:end]
            place += len(block)
        return out.decode("utf-8")
