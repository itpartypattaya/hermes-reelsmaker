"""A brand is given once: its colours, fonts and rules, and the way in from it-reelsmaker."""

import json
import struct

import pytest

from reelsmaker import brand, fonts, jobs, render
from reelsmaker.project import Project

GREEN = {"primary": "#1F6F5C", "accent": "#F4C95D"}


@pytest.fixture
def home(root):
    """The data folder of the plugin: `projects` and `brands` stand in it."""
    (root / "projects").mkdir(parents=True)
    return root


@pytest.fixture
def folder(tmp_path):
    """A brand of it-reelsmaker, in its own form. The tea house is made up."""
    place = tmp_path / "Чайная"
    (place / "assets").mkdir(parents=True)
    data = {
        "_comment": "made up",
        "schema": 2,
        "slug": "kettle",
        "name": "Kettle & Fern",
        "voice": "calm, no loud promises",
        "tagline": "",
        "colors": {**GREEN, "light": "#FFFFFF", "extra": {"muted": "#889988"}},
        "fonts": {
            "heading": {"family": "Manrope", "weights": [600, 800], "source": "google"},
            "body": {"family": "Inter", "weights": [700], "source": "google"},
        },
        "logos": {"on_dark": "assets/logo.svg", "on_light": "assets/⟨logo⟩.png"},
        "forbidden_words": ["гарантия", "⟨YOURS⟩"],
        "cta": {"site": "kettle.example", "handle": "⟨handle⟩"},
        "rules": "rules.md",
    }
    (place / "brand.json").write_text(json.dumps(data), encoding="utf-8")
    (place / "rules.md").write_text("Не ставить текст поверх чая.\n", encoding="utf-8")
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><rect width="9"/></svg>'
    (place / "assets" / "logo.svg").write_text(svg, encoding="utf-8")
    return place


def tiny_font(letters: str) -> bytes:
    """A font file with its table of letters, form 4, and the names of the other tables."""
    codes = sorted(map(ord, letters))
    count = len(codes) + 1
    ends, starts = [*codes, 0xFFFF], [*codes, 0xFFFF]
    shifts = [(i + 1 - code) & 0xFFFF for i, code in enumerate(codes)] + [1]
    body = struct.pack(f">{count}H", *ends) + b"\0\0" + struct.pack(f">{count}H", *starts)
    body += struct.pack(f">{count}H", *shifts) + struct.pack(f">{count}H", *[0] * count)
    table = struct.pack(">7H", 4, 14 + len(body), 0, 2 * count, 0, 0, 0) + body
    cmap = struct.pack(">HHHHL", 0, 1, 3, 1, 12) + table
    tables = [b"cmap", b"glyf", b"head", b"hhea", b"hmtx", b"maxp"]  # the rest are only named
    head = b"\x00\x01\x00\x00" + struct.pack(">4H", len(tables), 0, 0, 0)
    start = 12 + 16 * len(tables)
    rows = [struct.pack(">4sLLL", tag, 0, start, len(cmap)) for tag in tables]
    return head + b"".join(rows) + cmap


# --- making one ---


def test_a_brand_is_made_changed_and_becomes_that_of_new_reels(home):
    made = brand.save(home, "kettle", {"name": "Kettle & Fern", "colors": GREEN})
    assert made["default"] is True
    brand.save(home, "kettle", {"colors": {"accent": "#FFFFFF"}, "cta": {"text": "Заходите"}})
    now = brand.load(home, "kettle")
    assert now["colors"] == {"primary": "#1F6F5C", "accent": "#FFFFFF"}
    assert now["cta"] == {"text": "Заходите"}
    brand.save(home, "kettle", {"cta": None})
    assert "cta" not in brand.load(home, "kettle")


@pytest.mark.parametrize(
    "bad",
    [
        {"colors": {"primary": "green"}},
        {"colors": {"primary": "#1F6F5C", "second": "#000000"}},
        {"colour": {}},
        {"layout": "split"},
        {"fonts": {"heading": "assets/../../secret.ttf"}},
        {"fonts": {"title": "x.ttf"}},
    ],
    ids=str,
)
def test_a_wrong_field_is_refused_and_the_brand_stays(home, bad):
    brand.save(home, "kettle", {"colors": GREEN})
    before = brand.load(home, "kettle")
    with pytest.raises(brand.BadBrand):
        brand.save(home, "kettle", bad)
    assert brand.load(home, "kettle") == before


@pytest.mark.parametrize("slug", ["../kettle", "Чайная", "", "a/b"])
def test_the_name_of_a_brand_cannot_lead_out_of_its_folder(home, slug):
    with pytest.raises(brand.BadBrand):
        brand.save(home, slug, {"colors": GREEN})


def test_letters_take_the_ink_that_reads_on_their_field(home):
    dark = brand.complete({"primary": "#10202A", "accent": "#F4C95D"})
    assert dark["text_on_primary"] == "#FFFFFF"
    assert brand.contrast(dark["text_on_accent"], "#F4C95D") > 7
    shown = brand.save(home, "pale", {"colors": {"accent": "#F4C95D", "text_on_accent": "#FFFFFF"}})
    assert "#FFFFFF on #F4C95D" in shown["hard_to_read"][0]


def test_a_rule_is_remembered_once(home):
    brand.save(home, "kettle", {"colors": GREEN})
    brand.add_rule(home, "kettle", "Никаких восклицательных\nзнаков")
    brand.add_rule(home, "kettle", "Никаких восклицательных знаков")
    assert brand.rules(home, "kettle") == "- Никаких восклицательных знаков\n"


# --- fonts and logos ---


def test_the_letters_of_a_font_are_read_from_the_file(tmp_path):
    (tmp_path / "latin.ttf").write_bytes(tiny_font("Kettle 123"))
    assert fonts.missing(tmp_path / "latin.ttf", "Kettle Чай 13") == "Чай"
    assert fonts.missing(brand.INTER, "Чай с молоком — 150 ฿, “ok” ₽") in ("", "฿")
    assert fonts.missing(brand.INTER, "ชา 😀") == "ชา😀"


@pytest.mark.parametrize("content", [b"", b"wOF2" + b"\0" * 60, tiny_font("ab")[:40], b"\0" * 99])
def test_a_file_that_is_not_a_font_is_refused(home, tmp_path, content):
    (tmp_path / "x.ttf").write_bytes(content)
    with pytest.raises(brand.BadBrand, match="cannot be used as a font"):
        brand.save(home, "kettle", {"fonts": {"heading": str(tmp_path / "x.ttf")}})
    assert brand.names(home) == []


def test_a_font_is_copied_and_goes_by_a_name_of_its_own(home, tmp_path):
    (tmp_path / "Inter.ttf").write_bytes(tiny_font("abc"))
    brand.save(home, "kettle", {"fonts": {"heading": str(tmp_path / "Inter.ttf")}})
    (tmp_path / "Inter.ttf").unlink()
    look = brand.Look(Project.create(home / "projects", by="agent"), "kettle")
    assert look.fonts["heading"].exists() and look.fonts["body"] == look.fonts["heading"]
    assert brand.family(look.fonts["heading"]) != "Inter", "not the Inter of the machine"


@pytest.mark.parametrize(
    "svg",
    ["<html>", "<svg><script>alert(1)</script></svg>", '<!DOCTYPE x [<!ENTITY a "b">]><svg/>'],
)
def test_a_logo_that_is_more_than_a_picture_is_refused(home, tmp_path, svg):
    (tmp_path / "logo.svg").write_text(svg)
    with pytest.raises(brand.BadBrand, match="plain SVG"):
        brand.save(home, "kettle", {"logos": {"on_dark": str(tmp_path / "logo.svg")}})


# --- import ---


def test_a_folder_of_it_reelsmaker_comes_in(home, folder):
    came = brand.take_folder(home, folder)
    assert (came["brand"], came["name"], came["colors"]["primary"]) == (
        "kettle",
        "Kettle & Fern",
        "#1F6F5C",
    )
    assert came["contacts"] == ["kettle.example"], "marks of the template are not contacts"
    assert came["forbidden_words"] == ["гарантия"]
    assert any("Manrope" in line for line in came["left_out"])
    assert "fonts" not in came or "heading" not in came["fonts"]
    logo = came["logos"]["on_dark"]
    assert (home / "brands" / "kettle" / logo).exists()


def test_the_font_is_found_in_the_folder_by_its_name(home, folder):
    (folder / "assets" / "Manrope-ExtraBold.ttf").write_bytes(tiny_font("abc"))
    came = brand.take_folder(home, folder)
    assert came["fonts"]["heading"].endswith(".ttf")
    assert came["left_out"] == []


def test_imported_rules_wait_for_a_yes(home, folder):
    came = brand.take_folder(home, folder)
    assert (came["rules"], came["rules_waiting_for_a_yes"]) == (
        "",
        "Не ставить текст поверх чая.\n",
    )
    brand.accept_rules(home, "kettle")
    assert "поверх чая" in brand.show(home, "kettle")["rules"]
    assert "rules_waiting_for_a_yes" not in brand.show(home, "kettle")
    again = brand.take_folder(home, folder)
    assert "rules_waiting_for_a_yes" not in again, "the same rules are not asked about twice"


@pytest.mark.parametrize("bad", [{"layout": "sideways"}, {"style": {"kind": "plate"}}])
def test_one_wrong_field_does_not_cost_the_whole_brand(home, folder, bad):
    """it-reelsmaker and people who write by hand may say there what we do not know."""
    data = json.loads((folder / "brand.json").read_text(encoding="utf-8"))
    (folder / "brand.json").write_text(json.dumps({**data, **bad}), encoding="utf-8")
    came = brand.take_folder(home, folder)
    assert came["colors"]["primary"] == "#1F6F5C"
    (field,) = bad
    assert field not in came
    assert any(field in line for line in came["left_out"]), "and the person hears of it"


def test_importing_again_keeps_what_the_folder_says_nothing_of(home, folder):
    """A new logo has come, and the address given in the chat would be gone from the final card."""
    brand.take_folder(home, folder)
    said = {"contacts": ["Garden Street, 5"], "forbidden_words": ["дёшево"]}
    brand.save(home, "kettle", said)
    data = json.loads((folder / "brand.json").read_text(encoding="utf-8"))
    for silent in ({"cta": {"handle": "⟨handle⟩"}, "forbidden_words": ["⟨YOURS⟩"]}, {"cta": {}}):
        now = {k: v for k, v in data.items() if k != "forbidden_words"} | silent
        (folder / "brand.json").write_text(json.dumps(now), encoding="utf-8")
        came = brand.take_folder(home, folder)
        assert {name: came.get(name) for name in said} == said


@pytest.mark.parametrize("name", ["../secret.svg", "C:/Windows/win.ini", "/etc/passwd"])
def test_a_folder_cannot_name_a_file_outside_of_it(home, folder, name):
    (folder.parent / "secret.svg").write_text("<svg/>")
    data = json.loads((folder / "brand.json").read_text(encoding="utf-8"))
    data["logos"] = {"on_dark": name}
    (folder / "brand.json").write_text(json.dumps(data), encoding="utf-8")
    came = brand.take_folder(home, folder)
    assert "logos" not in came or not came["logos"]
    assert any(name in line for line in came["left_out"])


@pytest.mark.parametrize("content", ["", "[]", "{", '{"colors": {"primary": 5}, "fonts": 7}'])
def test_a_damaged_brand_json_is_answered_in_words(home, folder, content):
    (folder / "brand.json").write_text(content, encoding="utf-8")
    if "colors" in content:
        assert "primary" in str(brand.take_folder(home, folder)["left_out"])
    else:
        with pytest.raises(brand.BadBrand):
            brand.take_folder(home, folder)


# --- in a reel ---


@pytest.fixture
def branded(home, folder, talk):
    """The same talk, in a project that stands where a brand can be found."""
    brand.take_folder(home, folder)
    talk.project.folder.rename(home / "projects" / talk.project.id)
    talk.project = Project.open(home / "projects", talk.project.id)
    talk.edit({"op": "set", "brand": "kettle"})
    return talk


def test_the_reel_is_drawn_in_the_colours_of_its_brand(branded):
    stage = render.stage_of(branded.project, branded.reel)
    assert stage["brand"]["accent"] == "#F4C95D"
    assert stage["fonts"] == {"heading": "Inter", "body": "Inter"}
    branded.edit({"op": "set", "brand": None})
    assert render.stage_of(branded.project, branded.reel)["brand"]["accent"] == "#FFFFFF"


def test_what_the_reel_says_goes_before_the_brand(home, branded):
    brand.save(home, "kettle", {"layout": "framed", "style": "none"})
    stage = render.stage_of(branded.project, branded.reel)
    assert "frame" in stage and "captions" not in stage
    branded.edit({"op": "set", "layout": "full", "style": "plate"})
    stage = render.stage_of(branded.project, branded.reel)
    assert "frame" not in stage and "captions" in stage


def test_a_new_colour_makes_the_old_video_outdated(home, branded):
    def name() -> str:
        return jobs.result_path(branded.project, "draft", branded.reel).name

    before = name()
    brand.add_rule(home, "kettle", "Тихо")
    assert name() == before, "a rule changes nothing on the screen"
    brand.save(home, "kettle", {"colors": {"accent": "#FFFFFF"}})
    assert name() != before


def test_the_brand_of_one_person_does_not_dress_the_reels_of_another(home):
    """Two people write to one bot: the second got the closing words and the phone of the first."""
    brand.save(home, "kettle", {"colors": GREEN}, "telegram:1")
    assert brand.default(home, "telegram:1") == "kettle"
    assert brand.default(home, "telegram:2") == ""
    assert brand.default(home) == "kettle", "whoever is signed in to Hermes sees everything"
    brand.save(home, "tea", {"colors": GREEN}, "telegram:2")
    assert brand.default(home, "telegram:2") == "tea"
    assert brand.default(home, "telegram:1") == "kettle"

    brand.make_default(home, "tea")  # the owner of Hermes chooses one for everybody
    assert brand.default(home, "telegram:3") == "tea"
    assert brand.default(home, "telegram:1") == "kettle"
    brand.remove(home, "kettle")
    assert brand.default(home, "telegram:1") == "tea"


def test_the_first_brand_a_person_saves_dresses_their_own_reels(home):
    """It was saved beside the one of the owner of Hermes, and the reels went on wearing that."""
    brand.save(home, "kettle", {"colors": GREEN})
    shown = brand.save(home, "tea", {"colors": GREEN}, "telegram:1")
    assert shown["default"] and brand.default(home, "telegram:1") == "tea"
    assert brand.default(home) == "kettle"
    brand.save(home, "cup", {"colors": GREEN}, "telegram:1")
    assert brand.default(home, "telegram:1") == "tea", "a second one waits to be chosen"


def test_a_change_of_a_brand_does_not_choose_it(home):
    """One colour of the brand of a client was put right from a phone, and all reels wore it."""
    brand.save(home, "kettle", {"colors": GREEN})
    brand.save(home, "client", {"colors": GREEN})
    brand.save(home, "client", {"contacts": ["Garden Street, 5"]}, "telegram:1")
    assert brand.default(home, "telegram:1") == brand.default(home) == "kettle"


def test_the_owner_of_hermes_does_not_wear_the_brand_of_a_guest(home):
    brand.save(home, "tea", {"colors": GREEN}, "telegram:1")
    assert brand.default(home) == "tea", "one person, now in a messenger, now at the computer"
    brand.save(home, "cup", {"colors": GREEN}, "telegram:2")
    assert brand.default(home) == "", "which of the two is theirs nobody can tell"
    brand.save(home, "kettle", {"colors": GREEN})
    assert brand.default(home) == "kettle"


def test_a_new_brand_under_an_old_name_is_nobodys_choice(home):
    brand.save(home, "kettle", {"colors": GREEN}, "telegram:1")
    brand.save(home, "tea", {"colors": GREEN}, "telegram:2")
    brand.remove(home, "kettle")
    brand.save(home, "kettle", {"colors": GREEN}, "telegram:3")
    assert brand.default(home, "telegram:1") == "", "theirs was removed, this is of somebody else"
    assert brand.default(home, "telegram:2") == "tea"


def test_a_brand_of_our_own_moves_to_another_machine_whole(home, tmp_path):
    fields = {"colors": GREEN, "contacts": ["Garden Street, 5", "kettle.example"]}
    fields["words"] = {"KettlePro": ["kettle pro", "kettel pro"]}
    brand.save(home, "kettle", fields)
    there = tmp_path / "another machine"
    came = brand.take_folder(there, home / "brands" / "kettle")
    moved = brand.load(there, came["brand"])
    assert (moved["contacts"], moved["words"]) == (fields["contacts"], fields["words"])


@pytest.mark.parametrize("name", ["aux", "con", "nul", "prn", "com1", "lpt9"])
def test_a_name_that_windows_keeps_for_itself_is_refused(home, name):
    with pytest.raises(brand.BadBrand, match="Windows"):
        brand.folder(home, name)
    assert brand.folder(home, f"{name}-tea").name == f"{name}-tea"


def test_a_default_brand_of_the_alpha_is_still_the_default(home):
    brand.save(home, "kettle", {"colors": GREEN})
    (home / "brands" / "default").write_bytes(b"kettle")
    assert brand.default(home) == brand.default(home, "telegram:1") == "kettle"


def test_a_reel_outlives_its_brand(home, branded):
    brand.remove(home, "kettle")
    look = brand.Look(branded.project, "kettle")
    assert "no brand kettle" in look.trouble
    assert render.stage_of(branded.project, branded.reel)["brand"]["accent"] == "#FFFFFF"
