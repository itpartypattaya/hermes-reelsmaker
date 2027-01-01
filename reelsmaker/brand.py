"""Brands: the look and the rules that are given once and hold for every new reel.

    brands/<slug>/brand.json     colours, fonts, logos, the closing words, what is not said
    brands/<slug>/rules.md       rules in the person's words; "remember for the brand" adds a line
    brands/<slug>/new-rules.md   rules of an imported folder, until the person agrees to them
    brands/<slug>/assets/        copies of the fonts and logos, named by their content
    brands/default               the brand of new reels

A reel names its brand, and what the reel itself says goes first. Fonts and pictures of the person
are opened only by `save` and `take_folder`, which run in a process of their own, see `__main__`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import time
import xml.etree.ElementTree as xml
from pathlib import Path
from typing import Any

from . import schema
from .fonts import BadFont, letters
from .project import Project, ProjectError, _patiently, _write
from .schema import Invalid

INTER = Path(__file__).resolve().parent / "stage" / "fonts" / "InterVariable.ttf"
# Without a brand: dark letters on a white plate, readable over anything.
PLAIN = {
    "primary": "#16181D",
    "accent": "#FFFFFF",
    "light": "#FFFFFF",
    "text_on_primary": "#FFFFFF",
    "text_on_accent": "#16181D",
}
INK, PAPER = "#16181D", "#FFFFFF"
FONTS = {".ttf", ".otf"}
LOGOS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
LARGEST = 12 << 20  # bytes of a font or a logo
LOGO_BOX = (800, 400)
RULES = 20_000  # letters
KEPT = re.compile(r"aux|con|nul|prn|(com|lpt)[0-9]")  # no folder of Windows is called so


class BadBrand(ProjectError):
    code = "bad_brand"


def _short(value: Any, where: str) -> None:
    schema.text(value, where)
    if len(value) > 300:
        raise Invalid(f"{where}: too long, 300 letters at most")


def _said_so(value: Any, where: str) -> None:
    """{as it is written: [as it is heard, ...]}, the words of this person."""
    schema.obj(value, where)
    if len(value) > 300:
        raise Invalid(f"{where}: 300 words at most")
    for written, heard in value.items():
        _short(written, where)
        if not written.strip():
            raise Invalid(f"{where}: a word has no letters")
        schema.list_of(_short)(heard, f"{where}.{written}")


colour = schema.matching(r"#[0-9a-fA-F]{6}", "a colour like #1F6F5C")
COLOURS = schema.shape({}, dict.fromkeys(PLAIN, colour))
_FILES = {
    "fonts": schema.shape({}, dict.fromkeys(("heading", "body"), schema.inner_path)),
    "logos": schema.shape({}, dict.fromkeys(("on_dark", "on_light"), schema.inner_path)),
}
_WORDS = {
    "name": _short,
    "description": _short,
    "voice": _short,
    "layout": schema.LAYOUT,
    "style": schema.one_of("plate", "none"),
    "cta": schema.shape({}, {"text": schema.lines(4), "small": schema.lines(2)}),
    "contacts": schema.list_of(_short),
    "forbidden_words": schema.list_of(_short),
    "words": _said_so,
}
BRAND = schema.shape({"name": _short, "colors": COLOURS}, {**_WORDS, **_FILES})


# --- reading ----------------------------------------------------------------------------------


def home_of(project: Project) -> Path:
    """`projects` stands in the data folder of the plugin, and `brands` beside it."""
    return project.folder.parent.parent


def folder(home: Path, slug: str) -> Path:
    try:
        schema.name(slug, "brand")
    except Invalid as error:
        raise BadBrand(str(error)) from error
    if slug == "default":  # the file beside the brands that names the one of new reels
        raise BadBrand("A brand cannot be called default, give it a name of its own.")
    if KEPT.fullmatch(slug):  # on any machine: a brand is carried from one to another
        raise BadBrand(f"Windows keeps the name {slug} for itself, take a longer one.")
    return home / "brands" / slug


def load(home: Path, slug: str) -> dict:
    path = folder(home, slug) / "brand.json"
    if not path.exists():
        raise BadBrand(f"There is no brand {slug}.")
    try:
        data = json.loads(_patiently(path.read_bytes).decode("utf-8"))
        BRAND(data, slug)
        return data
    except ValueError as error:
        raise BadBrand(f"The brand {slug} cannot be read: {error}") from error


def names(home: Path) -> list[str]:
    return sorted(path.parent.name for path in (home / "brands").glob("*/brand.json"))


def _defaults(home: Path) -> dict[str, str]:
    """{who chose it: the brand of their new reels}, the last choice last. The one of "" was made
    by somebody signed in to Hermes. In the file: a line for each, the brand, a tab, the person."""
    path = home / "brands" / "default"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    known = names(home)
    rows = [line.strip().partition("\t") for line in lines]
    return {owner: slug for slug, _, owner in rows if slug in known}


def default(home: Path, owner: str = "") -> str:
    """The brand of new reels, or "". In a messenger the choice of one person does not dress the
    reels of another; that of the owner of Hermes is for everybody who has made none."""
    chosen = _defaults(home)
    if owner:
        return chosen.get(owner) or chosen.get("", "")
    # One person writes from a phone and opens the Studio at the computer. Of two nobody can tell
    # whose brand the one at the computer wants.
    return chosen.get("") or (next(iter(chosen.values())) if len(chosen) == 1 else "")


def rules(home: Path, slug: str, waiting: bool = False) -> str:
    path = folder(home, slug) / ("new-rules.md" if waiting else "rules.md")
    return path.read_text(encoding="utf-8")[:RULES] if path.exists() else ""


class Look:
    """What a reel is drawn with. A brand that is gone or damaged is replaced by plain letters,
    and `trouble` says so."""

    def __init__(self, project: Project, slug: str | None):
        self.trouble = ""
        self.data: dict = {"name": "", "colors": {}}
        self.place = home_of(project)
        if slug:
            try:
                self.data = load(self.place, slug)
                self.place = folder(self.place, slug)
            except BadBrand as error:
                self.trouble = f"{error} The reel is drawn without it."
        self.colors = complete(self.data["colors"])
        self.fonts = {role: self._font(role) for role in ("heading", "body")}

    def _font(self, role: str) -> Path:
        fonts = self.data.get("fonts", {})
        name = fonts.get(role) or fonts.get("heading" if role == "body" else "body")
        if not name:
            return INTER
        path = self.place / name
        if path.exists():
            return path
        self.trouble = self.trouble or "A font of the brand is gone, Inter is used instead."
        return INTER

    def logo(self, on: str) -> str:
        """The logo for a field of this colour, as a data address; "" when there is none."""
        logos = self.data.get("logos", {})
        kind = "on_dark" if luminance(on) < 0.35 else "on_light"
        name = logos.get(kind)  # not the other one: white on white is worse than nothing
        path = self.place / name if name else None
        if path is None or not path.exists():
            return ""
        what = "svg+xml" if path.suffix == ".svg" else "png"
        return f"data:image/{what};base64,{base64.b64encode(path.read_bytes()).decode()}"

    def mark(self) -> str:
        """Changes with anything that is drawn: a reel made before that is no longer current.
        Fonts and logos are named by their content, so the names are enough."""
        drawn = [self.colors, self.data.get("fonts"), self.data.get("logos")]
        drawn += [self.data.get("layout"), self.data.get("style")]
        return hashlib.sha256(json.dumps(drawn, sort_keys=True).encode()).hexdigest()


def layout_of(project: Project, reel: Any, look: Look | None = None) -> str:
    """What the reel says itself goes before its brand."""
    if named := reel.data.get("layout"):
        return named
    return (look or Look(project, reel.data.get("brand"))).data.get("layout") or "full"


def stamp(project: Project, slug: str | None) -> str:
    """Changes with every change of the brand, its rules too."""
    if not slug:
        return ""
    place = home_of(project) / "brands" / slug
    files = [path for name in ("brand.json", "rules.md") if (path := place / name).exists()]
    return ".".join(str(path.stat().st_mtime_ns) for path in files)


def family(path: Path) -> str:
    """The name a font goes by on the page. Ours alone, so that a font of the same name installed
    on the machine is never taken instead."""
    return "Inter" if path == INTER else f"brand-{path.stem}"


# --- colours ----------------------------------------------------------------------------------


def luminance(value: str) -> float:
    parts = [int(value[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    dark, light = sorted((luminance(a), luminance(b)))
    return (light + 0.05) / (dark + 0.05)


def complete(given: dict) -> dict:
    """The colours that were not named: letters take the ink that reads best on their field."""
    out = {**PLAIN, **given}
    for field in ("primary", "accent"):
        if f"text_on_{field}" not in given:
            inks = (out["light"], INK, PAPER)
            best = max(inks, key=lambda ink: contrast(ink, out[field]))
            readable = contrast(inks[0], out[field]) >= 4.5
            out[f"text_on_{field}"] = inks[0] if readable else best
    return out


def mark_of(colors: dict) -> tuple[str, str]:
    """What the word that is said now and the accent of a hook stand on, and their letters: the
    other pair of the brand. When it is hardly seen on the plate or hard to read, dark or light."""
    field, ink = colors["primary"], colors["text_on_primary"]
    if contrast(field, ink) >= 4.5 and contrast(field, colors["accent"]) >= 2:
        return field, ink
    return max((INK, PAPER), (PAPER, INK), key=lambda pair: contrast(pair[0], colors["accent"]))


def pale(colors: dict) -> list[str]:
    """Pairs of colours that are hard to read."""
    return [
        f"{colors[f'text_on_{field}']} on {colors[field]} has a contrast of "
        f"{contrast(colors[f'text_on_{field}'], colors[field]):.1f}, 4.5 is the least"
        for field in ("primary", "accent")
        if contrast(colors[f"text_on_{field}"], colors[field]) < 4.5
    ]


# --- writing ----------------------------------------------------------------------------------


def files_in(fields: dict) -> list[str]:
    """Paths of the fonts and logos that somebody names for a brand."""
    out = []
    for kind in ("fonts", "logos"):
        given = fields.get(kind) or {}
        if not isinstance(given, dict):
            raise BadBrand(f"{kind}: expected names with paths, got {given!r}")
        out += [str(path) for path in given.values() if path is not None]
    return out


def save(home: Path, slug: str, fields: dict, owner: str = "") -> dict:
    """Make a brand or change it. null removes a field; a font or a logo is given by its path."""
    files_in(fields)
    place = folder(home, slug)
    new = not (place / "brand.json").exists()
    data = {"name": slug, "colors": {}} if new else load(home, slug)
    fields = json.loads(json.dumps(fields))
    for kind, allowed in (("fonts", FONTS), ("logos", LOGOS)):
        for role, path in (fields.get(kind) or {}).items():
            if path is not None:
                fields[kind][role] = _take(place, Path(str(path)), allowed)
    for name, value in fields.items():
        if isinstance(value, dict) and isinstance(data.get(name), dict):
            value = {**data[name], **value}
        if isinstance(value, dict):
            value = {key: each for key, each in value.items() if each is not None}
        data[name] = value
    data = {name: value for name, value in data.items() if value is not None}
    try:
        BRAND(data, slug)
    except Invalid as error:
        raise BadBrand(f"{error}. The brand was not saved.") from error
    place.mkdir(parents=True, exist_ok=True)
    _write(place / "brand.json", data)
    if not default(home, owner) or (new and owner not in _defaults(home)):
        make_default(home, slug, owner)
    return show(home, slug, owner)


def _take(place: Path, path: Path, allowed: set[str]) -> str:
    """Copy a font or a logo into the brand, checked and named by its content."""
    suffix = path.suffix.lower()
    if suffix not in allowed:
        what = "A WOFF is a font for sites: the same one as TTF or OTF is needed." * (
            suffix in (".woff", ".woff2")
        )
        raise BadBrand(f"{path.name}: use {', '.join(sorted(allowed))}. {what}".rstrip())
    if not path.is_file():
        raise BadBrand(f"There is no file {path}.")
    if path.stat().st_size > LARGEST:
        raise BadBrand(f"{path.name} is larger than {LARGEST >> 20} MB.")
    if suffix in FONTS:
        try:
            letters(path)
        except BadFont as error:
            raise BadBrand(f"{path.name} cannot be used as a font: {error}.") from error
        content = path.read_bytes()
    elif suffix == ".svg":
        content = path.read_bytes()
        drawn = content.decode("utf-8", "replace").lower()
        plain = "<!entity" not in drawn and "<script" not in drawn and len(content) <= 1e6
        if not plain or not _is_svg(content):
            raise BadBrand(f"{path.name} is not a plain SVG picture, give the logo as PNG.")
    else:
        content, suffix = _logo(path), ".png"
    name = f"assets/{hashlib.sha256(content).hexdigest()[:12]}{suffix}"
    (place / "assets").mkdir(parents=True, exist_ok=True)
    _put(place / name, content)
    return name


def _put(path: Path, content: bytes) -> None:
    """Whole or not at all; a file that is already so is left alone, a reel may be reading it."""
    if path.exists() and _patiently(path.read_bytes) == content:
        return
    draft = path.with_name(f"{path.name}.{os.getpid()}.part")
    draft.write_bytes(content)
    _patiently(lambda: os.replace(draft, path))


def _is_svg(content: bytes) -> bool:
    """A browser draws nothing at all of a picture with one unclosed tag."""
    try:
        root = xml.fromstring(content)
    except (xml.ParseError, ValueError, LookupError):
        return False
    return root.tag in ("{http://www.w3.org/2000/svg}svg", "svg")


def _logo(path: Path) -> bytes:
    import io

    from PIL import Image, UnidentifiedImageError

    from .media import open_picture

    try:
        with open_picture(path) as opened:
            image = opened.convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise BadBrand(f"{path.name} cannot be opened as a picture: {error}.") from error
    if box := image.getchannel("A").getbbox():  # empty edges would push the logo aside
        image = image.crop(box)
    image.thumbnail(LOGO_BOX)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def make_default(home: Path, slug: str, owner: str = "") -> None:
    load(home, slug)
    chosen = {who: which for who, which in _defaults(home).items() if who != owner} | {owner: slug}
    _choose(home, chosen)


def _choose(home: Path, chosen: dict[str, str]) -> None:
    lines = [f"{which}\t{who}".rstrip() for who, which in chosen.items()]
    if lines:
        _put(home / "brands" / "default", "\n".join(lines).encode())
    else:
        (home / "brands" / "default").unlink(missing_ok=True)


def add_rule(home: Path, slug: str, rule: str) -> None:
    load(home, slug)
    line = " ".join(rule.split())
    if not line or len(line) > 1000:
        raise BadBrand("A rule is one thought in plain words, up to 1000 letters.")
    path = folder(home, slug) / "rules.md"
    before = path.read_text(encoding="utf-8").rstrip() if path.exists() else ""
    if f"- {line}" in before.split("\n"):  # the same command once more
        return
    _put_rules(path, f"{before}\n- {line}\n".lstrip())


def _put_rules(path: Path, text: str) -> None:
    if len(text) > RULES:  # the agent reads that much: what is after it would be kept in vain
        raise BadBrand(f"The rules of the brand are too long, {RULES} letters at most.")
    _put(path, text.encode("utf-8"))


def accept_rules(home: Path, slug: str) -> None:
    """The person has read the rules that came with a folder and agreed to them."""
    waiting = folder(home, slug) / "new-rules.md"
    if not waiting.exists():
        raise BadBrand("No rules are waiting for a yes.")
    path = waiting.with_name("rules.md")
    before = path.read_text(encoding="utf-8").rstrip() if path.exists() else ""
    _put_rules(path, f"{before}\n{waiting.read_text(encoding='utf-8')}".lstrip())
    waiting.unlink()


def show(home: Path, slug: str, owner: str = "") -> dict:
    data = load(home, slug)
    out: dict = {"brand": slug, **data, "colors": complete(data["colors"])}
    out |= {"default": default(home, owner) == slug, "rules": rules(home, slug)}
    if waiting := rules(home, slug, waiting=True):
        out["rules_waiting_for_a_yes"] = waiting
    if problems := pale(out["colors"]):
        out["hard_to_read"] = problems
    return out


# --- a folder made for it-reelsmaker ----------------------------------------------------------


def take_folder(home: Path, source: Path, owner: str = "") -> dict:
    """Import `brand.json` with the files it names, and `rules.md` beside it. Nothing else is read,
    and nothing in the folder is run or followed. Reads the form of it-reelsmaker and our own."""
    source = source.resolve()

    def ours(path: Path) -> bool:
        """A link may lead out of the folder, and only the folder was given to us."""
        return path.is_file() and source in path.resolve().parents

    file = source / "brand.json"
    if not ours(file):
        raise BadBrand(f"There is no brand.json in {source.name}.")
    try:
        given = json.loads(file.read_text(encoding="utf-8-sig"))
        schema.obj(given, "brand.json")
    except ValueError as error:
        raise BadBrand(f"brand.json cannot be read: {error}") from error
    left: list[str] = []
    slug = re.sub(r"[^a-z0-9_-]+", "-", str(given.get("slug") or source.name).lower()).strip("-_")
    slug = slug[:40] or f"brand-{int(time.time())}"
    slug = "my-brand" if slug == "default" else slug

    def words(value: Any) -> str:
        """A text the person has filled in; the marks of an empty template are not one."""
        text = " ".join(value.split()) if isinstance(value, str) else ""
        return "" if "⟨" in text or text.startswith("<") else text[:300]

    def inside(name: Any) -> Path | None:
        if not words(name):
            return None
        path = source / str(name)
        if not ours(path):
            left.append(f"{name}: there is no such file in the folder")
            return None
        return path

    fields: dict = {"name": words(given.get("name")) or slug, "colors": {}}
    colors = given.get("colors") if isinstance(given.get("colors"), dict) else {}
    for name in PLAIN:
        if name in colors:
            fits = isinstance(colors[name], str) and re.fullmatch("#[0-9a-fA-F]{6}", colors[name])
            if fits:
                fields["colors"][name] = colors[name]
            else:
                left.append(f"colour {name}: {colors[name]!r} is not like #1F6F5C")
    for name in ("description", "voice"):
        if words(given.get(name)):
            fields[name] = words(given[name])
    banned = given.get("forbidden_words")
    cta = given.get("cta") if isinstance(given.get("cta"), dict) else {}
    for name, rows in (
        ("forbidden_words", banned if isinstance(banned, list) else []),
        ("contacts", [cta.get("site"), cta.get("handle")]),
    ):
        if said := [row for row in map(words, rows) if row]:  # or what is known already stays
            fields[name] = said
    for name in ("contacts", "words", "layout", "style"):  # those of our own form
        if name in given:
            try:
                _WORDS[name](given[name], name)
                fields[name] = given[name]
            except Invalid as error:
                left.append(str(error))
    if words(cta.get("text")):
        fields["cta"] = {k: words(cta[k]) for k in ("text", "small") if words(cta.get(k))}
    fields["logos"] = {}
    logos = given.get("logos") if isinstance(given.get("logos"), dict) else {}
    for role in ("on_dark", "on_light"):
        if path := inside(logos.get(role)):
            fields["logos"][role] = str(path)
    fields["fonts"] = {}
    fonts = given.get("fonts") if isinstance(given.get("fonts"), dict) else {}
    for role in ("heading", "body"):
        if path := _font_in(source, fonts.get(role), inside, ours, left):
            fields["fonts"][role] = str(path)
    for kind in ("fonts", "logos"):  # one damaged file must not cost the person the whole brand
        for role, path in list(fields[kind].items()):
            try:
                _take(folder(home, slug), Path(path), FONTS if kind == "fonts" else LOGOS)
            except BadBrand as error:
                left.append(str(error))
                del fields[kind][role]
    save(home, slug, fields, owner)
    said = source / "rules.md"
    if ours(said):
        with open(said, encoding="utf-8", errors="replace") as file:
            text = file.read(RULES + 1).strip()
        if len(text) > RULES - 1:
            text = text[: RULES - 1]
            left.append(f"rules.md: only its first {RULES} letters are taken")
        if text and text != rules(home, slug).strip():
            _put(folder(home, slug) / "new-rules.md", (text + "\n").encode("utf-8"))
    elif said.exists():
        left.append("rules.md: it leads out of the folder")
    return {**show(home, slug, owner), "left_out": left}


def _font_in(source: Path, given: Any, inside: Any, ours: Any, left: list[str]) -> Path | None:
    """The file of a font. it-reelsmaker takes most fonts from Google by name; here a file is
    needed, so a font without one is named and Inter is used."""
    if isinstance(given, str):
        return inside(given)
    if not isinstance(given, dict) or not isinstance(given.get("family"), str):
        return None
    if given["family"] == "Inter":
        return None
    files = given.get("files") if isinstance(given.get("files"), list) else []
    # One file serves all sizes: the boldest one, as titles and captions are bold.
    weights = given.get("weights") if isinstance(given.get("weights"), list) else []
    weights = [weight if isinstance(weight, int) else 0 for weight in weights]
    order = sorted(
        range(len(files)), key=lambda i: weights[i] if i < len(weights) else 0, reverse=True
    )
    for i in order:
        if path := inside(files[i]):
            return path
    plain = re.sub(r"[^a-z0-9]", "", given["family"].lower())
    for path in sorted((source / "assets").glob("*")):
        if (
            ours(path)
            and path.suffix.lower() in FONTS
            and plain in re.sub(r"[^a-z0-9]", "", path.stem.lower())
        ):
            return path
    left.append(
        f"font {given['family']}: its file is not in the folder, Inter is used until the person "
        "sends the TTF or OTF"
    )
    return None


def remove(home: Path, slug: str) -> None:
    load(home, slug)
    chosen = {who: which for who, which in _defaults(home).items() if which != slug}
    shutil.rmtree(folder(home, slug))
    _choose(home, chosen)  # or a brand of this name made later would be chosen by nobody
