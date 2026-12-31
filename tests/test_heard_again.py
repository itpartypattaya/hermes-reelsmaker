"""Listening once more: another language for a file nobody has cut from yet, and a file that cannot
be listened to at all. The recogniser is replaced, everything around it is real."""

import pytest
from films import ffmpeg, film, needs_ffmpeg

pytest.importorskip("av", reason="files are read with PyAV")
pytest.importorskip("numpy", reason="comes with faster-whisper")
pytest.importorskip("faster_whisper", reason="the speech library is not installed")

from reelsmaker import jobs, media, speech  # noqa: E402
from reelsmaker.ops import EditRefused  # noqa: E402
from reelsmaker.project import Project, ProjectError  # noqa: E402

pytestmark = needs_ffmpeg

SAID = {"ru": ["хеллоу", "май", "френдс"], "en": ["hello", "my", "friends", "bye"]}


def quiet(**state):
    pass


@pytest.fixture
def heard(root, tmp_path, monkeypatch):
    """A reel with one video in it. English is spoken there, and it was taken for Russian."""
    project = Project.create(root, by="agent")
    media.take(project, film(tmp_path / "a.mp4", 3))

    def hear(sound, talk, model, lang, home, hint, checker, part):
        texts = SAID.get(lang, [])
        said = [speech.Heard(text, i * 0.5, i * 0.5 + 0.4, 0.5) for i, text in enumerate(texts)]
        return said, lang

    monkeypatch.setattr(speech, "stretches", lambda sound: [(0, 2)])
    monkeypatch.setattr(speech, "installed", lambda home: ["tinyasr", "small"])
    monkeypatch.setattr(speech, "language_of", lambda sound, home: "ru")
    monkeypatch.setattr(speech, "hear", hear)
    monkeypatch.setattr(jobs, "_free_memory", lambda: 8000)
    prepare(project)
    return project


def prepare(project, **options):
    return jobs._prepare(project, {"options": options}, quiet)


def said(project) -> str:
    words = project.transcript(project.load().sources["s1"]["transcript"]).words
    return " ".join(word.text for word in words)


CLIP = {"op": "add_clip", "src": "s1", "from": "w1", "to": "w3", "after": "end"}


def test_a_wrong_language_is_put_right_while_nothing_is_cut_from_the_file(heard):
    assert (said(heard), heard.load().data["lang"]) == ("хеллоу май френдс", "ru")
    prepare(heard)
    assert said(heard) == "хеллоу май френдс", "without a word about the language nothing is heard"
    answer = prepare(heard, lang="en")
    assert answer["heard"] == ["s1"]
    assert (said(heard), heard.load().data["lang"]) == ("hello my friends bye", "en")
    known = jobs.analysis(heard, "s1")
    assert (known["lang"], known["words"], len(known["unsure"])) == ("en", 4, 4)
    assert (heard.folder / "transcripts" / "t1.json").exists(), "older revisions speak of it"


def test_once_the_file_is_cut_the_reason_is_told_and_nothing_changes(heard):
    jobs.edit_now(heard, "agent", [CLIP])
    before = heard.load().data
    with pytest.raises(ProjectError) as told:
        jobs.start(heard, "prepare", lang="en")
    for part in ("s1", "cut from", "new=true", "undo"):
        assert part in str(told.value)
    assert heard.load().data == before
    assert jobs.status(heard) is None, "no work has failed: it was not begun"
    assert jobs.analysis(heard, "s1")["lang"] == "ru"


def test_the_language_of_a_new_file_does_not_touch_the_one_that_is_cut(heard, tmp_path):
    """The usual case: the first is Russian and in the reel, the second has come in English."""
    jobs.edit_now(heard, "agent", [CLIP])
    media.take(heard, film(tmp_path / "b.mp4", 2))
    answer = prepare(heard, lang="en")
    assert answer["heard"] == ["s2"]
    assert (said(heard), heard.load().data["lang"]) == ("хеллоу май френдс", "ru")


def test_a_clip_made_while_the_file_was_heard_again_keeps_its_words(heard, monkeypatch):
    """The person goes on in the chat, and listening takes minutes."""
    hear = speech.hear

    def slowly(*arguments):
        jobs.edit_now(heard, "agent", [CLIP])
        return hear(*arguments)

    monkeypatch.setattr(speech, "hear", slowly)
    answer = prepare(heard, lang="en")
    assert answer["heard"] == []
    assert "clips are cut from the words of s1" in answer["refused"][0]
    assert said(heard) == "хеллоу май френдс"
    assert jobs.analysis(heard, "s1")["words"] == 3, "the doubts belong to these words"


def test_a_work_killed_between_the_doubts_and_the_words_is_done_anew(heard, monkeypatch):
    """The doubts are written first. Those of the English words must not lie on the Russian ones,
    and the same call has to finish the work and not find that it is done."""

    def killed(project, by, edits):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(jobs, "edit_now", killed)
        with pytest.raises(KeyboardInterrupt):
            prepare(heard, lang="en")
    assert said(heard) == "хеллоу май френдс"
    assert jobs.analysis(heard, "s1") is None
    assert jobs.heard_otherwise(heard, heard.load(), "s1") == []
    assert prepare(heard, lang="en")["heard"] == ["s1"]
    assert said(heard) == "hello my friends bye"


def test_a_language_in_which_nothing_is_heard_leaves_the_words_as_they_were(heard):
    answer = prepare(heard, lang="de", model="small")
    assert answer["heard"] == []
    assert "s1" in answer["refused"][0] and "not a word" in answer["refused"][0]
    assert said(heard) == "хеллоу май френдс"
    assert jobs.analysis(heard, "s1")["words"] == 3


def test_one_file_of_several_is_heard_again_alone(heard, tmp_path):
    """Two languages in one reel: what was right in the first must not be spoilt."""
    media.take(heard, film(tmp_path / "b.mp4", 2))
    prepare(heard)
    answer = prepare(heard, lang="en", source="s2")
    assert answer["heard"] == ["s2"]
    assert said(heard) == "хеллоу май френдс"
    with pytest.raises(ProjectError, match="s7"):
        jobs.start(heard, "prepare", lang="en", source="s7")


def test_a_language_for_the_unclear_file_leaves_the_clear_one_alone(heard, tmp_path, monkeypatch):
    """Nobody has understood the second file, and the person has said what language it is in."""
    media.take(heard, film(tmp_path / "b.mp4", 2))
    with monkeypatch.context() as patch:
        patch.setitem(SAID, "ru", [])
        prepare(heard)
    assert "transcript" not in heard.load().sources["s2"]
    assert prepare(heard, lang="en")["heard"] == ["s2"]
    assert (said(heard), heard.load().data["lang"]) == ("хеллоу май френдс", "ru")


def test_another_model_hears_a_file_in_its_own_language(heard, tmp_path):
    """The reel is Russian, this file is English and was heard so. Only the model is to change."""
    media.take(heard, film(tmp_path / "b.mp4", 2))
    prepare(heard, lang="en")
    assert prepare(heard, model="small", source="s2")["heard"] == ["s2"]
    known = jobs.analysis(heard, "s2")
    assert (known["model"], known["lang"], known["words"]) == ("small", "en", 4)


def test_the_language_of_one_file_is_not_that_of_the_reel(heard, tmp_path):
    """The next file would be heard in it, and the names would be written by it."""
    media.take(heard, film(tmp_path / "b.mp4", 2))
    prepare(heard)
    prepare(heard, lang="en", source="s2")
    assert heard.load().data["lang"] == "ru", "the first file is Russian"
    prepare(heard, model="small", source="s2")
    assert heard.load().data["lang"] == "ru"
    prepare(heard, lang="en")
    assert heard.load().data["lang"] == "en", "now nothing is Russian"


def test_another_model_taken_up_after_a_break_still_knows_the_language(
    heard, tmp_path, monkeypatch
):
    media.take(heard, film(tmp_path / "b.mp4", 2))
    prepare(heard, lang="en")

    def killed(project, by, edits):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(jobs, "edit_now", killed)
        with pytest.raises(KeyboardInterrupt):
            prepare(heard, model="small", source="s2")
    prepare(heard, model="small", source="s2")
    assert jobs.analysis(heard, "s2")["lang"] == "en"


def test_an_undo_does_not_bring_a_cut_made_of_other_words(heard):
    """The numbers of words are addresses: w1..w3 of another hearing is another phrase."""
    jobs.edit_now(heard, "agent", [CLIP])
    cut = heard.load().rev
    jobs.edit_now(heard, "person", [{"op": "undo"}])
    prepare(heard, lang="en")
    with pytest.raises(EditRefused, match="heard anew"):
        jobs.edit_now(heard, "person", [{"op": "undo", "to": cut}])
    assert heard.load().data["clips"] == []


# --- what cannot be listened to ---------------------------------------------------------------


def unreadable(folder):
    """A good picture with a sound no program here knows, as a new phone may write it."""
    file = film(folder / "whole.mp4", 2)
    ffmpeg("-i", file, "-c", "copy", "-movflags", "+faststart", folder / "odd.mp4")
    data = (folder / "odd.mp4").read_bytes()
    assert (data.count(b"mp4a"), data.count(b"esds")) == (1, 1)
    (folder / "odd.mp4").write_bytes(data.replace(b"mp4a", b"zz9x").replace(b"esds", b"free"))
    return folder / "odd.mp4"


def test_a_file_whose_sound_cannot_be_read_does_not_stop_the_next_one(heard, tmp_path):
    media.take(heard, unreadable(tmp_path))
    media.take(heard, film(tmp_path / "c.mp4", 2))
    answer = prepare(heard)
    assert answer["heard"] == ["s3"]
    (reason,) = answer["refused"]
    assert "s2" in reason and "sound" in reason
    assert jobs.unheard(heard) == [], "it is not asked for again and again"
    assert prepare(heard)["files"] == 0


def test_without_ffmpeg_the_person_hears_what_is_missing(heard, tmp_path, monkeypatch):
    media.take(heard, film(tmp_path / "b.mp4", 1))
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(ProjectError, match="ffmpeg is not found"):
        prepare(heard)
    monkeypatch.undo()
    assert [each["id"] for each in jobs.unheard(heard)] == ["s2"], "it is not its fault"
