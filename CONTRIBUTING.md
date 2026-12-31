# Contributing

Corrections to the lists of names, bug reports and small fixes are welcome. For something larger open an [issue](https://github.com/itpartypattaya/hermes-reelsmaker/issues) first. How the plugin is built is told in [ARCHITECTURE.md](ARCHITECTURE.md).

**Never attach recordings of real people, and no transcripts of them.** Describe the case, or make a similar one with `python tools/make_sample.py <folder> en`.

## A name is written wrong

The lists are two tables, [`ru.tsv`](reelsmaker/names/ru.tsv) and [`en.tsv`](reelsmaker/names/en.tsv): how the name is written and how it is heard; the first lines of each tell the columns. Words that settle a name with two meanings are in `near-ru.tsv` and `near-en.tsv`, people whose names sound like a product in `people.txt`. After a change of the lists run `tools/ordinary.py`, its head says how.

## Tests

Python 3.11 to 3.14 on Windows, macOS and Linux:

```
python -m pip install pytest
python -m pytest tests
```

What needs ffmpeg, a browser or the speech library is skipped without them. For all of it install `reelsmaker/requirements.txt` and set `REELSMAKER_CHROMIUM` to a Chromium or Chrome when Hermes is not installed. How to run the tests that listen with TinyASR itself is said at the top of `tests/test_tinyasr_heard.py`.

A test says what a person needs, not what the code does now. A test for a bug fails without the fix, and the pull request says how. When a test fails, the code is wrong until proven otherwise.

The page of the Studio runs outside Hermes too: see the head of `studio/mock/server.py`.

## Before a pull request

- One pull request, one subject.
- `ruff check .` and `ruff format --check .` with ruff 0.17.8.
- After a change in `stage/` or `studio/` run `python tools/build_studio.py` with bun 1.5.0 and commit what it has written.
- `hermes plugins validate <a clean copy> --require-sdk` has to say `security scan — safe`. A `caution` passes this command and still stops the automatic update of everybody who has the plugin.
- `skills/reelsmaker/SKILL.md` is kept under 12,000 bytes: every conversation about a reel pays for it.
- No videos, sounds, models or personal data in the repository.

## A security hole

Do not describe it in public. [Report it privately](https://github.com/itpartypattaya/hermes-reelsmaker/security/advisories/new) on GitHub: only the maintainer sees it until it is fixed.
