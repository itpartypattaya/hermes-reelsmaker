"""An invented reel about coffee: moving pictures drawn by code, words with their time.

Every frame of a source carries its number twice: in figures for the eye and as 12 blocks at the
bottom for the checks (white is 1, the first block is the highest bit).
"""

from __future__ import annotations

import hashlib
import importlib
import json
import subprocess
from pathlib import Path

SIZE = (270, 480)
SPEECH = (
    "Кофе дома горчит не из-за зёрен. Три ошибки делают почти все. "
    "Первая: кипяток. Сто градусов обжигают молотый кофе, возьми девяносто три. э-э девяносто. "
    "Вторая: помол. Слишком мелкий горчит, слишком крупный кислит. "
    "Третья: старый кофе. Смотри на дату обжарки, а не на срок годности. "
    "Исправь одно, и разницу заметишь уже завтра."
).split()
BRIEF = (
    "Смонтируй ролик про кофе. В начале фото зёрен. Убери паузы и повторы, сделай не длиннее "
    "40 секунд. Когда говорю про помол, покажи мельницу. Музыку тише к концу. "
    "И как в прошлый раз."
)


def film(path: Path, frames: int, colour: tuple, person: bool) -> None:
    from PIL import Image, ImageDraw, ImageFont

    w, h = SIZE
    font = ImageFont.load_default(size=22)
    command = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    command += ["-s", f"{w}x{h}", "-r", "30", "-i", "pipe:0", "-g", "30", "-pix_fmt", "yuv420p"]
    command += ["-preset", "ultrafast", "-crf", "20", str(path)]
    run = subprocess.Popen(command, stdin=subprocess.PIPE)
    back = Image.new("RGB", SIZE)
    draw = ImageDraw.Draw(back)
    for y in range(h):
        shade = 0.55 + 0.45 * y / h
        draw.line([(0, y), (w, y)], fill=tuple(int(part * shade) for part in colour))
    for frame in range(frames):
        page = back.copy()
        draw = ImageDraw.Draw(page)
        sway = abs(frame % 60 - 30) // 3
        if person:
            draw.ellipse((85 + sway, 130, 185 + sway, 250), fill="#e8c3a0")
            draw.rounded_rectangle((55, 262, 215, 520), 40, fill="#2f4858")
            mouth = 6 + frame % 9
            draw.ellipse((120 + sway, 210, 150 + sway, 210 + mouth), fill="#7a3b3b")
        else:
            draw.ellipse((55, 160, 215, 320), fill="#4a3426")
            draw.arc((70, 175, 200, 305), frame * 6, frame * 6 + 120, fill="#d9b38c", width=12)
        draw.text((8, 8), str(frame), font=font, fill="#ffffff")
        for bit in range(12):
            on = frame >> (11 - bit) & 1
            box = (45 + bit * 15, 440, 45 + bit * 15 + 14, 455)
            draw.rectangle(box, fill="#ffffff" if on else "#000000")
        run.stdin.write(page.tobytes())
    run.stdin.close()
    if run.wait():
        raise RuntimeError("ffmpeg could not make the material")


def photo(path: Path) -> None:
    from PIL import Image, ImageDraw

    page = Image.new("RGB", SIZE, "#6b4a2f")
    draw = ImageDraw.Draw(page)
    for i in range(140):
        x, y = i * 73 % 270, i * 131 % 480
        draw.ellipse((x - 16, y - 11, x + 16, y + 11), fill="#3b2414", outline="#8a6240")
        draw.line((x - 12, y, x + 12, y), fill="#8a6240", width=2)
    page.save(path)


def brand(core_project, home: Path, material: Path) -> str:
    """An invented coffee shop: its colours, and a logo that has to find its place on the card."""
    logo = material / "logo.svg"
    logo.write_text(
        "<svg xmlns='http://www.w3.org/2000/svg' width='300' height='100'>"
        "<rect width='300' height='100' rx='50' fill='#e8b04a'/></svg>"
    )
    module = importlib.import_module(core_project.__module__.replace(".project", ".brand"))
    colours = {"primary": "#2f4858", "accent": "#e8b04a"}
    fields = {"name": "Кофе рядом", "colors": colours, "logos": {"on_dark": str(logo)}}
    module.save(home, "coffee", fields)
    return "coffee"


def build(core_project, edit, root: Path, material: Path, plain: bool = False) -> str:
    """A reel with everything the Studio can show; the material is made once and copied.

    `plain`: without titles and music, for an engine that cannot make them yet."""
    material.mkdir(parents=True, exist_ok=True)
    made = {
        "talk.mp4": lambda path: film(path, 720, (96, 128, 150), True),
        "mill.mp4": lambda path: film(path, 120, (120, 92, 70), False),
        "beans.png": photo,
    }
    for name, make in made.items():
        if not (material / name).exists():
            draft = material / f"part-{name}"
            make(draft)
            draft.replace(material / name)

    project = core_project.create(root, by="agent", lang="ru")
    (project.folder / "sources").mkdir()
    sources = []
    for name, facts in (
        ("talk.mp4", {"kind": "video", "frames": 720}),
        ("mill.mp4", {"kind": "video", "frames": 120}),
        ("beans.png", {"kind": "photo"}),
    ):
        content = (material / name).read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        file = f"sources/{digest[:12]}{Path(name).suffix}"
        (project.folder / file).write_bytes(content)
        sources.append({"op": "add_source", "file": file, "sha256": digest, **facts})
    at, words = 0.3, []
    for word in SPEECH:
        long = 0.12 + 0.035 * len(word)
        words.append((word, round(at, 3), round(at + long, 3)))
        at += long + (0.55 if word[-1] in ".:" else 0.06)
    sources[0]["transcript"] = project.write_transcript(words)

    def change(*edits, by="agent"):
        return edit(project, project.load().rev, by, list(edits))

    def find(text: str) -> tuple[str, str]:
        run = text.split()
        at = next(i for i in range(len(SPEECH)) if SPEECH[i : i + len(run)] == run)
        return f"w{at + 1}", f"w{at + len(run)}"

    def span(clip: str, text: str) -> dict:
        first, last = find(text)
        return {"clip": clip, "from": first, "to": last}

    change(*sources, {"op": "add_brief", "text": BRIEF})
    whole = {"from": "w1", "to": f"w{len(SPEECH)}"}
    change({"op": "add_clip", "src": "s1", **whole, "after": "end"})
    change({"op": "cut", **span("c1", "э-э девяносто."), "why": "retake"})
    change({"op": "cut", **span("c1", "Три ошибки делают почти все."), "why": "words"})
    clips = project.load().data["clips"]
    first, middle, last = (clip["id"] for clip in clips)
    beans = change({"op": "add_clip", "src": "s3", "out": 45, "after": "start"})
    beans = beans["changes"][0]["clip"]
    mill = {"op": "add_insert", "src": "s2", "in": 0, "out": 75}
    hook = {"op": "add_scene", "type": "hook", "props": {"text": "Почему ваш кофе\nвсегда горчит"}}
    if plain:
        change({**mill, "at": span(last, "помол. Слишком мелкий горчит,")})
        return project.id
    change(
        {**mill, "at": span(last, "помол. Слишком мелкий горчит,")},
        {**hook, "at": span(first, "Кофе дома горчит не из-за")},
        {"op": "add_scene", "type": "cta", "at": "end", "props": {"text": "Сохрани\nрецепт"}},
        {"op": "set", "music": {"file": "sources/guitar.mp3", "level": -22}},
        {"op": "set", "brand": brand(core_project, root.parent, material)},
    )
    quotes = (
        ("В начале фото зёрен", "code", "done", {"by": [beans]}),
        ("Убери паузы и повторы", "code", "done", {}),
        ("не длиннее 40 секунд", "code", "done", {}),
        ("Когда говорю про помол, покажи мельницу", "look", "done", {"by": ["i1"]}),
        (
            "Музыку тише к концу",
            "code",
            "failed",
            {"why": "У музыки одна громкость на весь ролик."},
        ),
    )
    change(
        *(
            {"op": "add_task", "quote": quote, "check": check, "state": state, **more}
            for quote, check, state, more in quotes
        )
    )
    change({"op": "change_scene", "scene": "g1", "props": {"text": "Почему кофе\nгорчит"}})
    (project.folder / "analysis").mkdir()
    unsure = [find("помол.")[0], find("обжарки,")[0]]
    path = project.folder / "analysis" / "s1.json"
    path.write_text(
        json.dumps(
            {
                "sha256": sources[0]["sha256"],
                "unsure": [[word, 0.4] for word in unsure],
                "other": [[unsure[0], 1, "помолы."]],
            }
        ),
        encoding="utf-8",
    )
    unclear = {"sha256": sources[1]["sha256"], "words": 0, "speech": [[0.5, 2.0]]}
    path.with_name("s2.json").write_text(json.dumps(unclear), encoding="utf-8")
    return project.id
