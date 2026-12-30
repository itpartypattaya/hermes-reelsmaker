"""Make footage to try the plugin on: two talking videos, a photo, music and an instruction.

    python tools/make_sample.py <folder> [en|ru]

Everything is made up here and nobody is filmed: the figure is drawn, the voice is the one your
system reads aloud with (Windows, macOS, or flite and espeak-ng on Linux). The takes have what
real ones have: a phrase said twice, a long pause, words that do not belong. Needs ffmpeg and
Pillow.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LENGTH = 1.2  # s of silence between phrases, and at both ends
TAKES = {
    "en": {
        "IMG_0001.mp4": [
            "So, is it recording? I think it is.",
            "Three mistakes people make when they buy a kettle.",
            "Three mistakes people make when they buy a tea kettle.",
            "The first mistake is to look at the colour and forget about the handle.",
        ],
        "IMG_0002.mp4": [
            "The second mistake is a lid that falls off when you pour.",
            "The third mistake is to buy a kettle for ten people when you live alone.",
            "Come to our shop on Garden Street, and we will find yours.",
        ],
        "sign": "Garden Street, 5",
        "instruction": "Start with the three mistakes. Drop what does not belong and the repeated "
        "take. Show the photo of the sign when I talk about the shop. Quiet music. At the end: "
        "Come and see us.",
    },
    "ru": {
        "IMG_0001.mp4": [
            "Так, запись идёт? Вроде идёт.",
            "Три ошибки при выборе чайника.",
            "Три ошибки, которые делают при выборе чайника.",
            "Первая ошибка: смотреть на цвет и забыть про ручку.",
        ],
        "IMG_0002.mp4": [
            "Вторая ошибка: крышка, которая падает, когда наливаешь.",
            "Третья ошибка: брать чайник на десять человек, когда живёшь один.",
            "Приходите к нам в магазин на Садовой, подберём ваш.",
        ],
        "sign": "Садовая, 5",
        "instruction": "Начни с трёх ошибок. Лишнее и повторный дубль убери. Фото вывески покажи, "
        "когда говорю про магазин. Тихая музыка. В конце: Приходите в гости.",
    },
}
# The text goes in by a file and never into the command.
WINDOWS = """
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$found = $voice.GetInstalledVoices() | Where-Object {
  $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $env:SAMPLE_LANG }
if (-not $found) { [Console]::Error.WriteLine('no voice'); exit 1 }
$voice.SelectVoice(@($found)[0].VoiceInfo.Name)
$voice.SetOutputToWaveFile($env:SAMPLE_OUT)
$voice.Speak([IO.File]::ReadAllText($env:SAMPLE_TEXT))
$voice.Dispose()
"""
MAC = {"en": "Samantha", "ru": "Milena"}


def run(*command: object, **settings: str) -> None:
    done = subprocess.run(
        [str(part) for part in command],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        env={**os.environ, **settings},
        timeout=300,
    )
    if done.returncode:
        said = done.stderr.decode("utf-8", "replace").strip()[-400:]
        raise SystemExit(f"{Path(str(command[0])).name}: {said or done.returncode}")


def ffmpeg(*arguments: object) -> None:
    run("ffmpeg", "-y", "-v", "error", *arguments)


def speak(text: str, lang: str, out: Path) -> None:
    written = out.with_suffix(".txt")
    written.write_text(text, encoding="utf-8")
    if os.name == "nt":
        named = {"SAMPLE_LANG": lang, "SAMPLE_TEXT": str(written), "SAMPLE_OUT": str(out)}
        run("powershell", "-NoProfile", "-Command", WINDOWS, **named)
    elif sys.platform == "darwin":
        spoken = out.with_suffix(".aiff")
        run("say", "-v", MAC[lang], "-f", written, "-o", spoken)
        ffmpeg("-i", spoken, out)
    elif lang == "en" and shutil.which("flite"):  # made of a human voice, espeak-ng is not
        run("flite", "-voice", "slt", "-f", written, "-o", out)
    elif shutil.which("espeak-ng"):
        run("espeak-ng", "-v", lang, "-s", "150", "-f", written, "-w", out)
    else:
        raise SystemExit("There is nothing to speak with: install espeak-ng.")


def figure(out: Path, shade: str) -> None:
    """Somebody at a wall, drawn wider than the picture so that it can sway a little."""
    page = Image.new("RGB", (1160, 1920), "#D9C7A8")
    draw = ImageDraw.Draw(page)
    for y in range(0, 1920, 160):
        draw.line((0, y, 1160, y), fill="#CDB993", width=6)
    draw.rounded_rectangle((230, 1130, 930, 2100), 220, fill=shade)
    draw.rectangle((500, 1000, 660, 1200), fill="#D79F7C")
    draw.ellipse((380, 560, 780, 1080), fill="#E8B08C")
    draw.pieslice((360, 500, 800, 960), 180, 360, fill="#4A3426")
    for x in (490, 670):
        draw.ellipse((x - 34, 780, x + 34, 822), fill="white")
        draw.ellipse((x - 16, 784, x + 16, 818), fill="#33241B")
        draw.arc((x - 48, 730, x + 48, 790), 200, 340, fill="#4A3426", width=10)
    draw.line((580, 820, 566, 890, 592, 896), fill="#C98D6B", width=8)
    draw.chord((515, 900, 645, 990), 0, 180, fill="#A3423A")
    page.save(out)


def talk(phrases: list[str], lang: str, shade: str, out: Path, work: Path) -> None:
    given: list = []
    for number, phrase in enumerate(phrases):
        speak(phrase, lang, work / f"{number}.wav")
        given += ["-i", work / f"{number}.wav"]
    figure(work / "figure.png", shade)
    quiet = f"adelay={int(LENGTH * 1000)}:all=1"
    each = [
        f"[{i}:a]aresample=48000,aformat=channel_layouts=mono,{quiet}[a{i}]"
        for i in range(len(phrases))
    ]
    joined = "".join(f"[a{i}]" for i in range(len(phrases)))
    each.append(f"{joined}concat=n={len(phrases)}:v=0:a=1,apad=pad_dur={LENGTH}[a]")
    each.append(f"[{len(phrases)}:v]crop=1080:1920:x='40+30*sin(t*1.3)':y=0,format=yuv420p[v]")
    ffmpeg(
        *given,
        *("-loop", 1, "-framerate", 30, "-i", work / "figure.png"),
        *("-filter_complex", ";".join(each), "-map", "[v]", "-map", "[a]", "-shortest"),
        *("-c:v", "libx264", "-preset", "veryfast", "-crf", 20, "-c:a", "aac", "-b:a", "160k"),
        *("-movflags", "+faststart", out),
    )


def main(folder: Path, lang: str) -> None:
    told = TAKES[lang]
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        for name, shade in (("IMG_0001.mp4", "#2F5D62"), ("IMG_0002.mp4", "#7A3E48")):
            talk(told[name], lang, shade, folder / name, Path(work))
    sign = Image.new("RGB", (1200, 1600), "#8FA9B5")
    draw = ImageDraw.Draw(sign)
    draw.rounded_rectangle((120, 560, 1080, 980), 40, fill="#20424A")
    fonts = Path(__file__).resolve().parent.parent / "reelsmaker" / "stage" / "fonts"
    font = ImageFont.truetype(str(next(fonts.glob("*.ttf"))), 110)
    draw.text((600, 770), told["sign"], font=font, anchor="mm", fill="white")
    sign.save(folder / "IMG_0003.jpg", quality=90)
    notes = "+".join(f"0.12*sin(2*PI*{tone}*t)" for tone in (220, 277.18, 329.63))
    beat = f"aevalsrc='({notes})*(0.6+0.4*sin(2*PI*t/2))':s=48000:d=40"
    ffmpeg("-f", "lavfi", "-i", beat, "-af", "afade=t=out:st=37:d=3", folder / "music.mp3")
    (folder / "instruction.txt").write_text(told["instruction"] + "\n", encoding="utf-8")
    print(f"{folder}: send the files to the agent together with the text of instruction.txt")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["en"], ["ru"]):
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]), (sys.argv[2:] or ["en"])[0])
