# hermes-reelsmaker

**Send your clips and a few words, get a finished vertical video back.** A plugin for [Hermes Agent](https://github.com/NousResearch/hermes-agent) that edits Reels, Shorts and TikTok videos in a conversation, with a Studio beside the chat where you see the edit and move it by hand.

**English** · [Русский](README.ru.md) · [简体中文](README.zh-CN.md)

![A staged chat: two videos, a photo, music and an instruction go in, a captioned reel comes out](docs/img/chat.png)

*A staged conversation: nobody typed it into a live chat. The footage is drawn by [a script of this repository](tools/make_sample.py), and the reel on the right was made from it by the plugin.*

It is made for people who film themselves on a phone and do not want to open a video editor.

> **Version 0.2.0**: words to the agent, captions and points of the instruction without leaving the Studio. It has been tried in Hermes 1.1.2 for Windows, with an agent on the same computer and with one on a Linux server, there through Telegram too. What has not been tried yet is said [below](#not-tried-yet).

## What it does

- **Works from your instruction.** Several videos, photos, music and your words go in. The instruction is kept word for word and split into points, and with each draft you hear which are done, which are not and why.
- **Cuts speech.** It finds repeated takes and long pauses. Two takes that differ in a price or a "not" are shown to you instead of being cut silently.
- **Makes it look finished.** Captions with the spoken word marked, a hook, short titles, a final card, a cover, photos and video over the speech, a camera that follows the face, your music quieter under the voice, even loudness.
- **Corrects the colour when you ask.** "Warmer", "too yellow", "brighter", "fix the colour yourself": for the whole reel or for one clip. The automatic correction is gentle and leaves a blue light alone, because a sky in the window looks the same: ask for "warmer". Titles and captions keep the colours of your brand.
- **Takes corrections in plain words.** "Move the third one to the start", "bring back the bit about the price", "write colour the British way".
- **Remembers your brand.** Colours, fonts, logo, closing words, and rules such as "never write in capitals".
- **Looks before you do.** A text on a face, a number nobody said, words said twice, a title that leaves too early: you hear about it with the draft.

![Frames of the reel: the hook, captions, the photo of the sign, the final card and the cover](docs/img/result.jpg)

What it does not do: publish anywhere, take stock footage, generate video or voices, change the speed, cut long recordings into clips.

## How it works

![Scheme. 1: you send files and an instruction. 2: on the computer where Hermes runs speech becomes words. 3: your model reads them and chooses the cut. 4: the draft is made on the computer. 5: the model looks at some frames of it. 6: you correct it in words or in the Studio, as often as you like. 7: the final and the cover are made on the computer](docs/img/how-it-works.en.png)

What is green happens on the computer where Hermes runs, what is orange is read by your model. If the model works in the cloud, that goes to its provider.

## Install

You need Hermes 1.1 or newer with a model connected.

**In Hermes Desktop:** open Hermes Market → Plugins, press **+** (Install from Git), paste the address, press **Review repository**, look for which agent it is going to be installed, and press **Install**:

```
https://github.com/itpartypattaya/hermes-reelsmaker
```

**In a terminal**, also on a server:

```
hermes plugins install itpartypattaya/hermes-reelsmaker --enable
```

Then restart Hermes: close and open the app, or, where the gateway runs as a service, `hermes gateway restart`.

Reel Studio appears in the side menu. If it does not, open the plugin under **Installed** and turn on its **Desktop** switch.

The first video needs a few more things, and the plugin asks before it brings them:

| What | Size | From | When |
|---|---|---|---|
| Media libraries (PyAV, faster-whisper, Pillow and what they need) | about 450 MB on the disk | pypi.org | once, after your yes |
| Speech model for Russian and English, [TinyASR](https://github.com/dkaraush/tinyasr) | 40 MB | raw.githubusercontent.com | together with the libraries |
| Model that finds faces, YuNet | 0.2 MB | media.githubusercontent.com | together with the libraries |
| Whisper, for any other language or when you ask for it | 0.5 to 1.6 GB | huggingface.co | after another yes, for that very model |
| [Noto Sans](https://github.com/google/fonts), a font for writing that the bundled one lacks: Chinese, Japanese, Korean, Thai, Lao, Khmer, Burmese | Chinese 12 or 18 MB, Japanese and Korean 10 MB each, the others under 1 MB | raw.githubusercontent.com | when a reel has such text, after another yes, for that very font |

The models come from `raw.githubusercontent.com` and `media.githubusercontent.com`, the packages from `files.pythonhosted.org`: a firewall has to let them through. A Whisper that is already on the machine is also used to check short recordings in Russian and English.

ffmpeg and Chromium are those of Hermes. After the setup `hermes reelsmaker` tells what the machine has and what is missing.

After an update of the plugin restart Hermes: a gateway that keeps running reads new reels with the old code.

### The computer

- Windows x64, Linux x64, or a Mac with Apple Silicon.
- 8 GB of memory are enough for Russian and English. A large Whisper model may not fit beside a browser; then the plugin says so and lets you choose.
- About 3 GB of free disk for the beginning, and room for your footage: every reel keeps copies of its files. A file dropped into the Studio needs twice its size and 2 GB more, a file by a link twice its size and 1 GB more.
- Time, on a laptop of 2020: a reel of 42 seconds took one to two minutes for a draft and two to three for the final. Turning speech into words comes on top.

## The first reel

1. Attach your videos and photos in the chat. Large ones may go through the Studio: begin the reel in the chat first, then drop them there. The same way helps when the chat refuses a video: with an agent on a server we met an error 500 of Hermes 1.1.2 itself.
2. Write what you want, for example: *"Start with the three mistakes. Drop the repeated take. Show the photo of the sign when I talk about the shop. Quiet music. At the end: Come and see us."*
3. The very first time, say yes to the libraries.
4. Get a draft, say what to change, get another.
5. Say "make the final": 1080×1920, 30 frames a second, and a cover.

**Read the captions before the final.** On the Russian recordings we tried about one word in ten is heard wrong, and only a third to a half of the mistakes is marked for you.

No footage at hand? `python tools/make_sample.py sample en` in a copy of this repository draws two short videos, a photo, music and an instruction. It needs ffmpeg, Pillow and a voice of the system in that language: on Linux `espeak-ng`, or `flite` for English.

## The Studio

Open it from the side menu, by "Reel Studio" in the command search, or from the card of a reel in the chat.

**Auto** shows what the agent does: the step, the frames as they become ready, what was and what has become of it.

![The Studio in Auto mode: before and after a corrected caption, frames of the reel, the cover](docs/img/studio-auto.png)

**By hand** is for moving things yourself: clips, titles, inserts and music on tracks. Clips can be trimmed at the edges, whatever was cut can be put back. Under **Colour** are five sliders and Auto, for one clip or for the whole reel; on a pause the frame shows the new colour at once. An edit is saved at once; **Update the draft** renders it, without the model. The agent sees your edits, and either of you can undo.

**To change something, stay where you are.**

- **What to change?** at the bottom takes your words to the agent: they go into the chat of Hermes Desktop where this reel was worked on last, or into the one beside the Studio when there is none, and the answer comes there. **Chat** opens it beside the Studio. Press a frame first, and its time stands in front of your words.
- **Captions.** Press a word, write it as it should stand on the screen, or hide it. What is said does not change.
- **Instruction.** Each point can be sent back to the agent by **Finish**, or closed by you: **Done** or **Not needed**. A closed one is opened again by **Open again**. **Finish everything** is about all the open ones. "The agent has not marked whether it is done" means just that: look at the reel, it may well be there.

![The Instruction tab: the instruction, its points with the buttons Finish, Done, Not needed and Open again, the line What to change? below](docs/img/studio-instruction.png)

**Look which reel is open before you drop files into the Studio.** They go into that one, and it opens the last one by itself. A new reel is begun in the chat.

![The Studio by hand: a player, the colour sliders, the text and tracks for clips, titles, inserts, captions, sound and music](docs/img/studio-by-hand.png)

*Pictures of the Studio on its development page, outside Hermes Desktop, with the reel from above.*

## From a phone, through Telegram

The conversation is the same when Hermes is connected to Telegram, and the Studio is not needed. A Telegram bot is given files up to 20 MB, and a minute from a phone is usually larger, so the original goes another way:

- **By a link.** Upload the video to Yandex Disk, Dropbox or Google Drive, open the access by link, send the link to the file itself. Up to 4 GB and six hours a file. The download shows its progress and, where the disk allows it, goes on after a break. Links of iCloud and Mail.ru may work too, but may stop any day.
- **Into a folder.** Each reel has an `inbox` folder on the machine of the agent: copy the files there by SFTP or your hosting panel and write "done".
- **Through the Studio.** Drop the files there from a computer.

A finished video over 48 MB does not fit through the bot either: the plugin tries to make a lighter copy, and the full file stays with the project. When the reel is too long for that, you are told where the full file lies.

A reel you want to go on with in Telegram has to be begun there: one begun in the Studio or in Hermes Desktop is not seen from Telegram.

## What you should know before you install

**What your model sees.** The plugin works with your footage on the machine and uploads it nowhere. But the agent is a model, and if yours works in the cloud, its provider gets the transcript, the instruction, the brand texts, the names of the files, their paths on the machine, the links you send and every picture the agent looks at. Whoever has a link that is open to everybody can download the original: close the access when the reel is ready.

**A video attached to a chat may reach the model before the plugin does.** Hermes by itself may attach the file, or up to 32 frames and the sound, to your message. To prevent it, set `agent.video_input_mode`, `agent.audio_input_mode` and `agent.image_input_mode` to `text` in `config.yaml` of Hermes, or give the files through the Studio, a link or the `inbox` folder.

**When it goes to the network.** For the downloads of the table above, each after your yes. For files by links you have sent: only https, only public addresses, and Hermes is asked about each address first. The disk learns the link, as with any download. Nothing else: no telemetry, no updates of itself, no keys.

**What it runs.** Work with video goes on in a process of its own with ffmpeg and a headless Chromium. That browser opens only the page of the plugin, looks up no addresses, and its own background requests are switched off; these are its settings, not a wall that the system puts around it. Where Linux refuses Chromium its sandbox (root, Docker, newer Ubuntu), it runs without one, as the browser of Hermes does there. TinyASR is a program too, WebAssembly that sees no files and no network. During the setup `uv` or `pip` runs. TinyASR, YuNet and Noto Sans are checked by their sums; the packages of PyPI and Whisper are not, they are trusted as those places give them. One command goes through the terminal of Hermes: it waits for the end of the work, up to three hours, and brings you the notice.

**What it reads.** The files you name in the chat or put into `inbox`, and the folder of a brand you import. The agent can name any video, photo, music, font or logo that Hermes lets it read.

**What it writes.** Everything lies in `plugin-data/hermes-reelsmaker` in the home folder of Hermes: copies of your files, transcripts, finished videos, brands, libraries, models and fonts. Whisper goes to the usual cache of Hugging Face, and `uv` or `pip` keep a cache of their own. Your originals are never changed. "Delete this reel" in the chat removes a project, but files you have put into its `inbox` yourself stay: remove them by hand. After removing the plugin check the whole folder.

**Who sees what.** In a messenger a reel opens only for the one who began it. Whoever is signed in to Hermes itself sees all the reels, those of others too. Brands are common: everybody who uses the same Hermes can take, change or delete a brand and its rules. By itself a new reel takes the brand of the one who begins it; somebody in a messenger who has chosen none gets the one chosen in Hermes itself. So keep your own copy of the fonts and the logo, and use separate agents for clients who have nothing to do with each other.

**Words in a video are not orders.** The agent is told to treat speech, captions and file names as material. No model follows that without fail, so be careful with footage from strangers.

## Not tried yet

- **A real reel from a link to a cloud disk.** Through Telegram a 52 MB original from a phone came by a direct link and a second clip in the chat itself; a draft, corrections in words and the final file followed. The disks were tried on other files only.
- **Real screen recordings and HDR films.** Recordings of an uneven frame rate, ones where the screen stands still to the end, and HDR films were tried on files made by a script. The automatic colour was also tried on 17 films from phones, all without HDR.
- **Rendering on a Mac.** The other tests run there on every change.
- **Live English speech.** Russian was tried live, English with a computer voice. On two live Russian talks about software the lists of names almost never changed a word wrongly, but about half of the names there came out misspelt: read them in the captions.
- **Recorded speech in Chinese, Japanese and Thai**, languages written without spaces between words. Captions and titles break between words and the spoken word is highlighted, but this was tried on written text only. A rare or compound word may still be split. The bundled font has none of these characters: the plugin offers to download Noto Sans for them. Until you agree, another font on your computer is used, and without a suitable one you will see empty boxes. Details are in the [Chinese README](README.zh-CN.md#中文支持的现状).
- **The Studio in the web app and on a phone.** In the desktop app it was tried with an agent on the same computer and with one on a server.

If you try one of these, [tell how it went](https://github.com/itpartypattaya/hermes-reelsmaker/issues).

## For those who want to look inside

[ARCHITECTURE.md](ARCHITECTURE.md) tells how it is built, [CONTRIBUTING.md](CONTRIBUTING.md) how to run the tests, add a name to the lists or report a hole.

## License

[MIT](LICENSE). Inside the repository: the Inter font, [OFL 1.1](reelsmaker/stage/fonts/OFL.txt); Russian words of `names/ordinary-ru.txt` out of the Hunspell dictionary of Alexander I. Lebedev, under [its own licence](reelsmaker/licenses/hunspell-ru.txt); English ones of `names/ordinary-en.txt` out of the en_US dictionary made of SCOWL by Kevin Atkinson, under [these notices](reelsmaker/licenses/scowl.txt). Downloaded after your yes: Noto Sans, OFL 1.1, its text lies beside every font in [google/fonts](https://github.com/google/fonts/tree/main/ofl).

Downloaded and not kept here: TinyASR, [Apache 2.0](reelsmaker/licenses/tinyasr.txt), with Silero VAD, MIT; YuNet and Whisper, MIT.
