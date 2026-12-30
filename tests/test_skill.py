"""What the skill tells the agent to write has to be accepted by the code."""

import json
import re
from pathlib import Path

import pytest

from reelsmaker import schema
from reelsmaker.ops import _UNDO, NEW, OPS

SKILL = Path(__file__).resolve().parent.parent / "skills" / "reelsmaker" / "SKILL.md"
TEXT = SKILL.read_text(encoding="utf-8")
EXAMPLES = [found for found in re.findall(r"`([^`]*)`", TEXT) if found.startswith('{"op"')]


@pytest.mark.parametrize("example", EXAMPLES)
def test_an_example_of_the_skill_is_an_edit_the_code_takes(example):
    edit = json.loads(example)
    if edit.get("clip") == NEW:  # the batch puts the id of the added clip here
        edit["clip"] = "c1"
    check = _UNDO if edit["op"] == "undo" else OPS[edit["op"]][1]
    check(edit, edit["op"])
    if edit["op"] == "add_scene":
        schema.scene(edit, "scene")


def test_every_edit_of_the_agent_is_in_the_skill():
    shown = {json.loads(example)["op"] for example in EXAMPLES}
    by_the_tools = {"add_source", "set_transcript", "add_brief"}  # reelsmaker_open and _make do it
    assert set(OPS) - by_the_tools - shown == {"remove_task"}  # rare, and a refusal lists it


def test_the_skill_fits_into_a_conversation():
    """It is read whole into every conversation about a reel."""
    assert len(TEXT.encode()) < 12_000
