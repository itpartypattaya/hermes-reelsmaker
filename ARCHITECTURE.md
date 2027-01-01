# How it is built

## The way of a reel

1. **The agent** calls six tools of [`__init__.py`](__init__.py), as [the skill](skills/reelsmaker/SKILL.md) tells it to. Files are copied into a project, the instruction is written down word for word.
2. **A worker**, a process of its own, turns speech into words, looks for faces, renders. It writes how far it is into `jobs/state.json` of the project.
3. **The core** changes one file, `reel.json`. It is the only description of the edit: the chat and the Studio change it, the renderer reads it. Media, transcripts, what was learned about the speech and the state of the work lie in files beside it.
4. **A headless Chromium** draws titles and captions with the same code that the Studio shows. **ffmpeg** cuts, moves the camera, lays the pictures over each other and masters the sound.

## Rules that hold everything together

- **The files of the person are never changed.** A project works on copies.
- **One project, one truth.** There is no second description of the same edit.
- **Scenes are tied to words, not to seconds.** Cut a phrase and its scene leaves with it; bring the phrase back and the scene returns.
- **A wish is not lost because something else is going on.** A reel has one long work at a time. What could not start is written into `jobs/asked.json` and named in `next` until it is made or the person stops. It never starts by itself: only the agent knows whether it is still wanted. A file that did not come by its link stands in `jobs/lost.json`: the Studio names it until the same link gives its file or the person closes it.
- **A damaged small file does not shut a reel.** What stands in `jobs/` and `analysis/` can be found out or asked for again: a file there that cannot be read is put aside as `*.broken`. `reel.json` is the edit itself, it is recovered from its versions, and that is said.
- **Every edit is a revision with an author.** It is made for the revision its author has seen: of two editors at once the second gets a clear refusal. Undo takes back the edit and leaves files and the instruction alone.
- **The preview and the render are one code.** `stage/` is built into `desktop/plugin.js` for the Studio and into `reelsmaker/stage/stage.js` for the renderer.
- **Long work does not hold the conversation.** Its result is in files; a notice may get lost, a reel may not. Work that was cut off goes on from its finished pieces.
- **Nothing in silence.** What is missing, lost or left out is said. A download needs a yes.
- **Everything works without the Studio.** Telegram is a full way to use it.

## Files

| Where | What is in it |
|---|---|
| `reelsmaker/schema.py` | the shape of `reel.json` and the checks of its fields |
| `reelsmaker/project.py` | the project folder, revisions, the lock, recovery, addresses to frames |
| `reelsmaker/ops.py` | the edits, undo and the messages for the person; all edits are listed in `OPS` |
| `reelsmaker/media.py` | files of the person coming into a project |
| `reelsmaker/fetch.py`, `inbox.py` | large files: by a link of a cloud disk, from the folder of a reel |
| `reelsmaker/speech.py`, `tinyasr.py` | words by TinyASR or Whisper, edges of words by the sound |
| `reelsmaker/spelling.py`, `ear.py`, `names/` | names as their owners write them |
| `reelsmaker/letters.py` | scripts without spaces between words, like Chinese, Japanese and Thai: where a space goes, how long a text is |
| `reelsmaker/repeats.py`, `cutting.py` | repeated takes, phrases, the offered cut |
| `reelsmaker/faces.py`, `framing.py` | where the faces are, what part of the film is shown and how the camera moves |
| `reelsmaker/color.py` | the colour: what is set, what the light of a film needs, the one filter that all pictures go through |
| `reelsmaker/brand.py`, `fonts.py` | brands and their rules, the letters a font has |
| `reelsmaker/texts.py` | what is written in the picture, in which font and when |
| `reelsmaker/noto.py` | writing that Inter does not have: which Noto Sans it needs, its download |
| `reelsmaker/checks.py` | what a person would point a finger at |
| `reelsmaker/render.py`, `chrome.py`, `sound.py` | the picture, the titles and captions, the sound |
| `reelsmaker/jobs.py`, `wait.py`, `environment.py` | long work in its own process, its notice, its libraries |
| `stage/` | the page that draws titles, captions, the frame and the card |
| `__init__.py`, `skills/` | the tools and the skill for Hermes |
| `dashboard/` | the backend of the Studio |
| `studio/`, `desktop/plugin.js` | the screen beside the chat; the second is built from the first and `stage/` |

Only `__init__.py` and `dashboard/` know about Hermes: the first through `hermes_sdk`, the second through the services it is given. `chrome.py` asks the command `hermes pm env chromium` where the browser is. `schema.py`, `project.py` and `ops.py` use nothing but the standard library.

## Where the trust ends

Data from outside is checked once, where it comes in.

| What comes in | Where it is checked |
|---|---|
| A path from the agent | the policy of Hermes, `check_read`, in `reelsmaker_open` and `_may_read` of `__init__.py` |
| A link | `fetch.py`: https and public addresses only; it connects to the very address it has checked. `check_fetch` of Hermes is asked about the link and each redirect |
| A film, a photo, a font, a logo | opened outside of the process of Hermes, `__main__.py`; `media.py` names the containers it takes, ffmpeg may open files only |
| A request of the Studio | `dashboard/plugin_api.py`: numbers of reels, files and revisions, never paths, and a short list of edits. Hermes checks who is asking |
| Words written in the Studio to the agent | nothing is done with them here: `studio/chat.js` gives them to a chat of Hermes as a message of the person |
| An edit | `schema.py` and `ops.py`; paths in a project cannot lead out of it |
| Words of a person on the screen | put in as text, never as markup, `stage/stage.ts`; the browser of the renderer looks up no addresses, by its settings in `chrome.py` |
| Libraries, models, Noto Sans | named versions; TinyASR, YuNet and Noto Sans are also checked by their sums. Packages of PyPI and Whisper are not |
| Somebody else in the same messenger bot | `_mine` in `__init__.py`: a reel opens only for the one who began it, known by the number of the sender, or of the chat when there is none. The Studio shows all the reels, and brands are common |

Processes are started with a list of arguments and without a shell. The one exception is the command that waits for the end of a work, `_watch` in `__init__.py`: it goes through the terminal of Hermes, all of it is ours, and the number of the project has been checked.

## The core without Hermes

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
```

## The speech, measured

- **TinyASR** hears Russian and English, takes 40 MB and 0.3 GB of memory, and runs as WebAssembly with nothing but a clock: no files, no network. On our recordings it swallowed none of 204 similar phrases said one after another. In a Russian podcast it got 8 % of the words wrong, where `large-v3-turbo` got 6 % and swallowed 12 of 68 similar phrases.
- **What TinyASR hears is heard twice.** A Whisper that is already on the machine is the second for recordings of up to three minutes together, when it fits into memory; else TinyASR listens again. Whisper as the only model hears once and goes back to the places where somebody speaks and it has written nothing. Where the largest one has heard something else, both versions are shown. Of 39 such places Whisper was nearer to the truth in 24 and TinyASR in 13, so nothing is taken by itself.
- **Names are written as their owners write them**: "эпстор" becomes App Store in the captions. A name is known by its sound too, a word with two meanings is settled by the words around it, and what stays unclear is underlined and asked about, one question for a name: the answer, `meant` in `reel.json`, is for all its places. On Russian phrases read by computer voices 852 of 1,140 came out right, and 202 mistakes went unnoticed. On 1,500 words of live Russian speech without names in it nothing was changed wrongly.
