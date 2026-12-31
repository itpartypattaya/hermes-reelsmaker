# hermes-reelsmaker

A plugin for [Hermes Agent](https://github.com/NousResearch/hermes-agent) that edits vertical short videos (Reels, Shorts, TikTok) in a conversation. The idea: send your clips, photos and a few words about what you want, get a finished reel back, and correct it in plain language.

> **Status: early development, not installable yet.** The way from footage to a captioned video works inside Hermes, from the command line and from Telegram, and has been tried there on generated footage. The Studio has been tried in Hermes Desktop on Windows. Titles, the camera, music, covers and brands are written and have been tried on Windows on real footage, in Hermes Desktop too, though not in a conversation with a live model. This page says which is which.

After an update of the plugin restart Hermes: a gateway that keeps running reads new reels with the old code.

## What it is going to be

It is made for people who film themselves on a phone and do not want to open a video editor.

- **You talk, it edits.** Several videos, photos and an instruction go in. The agent drops retakes and pauses, puts photos over your words, adds subtitles, a hook and a final card, and shows a draft. "Move the third one to the start" or "bring back the bit about the price" is all it takes to change it.
- **Your instruction is a checklist.** It is kept word for word and split into tasks. With each draft you see what was done, what was not and why, and what you should check yourself.
- **At your desk or from your phone.** The same conversation works in Hermes Desktop and in Telegram.
- **You can see the edit and move it by hand.** A Studio panel next to the chat shows the work as it goes, the frames and the tracks, and plays most changes without a new render.
- **Your brand is remembered.** Colours, fonts, logo and rules are set once.
- **Rendering happens on the machine Hermes runs on**, with the Chromium and ffmpeg that Hermes uses. The plugin itself uploads nothing. It downloads its libraries and models once, after your yes, and files by the links you send. The transcript and the frames the agent looks at do go to whichever model you use.

Not planned: publishing to social networks, stock footage, generated video.

| Part | State |
|---|---|
| Project file, edits, undo, the instruction and its tasks | done |
| Taking in videos and photos, transcription, the offered cut, edges by sound | works, tested on generated films and one real voice |
| Rendering: captions, photos and video over speech, even loudness, draft and final | works on Windows and Linux; on macOS not tried yet |
| Large files from a phone: a link to Yandex Disk, Dropbox or Google Drive, or a folder on the machine | written and tested on a stand-in and on small pieces of real files; a whole file from a real phone not tried yet |
| A lighter copy of a finished video for Telegram, when it is over 48 MB | works on generated films; not sent to Telegram yet |
| Chat tools and the skill for Hermes | a live agent has made a draft, three corrections and a final; Hermes Desktop not tried yet |
| Hook, titles, final card, cover, a frame around the video | works on Windows on two real recordings |
| The spoken word marked in the captions, an accented word in the hook and on the cover | works on generated films |
| The crop and the camera follow the face, two people included | works; the agent or the person says who speaks when only one fits |
| Music of the person, quieter under speech | works |
| Brand: colours, fonts, logo, closing words, rules, import from `it-reelsmaker` | works |
| Checks before you see the reel: a text on a face, numbers nobody said, words said twice, too little time to read, missing letters | works |
| Studio: progress, storyboard, tracks to edit by hand, uploads, download | works in Hermes Desktop on Windows: edits by hand and beside the agent, a draft, a final, the download; the web app and a remote agent not tried yet |

## What works today: the core

- **One file describes the reel.** `reel.json` holds the clips, scenes, inserts, caption fixes and the instruction. The chat, the Studio and the renderer will all read and change that file only.
- **Scenes are tied to words, not seconds.** Cut a phrase and its scene leaves with it; bring the phrase back and the scene returns. A scene never slides onto someone else's words, even when the same phrase is said twice.
- **Every edit is a revision with an author.** Undo takes back the last change of the edit and leaves files, the instruction and its task marks alone.
- **It survives accidents.** A crash in the middle of saving leaves the previous revision. Two editors at once: the second one gets a clear refusal. A damaged file is recovered from the last good revision.
- **It speaks up.** Each answer says what else changed: a scene that left, a caption fix that was lost, a phrase that is still said elsewhere.

## What works today: the look

- **Titles are drawn by the page the Studio shows.** The hook, the card and the captions break into the same lines in the panel and in the file.
- **The word that is said is marked.** The phrase stands still and the mark goes with the voice; in a pause it goes out. Correct a word and the others keep their time. One word of the hook stands out too, on the cover as well. Both take the colours of the brand, and dark or light ones when those could not be read. "No highlighting" and "no accent" turn them off, and reels made before it look as they did.
- **The camera is counted once.** A slow move closer goes on over a cut inside the phrase instead of starting again. Faces are found by a small model (YuNet, 230 KB, MIT) that is downloaded together with the media libraries, after the same yes.
- **The brand is given once**, for everybody who uses this Hermes. `brand.json`, copies of the fonts and the logo, and rules in the person's own words. Rules that come with an imported folder wait until the person has read them.
- **It looks before you do.** What it finds is told to the agent and shown in the Studio. It stops nothing: maybe you want exactly that.
- **Little memory is a question.** On a machine with 8 GB the large speech model for other languages may not fit beside a browser. The plugin says so and lets the person choose.

## What works today: the speech

- **Russian and English are heard by [TinyASR](https://github.com/dkaraush/tinyasr)**, 40 MB and 0.3 GB of memory. It is downloaded after your yes from one named version, checked by its sum, and runs as WebAssembly with nothing but a clock: no files, no network. On our recordings it swallowed none of 204 similar phrases said one after another, which is where the larger models lose words.
- **Any other language is heard by Whisper.** It is up to 1.6 GB, so it is asked about only when such speech is met. You may also name a model yourself: in a Russian podcast the largest one, `large-v3-turbo`, got 6 % of the words wrong where TinyASR got 8 %, and in return it swallowed 12 of 68 similar phrases.
- **Everything is heard twice**, and the words the two hearings do not agree about are marked. A Whisper that is already on the machine is the second to hear recordings of up to three minutes together, longer ones would keep you waiting; name TinyASR as the model and it hears alone. Where the largest Whisper has heard something else, both versions are shown, three or four places in a minute of speech, and you or the agent take the right one: of 39 such places Whisper was nearer to the truth in 24 and TinyASR in 13, so nothing is taken by itself. The smaller ones are mostly wrong there and only mark the word. All this finds a third to a half of the mistakes, and about one word in ten is wrong: read the captions before the final.
- **Names from the instruction and the brand** are given to TinyASR as a hint.
- **Names are written as their owners write them**: "эпстор" is App Store in the captions, "чат джи пи ти" is ChatGPT, "Элона Маска" is "Илона Маска". Each change is told and can be taken back. A name is known by its sound too: "вацеп" is WhatsApp, "нитфликс" is Netflix, while "афера" stays what it is, because the ordinary words that sound like names were looked for in whole dictionaries. A word with two meanings is settled by the words around it: "созвонимся в зуме" is Zoom, "зум объектива" is not. Where nothing near tells, it is underlined in the Studio and asked about. A whole reel may have its names in Russian letters, and your own words are kept with the brand. The lists are two tables, [`ru.tsv`](reelsmaker/names/ru.tsv) and [`en.tsv`](reelsmaker/names/en.tsv): corrections are welcome. People whose names sound like a product, Ivonne beside iPhone, are in [`people.txt`](reelsmaker/names/people.txt). On 1,500 words of live Russian speech, heard by three models, they changed nothing wrongly; no names were said there, so how much they help on live speech is not measured.
- Tried on Russian speech, live and read aloud, and on English read by a computer voice. Live English speech has not been tried yet.

## What works today: large files

A Telegram bot is given files up to 20 MB, and a minute from a phone is usually larger. The original
gets to the machine of the agent another way, without compression:

- **A link.** Upload the video to a cloud disk, open the access by link, send the link. Yandex Disk,
  Dropbox and Google Drive; links of iCloud and Mail.ru go through addresses their owners have not
  described and may stop working any day. No keys and no sign-in. The download is a work of its own:
  it shows its progress, can be stopped, and goes on after a break from the same byte.
- **A folder.** Every reel has an `inbox`: copy files there by SFTP, `scp` or the panel of your
  hosting and write "done". They are copied, not moved, and stay when the reel is removed.
- **The Studio.** Drop the files into the panel.

The plugin goes only to links you give it, only by https and only to public addresses. The link and
every redirect are first shown to the rules of Hermes. A file on its way takes twice its size on the
disk, and 1 GB has to stay free.

A finished video over 48 MB does not fit through the bot either. Asked for in Telegram, it gets a
lighter copy with a bitrate worked out from its length; the full file stays in the project.

Not there yet: other kinds of scenes, colour correction, a faster voice.

## Example

```python
from pathlib import Path

from reelsmaker.ops import edit
from reelsmaker.project import Project

project = Project.create(Path("projects"), by="agent", lang="en")
words = [("Three", 0.0, 0.3), ("common", 0.4, 0.7), ("mistakes", 0.8, 1.2)]
transcript = project.write_transcript(words)  # seconds; the core counts in frames, 30 per second

edit(project, base_rev=1, by="agent", edits=[
    {"op": "add_source", "file": "sources/s1.mp4", "sha256": "0" * 64,
     "kind": "video", "frames": 60, "transcript": transcript},
    {"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"},
    {"op": "add_scene", "type": "hook", "at": {"clip": "c1", "from": "w2", "to": "w3"},
     "props": {"text": "Three mistakes"}},
])
answer = edit(project, base_rev=2, by="person", edits=[
    {"op": "cut", "clip": "c1", "from": "w2", "to": "w3"},
])
print(answer["notes"][0]["text"])
# Scene hook “Three mistakes” (g1) left the reel together with its place. It returns when
# the place is restored or the edit is undone
print(project.load().layout())  # every clip and scene in frames of the finished reel
```

All edits and their fields are listed in `OPS` at the end of [`reelsmaker/ops.py`](reelsmaker/ops.py).

## Layout

| File | What is in it |
|---|---|
| `reelsmaker/schema.py` | the shape of `reel.json` and the checks of its fields |
| `reelsmaker/project.py` | the project folder, revisions, the lock, recovery, addresses to frames |
| `reelsmaker/ops.py` | the edits, undo and the messages for the person |
| `reelsmaker/media.py` | files of the person coming into a project |
| `reelsmaker/fetch.py`, `inbox.py` | large files: by a link of a cloud disk, from the folder of a reel |
| `reelsmaker/speech.py`, `tinyasr.py` | words by TinyASR or Whisper, edges of words by the sound |
| `reelsmaker/spelling.py`, `names/` | names as their owners write them |
| `reelsmaker/repeats.py`, `cutting.py` | repeated takes, phrases, the offered cut |
| `reelsmaker/faces.py`, `framing.py` | where the faces are, what part of the film is shown and how the camera moves |
| `reelsmaker/brand.py`, `fonts.py` | brands and their rules, the letters a font has |
| `reelsmaker/checks.py` | what a person would point a finger at |
| `reelsmaker/render.py`, `chrome.py`, `sound.py` | the picture, the titles and captions, the sound |
| `reelsmaker/jobs.py`, `wait.py` | long work in its own process |
| `stage/` | the page that draws titles, captions, the frame and the card; `reelsmaker/stage/stage.js` is built from it |
| `__init__.py`, `skills/` | the tools and the skill for Hermes |
| `dashboard/` | the backend of the Studio: numbers of reels and files only |
| `studio/`, `desktop/plugin.js` | the screen beside the chat; the second is built from the first and `stage/` |

The first three files use only the standard library, and only `__init__.py` knows about Hermes. After a change in `stage/` or `studio/` run `python tools/build_studio.py`: it writes both `stage.js` and `plugin.js`.

## Tests

Python 3.11–3.14 on Windows, macOS and Linux:

```
python -m pip install pytest
python -m pytest tests
```

Tests that need ffmpeg, a browser or the speech library are skipped without them. For all of them install `reelsmaker/requirements.txt` and set `REELSMAKER_CHROMIUM` to a Chromium or Chrome when Hermes is not installed. How to run the tests that listen with TinyASR itself is said at the top of `tests/test_tinyasr_heard.py`.

The speech in the tests is made up. The project never contains anyone's recordings.

## License

[MIT](LICENSE). The Inter font has its own licence, [OFL 1.1](reelsmaker/stage/fonts/OFL.txt). The models are not in this repository, they are downloaded: the face model and Whisper are MIT, TinyASR is [Apache 2.0](reelsmaker/licenses/tinyasr.txt) with Silero VAD (MIT) inside. The Russian words of `names/ordinary-ru.txt` are out of the Hunspell dictionary of Alexander I. Lebedev, under [its own licence](reelsmaker/licenses/hunspell-ru.txt). The English ones of `names/ordinary-en.txt` are out of the en_US dictionary made of SCOWL by Kevin Atkinson, under [these notices](reelsmaker/licenses/scowl.txt).
