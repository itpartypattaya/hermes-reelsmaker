"""The cut the code offers: phrases, repeats and pauses with their addresses.

The code counts and offers, the model chooses and answers for the meaning. So the offer holds only
what is safe to cut unseen: a phrase said again word for word. Everything that merely looks alike
comes as a pair with the difference named, for the person to decide.
"""

from __future__ import annotations

import re

from .ops import NEW, PAUSE
from .project import FPS, Transcript
from .repeats import compare

GAP = 8  # frames of silence that end a phrase
SENTENCE_END = re.compile(r"[.!?…。！？]+[\"»”)」』）]*$")
NEAR = 3  # a take is repeated at once, not a minute later


def phrases(words: Transcript, lo: int = 0, hi: int | None = None) -> list[tuple[int, int]]:
    """Runs of words [lo, hi) as they are said: up to a silence or the end of a sentence."""
    hi = len(words.words) if hi is None else hi
    out, start = [], lo
    for i in range(lo, hi):
        if (
            i + 1 == hi
            or words.words[i + 1].first - words.words[i].last >= GAP
            or SENTENCE_END.search(words.words[i].text)
        ):
            out.append((start, i + 1))
            start = i + 1
    return out


def takes(words: Transcript, lang: str | None) -> tuple[list[dict], list[dict]]:
    """Phrases said twice: the earlier takes to cut, and the pairs to ask the person about."""
    runs = phrases(words)
    cut: list[dict] = []
    ask: list[dict] = []
    for i, run in enumerate(runs):
        for later in runs[i + 1 : i + 1 + NEAR]:
            verdict, differences = compare(words.text(*run), words.text(*later), lang)
            pair = {**_named(words, run), "again": _named(words, later)}
            if verdict == "repeat":
                cut.append(pair)
                break
            if verdict == "ask":
                ask.append({**pair, "differ": [list(change) for change in differences]})
    gone = {take["from"] for take in cut}
    ask = [pair for pair in ask if pair["from"] not in gone and pair["again"]["from"] not in gone]
    return cut, ask


def _named(words: Transcript, run: tuple[int, int]) -> dict:
    first, last = words.words[run[0]], words.words[run[1] - 1]
    return {"from": first.id, "to": last.id, "text": words.text(*run)}


def offer(source_id: str, words: Transcript, lang: str | None) -> dict:
    """A ready batch of edits for one source, and what the code would not decide by itself."""
    cut, ask = takes(words, lang)
    whole = {"from": words.words[0].id, "to": words.words[-1].id}
    edits: list[dict] = [{"op": "add_clip", "src": source_id, "after": "end", **whole}]
    # From the end, so that what is left at the beginning is still the new clip.
    for take in reversed(cut):
        why = f"said again in {take['again']['from']}..{take['again']['to']}"
        edits.append({"op": "cut", "clip": NEW, "from": take["from"], "to": take["to"], "why": why})
    edits.append({"op": "tighten", "clip": NEW})
    pauses = [
        after.first - before.last
        for before, after in zip(words.words, words.words[1:], strict=False)
        if after.first - before.last > PAUSE
    ]
    return {
        "edits": edits,
        "cut": cut,
        "ask": ask,
        "pauses": len(pauses),
        "pauses_seconds": round(sum(pauses) / FPS, 1),
    }
