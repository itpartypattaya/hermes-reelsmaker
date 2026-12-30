"""Which letters a font has, read from the file itself. Only the standard library."""

from __future__ import annotations

import struct
from functools import lru_cache
from pathlib import Path


class BadFont(ValueError):
    pass


@lru_cache(maxsize=8)
def letters(path: Path) -> frozenset[int]:
    """Code points of a TTF or OTF file. A damaged one raises BadFont."""
    data = path.read_bytes()
    if data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        raise BadFont("it is not a TTF or OTF file")
    try:
        tables = {}
        for i in range(struct.unpack_from(">H", data, 4)[0]):
            tag, _, start, size = struct.unpack_from(">4sLLL", data, 12 + 16 * i)
            tables[tag] = (start, size)
        if not {b"head", b"hhea", b"hmtx", b"maxp"} <= tables.keys() or not (
            {b"glyf", b"CFF ", b"CFF2"} & tables.keys()
        ):
            raise BadFont("it has no drawings of letters")
        start, _ = tables[b"cmap"]
        found: set[int] = set()
        for i in range(struct.unpack_from(">H", data, start + 2)[0]):
            platform, kind, offset = struct.unpack_from(">HHL", data, start + 4 + 8 * i)
            if (platform, kind) in ((3, 1), (3, 10)) or platform == 0:
                found |= _table(data, start + offset)
    except (struct.error, KeyError, IndexError) as error:
        raise BadFont("the file is damaged") from error
    if not found:
        raise BadFont("it has no letters")
    return frozenset(found)


def _table(data: bytes, at: int) -> set[int]:
    kind = struct.unpack_from(">H", data, at)[0]
    if kind == 12:
        found: set[int] = set()
        for i in range(struct.unpack_from(">L", data, at + 12)[0]):
            first, last, glyph = struct.unpack_from(">LLL", data, at + 16 + 12 * i)
            if last > 0x10FFFF or last < first:
                raise BadFont("the file is damaged")
            found.update(range(first + (glyph == 0), last + 1))
        return found
    if kind != 4:  # the other kinds repeat these for old systems
        return set()
    twice = struct.unpack_from(">H", data, at + 6)[0]
    count = twice // 2
    ends = struct.unpack_from(f">{count}H", data, at + 14)
    starts = struct.unpack_from(f">{count}H", data, at + 16 + twice)
    shifts = struct.unpack_from(f">{count}H", data, at + 16 + 2 * twice)
    ways_at = at + 16 + 3 * twice
    ways = struct.unpack_from(f">{count}H", data, ways_at)
    found = set()
    for i in range(count):
        for code in range(starts[i], min(ends[i], 0xFFFE) + 1):
            glyph = code
            if ways[i]:
                place = ways_at + 2 * i + ways[i] + 2 * (code - starts[i])
                glyph = struct.unpack_from(">H", data, place)[0]
                if not glyph:
                    continue
            if (glyph + shifts[i]) & 0xFFFF:
                found.add(code)
    return found


INVISIBLE = {0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0xFE0E, 0xFE0F, 0x00AD}


def missing(path: Path, text: str) -> str:
    """The characters of a text that the font does not have, each once, in order."""
    have = letters(path)
    out = [c for c in text if not c.isspace() and ord(c) not in have and ord(c) not in INVISIBLE]
    return "".join(dict.fromkeys(out))
