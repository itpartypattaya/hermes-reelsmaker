"""Names of the lists inside a reel: they are caption fixes, seen, taken back and cut like any."""

import pytest
from conftest import Bench

from reelsmaker import brand, checks, jobs
from reelsmaker.ops import EditRefused, names_in
from reelsmaker.project import Project
from reelsmaker.render import caption_words

SAID = "Привет чат джи пи ти нашёл нас в телеграме, скачай из эпстора и навёл зум".split()


@pytest.fixture
def named(root) -> Bench:
    """SAID on a regular grid, word n from (n - 1) * 0.4 s, not in the reel yet."""
    bench = Bench(Project.create(root, by="agent", lang="ru"))
    words = [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(SAID)]
    transcript = bench.project.write_transcript(words)
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 400}
    bench.edit({"op": "add_source", **file, "transcript": transcript})
    return bench


ALL = {"op": "add_clip", "src": "s1", "from": "w1", "to": f"w{len(SAID)}", "after": "end"}


def shown(bench: Bench) -> str:
    return " ".join(word["text"] for word in caption_words(bench.reel))


OFFICIAL = "Привет ChatGPT нашёл нас в Telegram, скачай из App Store и навёл зум"


def test_names_are_written_when_the_speech_comes_into_the_reel(named):
    answer = named.edit(ALL)
    assert shown(named) == OFFICIAL
    (note,) = [note for note in answer["notes"] if note["code"] == "names"]
    for change in ("“чат джи пи ти” → “ChatGPT”", "“телеграме,” → “Telegram,”", "“эпстора”"):
        assert change in note["text"], "nothing is replaced without a word"
    assert named.project.transcript("t1").text(1, 5) == "чат джи пи ти", "what was heard stays"


def test_the_time_of_the_words_stays_true(named):
    named.edit(ALL)
    words = {word["text"]: word for word in caption_words(named.reel)}
    assert words["Привет"]["end"] <= words["ChatGPT"]["start"] == pytest.approx(0.4, abs=0.04)
    assert words["ChatGPT"]["end"] == pytest.approx(1.9, abs=0.04)
    assert words["нашёл"]["start"] == pytest.approx(2.0, abs=0.04)
    said = SAID.index("эпстора") * 0.4
    assert words["App"]["start"] == pytest.approx(said, abs=0.04)
    assert words["App"]["end"] == words["Store"]["start"]
    assert words["Store"]["end"] == pytest.approx(said + 0.3, abs=0.04)


def test_a_name_is_undone_with_the_edit_and_goes_with_its_phrase(named):
    named.edit(ALL)
    named.edit({"op": "cut", "clip": "c1", "from": "w2", "to": "w6"})
    assert shown(named).startswith("Привет нас в Telegram,")
    piece = named.reel.data["dropped"][0]["id"]
    named.edit({"op": "restore", "piece": piece})
    assert shown(named) == OFFICIAL
    named.undo()
    named.undo()
    named.undo()
    assert named.reel.data["captions"]["edits"] == []


def test_a_name_goes_back_to_what_was_heard_and_stays_so(named):
    named.edit(ALL)
    named.edit({"op": "caption", "clip": "c1", "words": ["w2", "w3", "w4", "w5"], "text": None})
    heard = OFFICIAL.replace("ChatGPT", "чат джи пи ти")
    assert shown(named) == heard
    named.edit({"op": "set", "names": None})
    assert shown(named) == heard, "the person has said no to this one"


def test_one_word_of_a_name_brings_all_of_it_back(named):
    named.edit(ALL)
    answer = named.edit({"op": "caption", "clip": "c1", "words": ["w3"], "text": None})
    assert "чат джи пи ти" in shown(named)
    assert [note["code"] for note in answer["notes"]] == []


def test_a_correction_by_hand_is_not_touched(named):
    named.edit(ALL)
    named.edit({"op": "caption", "clip": "c1", "words": ["w9"], "text": "канале,"})
    named.edit({"op": "set", "names": "russian"})
    assert "ЧатГПТ нашёл нас в канале," in shown(named)


def test_all_the_names_of_the_reel_change_at_once(named):
    named.edit(ALL)
    named.edit({"op": "cut", "clip": "c1", "from": "w2", "to": "w6"})
    named.edit({"op": "set", "names": "russian"})
    assert shown(named) == "Привет нас в Телеграме, скачай из Апп Стора и навёл зум"
    named.edit({"op": "restore", "piece": named.reel.data["dropped"][0]["id"]})
    assert "ЧатГПТ" in shown(named), "what is cut out has changed too"
    named.edit({"op": "set", "names": "heard"})
    assert shown(named) == " ".join(SAID)
    named.edit({"op": "set", "names": None})
    assert shown(named) == OFFICIAL
    with pytest.raises(EditRefused):
        named.edit({"op": "set", "names": "loud"})


def test_an_older_reel_is_left_as_it_was(named):
    """It has no such field; its captions were read and agreed to."""
    del (data := named.reel.data)["captions"]["names"]
    jobs._write(named.project.folder / "reel.json", data)
    named.edit(ALL)
    assert shown(named) == " ".join(SAID)
    named.edit({"op": "set", "names": None})
    assert shown(named) == OFFICIAL


def test_a_question_is_answered_by_the_instruction(named):
    def asked():
        words = named.project.transcript("t1").words
        found = names_in(named.project, named.reel.data, words)
        return [(name.text, [word.id for word in run]) for name, run in found if not name.sure]

    assert asked() == [("Zoom", [f"w{len(SAID)}"])]
    named.edit(ALL)
    assert shown(named).endswith("навёл зум")
    named.edit({"op": "add_brief", "text": "Расскажи про созвоны в Zoom."})
    assert asked() == []
    named.edit({"op": "set", "names": None})
    assert shown(named).endswith("навёл Zoom")


TALK = "Мне нужен зум. Потом снова зум. Созвонимся в зуме. Это зум объектива".split()


@pytest.fixture
def asked(root) -> Bench:
    """ "зум" four times: twice nobody knows, then the words beside it tell."""
    bench = Bench(Project.create(root, by="agent", lang="ru"))
    words = [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(TALK)]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 400}
    bench.edit({"op": "add_source", **file, "transcript": bench.project.write_transcript(words)})
    bench.edit({**ALL, "to": f"w{len(TALK)}"})
    return bench


def questions(bench: Bench) -> list[str]:
    reel = bench.reel
    words = reel.words_of(reel.data["clips"][0]).words
    return [run[0].id for name, run in names_in(bench.project, reel.data, words) if not name.sure]


def test_one_answer_about_a_name_is_for_all_its_places(asked):
    """A talk of half an hour had twenty questions about seven names."""
    before = shown(asked)
    assert questions(asked) == ["w3", "w6"]
    answer = asked.edit({"op": "set", "meant": {"Zoom": True}})
    named = before.replace("нужен зум.", "нужен Zoom.").replace("снова зум.", "снова Zoom.")
    assert shown(asked) == named, "and the zoom of the lens, which was no question, stays"
    assert named.endswith("Это зум объектива")
    assert questions(asked) == []
    (note,) = [note for note in answer["notes"] if note["code"] == "names"]
    assert "Zoom" in note["text"]
    asked.undo()
    assert (shown(asked), questions(asked)) == (before, ["w3", "w6"])


def test_an_ordinary_word_is_not_asked_about_again(asked):
    before = shown(asked)
    asked.edit({"op": "set", "meant": {"Zoom": False}})
    assert (shown(asked), questions(asked)) == (before, [])
    assert "в Zoom." in before, "where the words beside it tell, it is the name all the same"
    asked.edit({"op": "set", "meant": {"Zoom": None}})
    assert questions(asked) == ["w3", "w6"], "the answer may be taken back"


def test_an_answer_given_before_the_cut_counts_in_the_cut(asked):
    asked.edit({"op": "cut", "clip": "c1", "from": "w1", "to": "w5"})
    asked.edit({"op": "set", "meant": {"Zoom": True}})
    piece = asked.reel.data["dropped"][0]["id"]
    asked.edit({"op": "restore", "piece": piece})
    assert "нужен Zoom." in shown(asked)


def test_an_answer_about_a_name_that_is_in_no_list_is_refused(asked):
    with pytest.raises(EditRefused, match="Zum"):
        asked.edit({"op": "set", "meant": {"Zum": True}})


def test_an_answer_with_no_name_in_it_does_not_take_the_others_back(asked):
    asked.edit({"op": "set", "meant": {"Zoom": True}})
    with pytest.raises(EditRefused, match="null"):
        asked.edit({"op": "set", "meant": {}})
    assert asked.reel.data["captions"]["meant"] == {"Zoom": True}


def test_the_words_of_the_person_are_kept_with_the_brand(named):
    home = named.project.folder.parent.parent
    brand.save(home, "kettle", {"name": "Чайник", "words": {"Телега": ["телеграм"]}})
    brand.save(home, "kettle", {"words": {"Стор": ["эпстор"]}})
    named.edit({"op": "set", "brand": "kettle"}, ALL)
    assert "нас в Телеге, скачай из Стора и" in shown(named)
    brand.save(home, "kettle", {"words": {"Телега": None}})
    assert brand.load(home, "kettle")["words"] == {"Стор": ["эпстор"]}
    named.edit({"op": "set", "names": None})
    assert "нас в Telegram, скачай из Стора и" in shown(named)
    brand.save(home, "tea", {"words": {"Телеграф": ["телеграм"]}})
    answer = named.edit({"op": "set", "brand": "tea"})
    assert "нас в Телеграфе, скачай из App Store и" in shown(named), "a brand brings its words"
    (note,) = [note for note in answer["notes"] if note["code"] == "names"]
    assert "Телеграфе" in note["text"] and "ChatGPT" not in note["text"], "only what has changed"
    named.edit({"op": "set", "names": None, "lang": "de"})
    assert "нас в Телеграфе, скачай из эпстора и" in shown(named), "and its language"
    for wrong in ({"Стор": "эпстор"}, {"  ": []}, ["эпстор"]):
        with pytest.raises(brand.BadBrand):
            brand.save(home, "kettle", {"words": wrong})


def test_a_figure_in_the_name_of_a_thing_is_no_strange_number(root):
    bench = Bench(Project.create(root, by="agent", lang="ru"))
    words = [
        (text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate("Мы би ту би компания".split())
    ]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 90}
    bench.edit(
        {"op": "add_source", **file, "transcript": bench.project.write_transcript(words)},
        {"op": "add_clip", "src": "s1", "from": "w1", "to": "w5", "after": "end"},
    )
    assert shown(bench) == "Мы B2B компания"
    assert [f for f in checks.written(bench.project, bench.reel) if f["code"] == "number"] == []


# --- what a second model has heard ------------------------------------------------------------


@pytest.fixture
def twice(root) -> Bench:
    """Heard by TinyASR and by Whisper: the second one has another word in three places."""
    bench = Bench(Project.create(root, by="agent", lang="ru"))
    said = "Заходи в эпстор и бери ютьюбинг, это недорого чай там".split()
    words = [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(said)]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 200}
    transcript = bench.project.write_transcript(words)
    bench.edit({"op": "add_source", **file, "transcript": transcript})
    bench.edit({"op": "add_clip", "src": "s1", "from": "w1", "to": "w9", "after": "end"})
    other = [["w3", 1, "Webster"], ["w6", 1, "ютуб,"], ["w9", 2, "чайник нам"]]
    note = {"sha256": "a" * 64, "words": 10, "unsure": [["w6", 0.3]], "other": other}
    jobs._write(jobs._analysis_path(bench.project, "s1"), note)
    return bench


NAMED = {"words": ["w6"], "heard": "ютьюбинг,", "other": "YouTube,"}
KETTLE = {"words": ["w9", "w10"], "heard": "чай там", "other": "чайник нам"}


def told(bench: Bench) -> list[dict]:
    return jobs.heard_otherwise(bench.project, bench.reel, "s1")


def test_the_lists_go_before_a_second_model_and_write_its_names_too(twice):
    assert told(twice) == [NAMED, KETTLE], "эпстор is App Store, whatever another model hears"


def test_what_a_hand_has_written_is_no_longer_asked_about_and_an_undo_asks_again(twice):
    twice.edit({"op": "caption", "clip": "c1", "words": ["w6"], "text": "ютубинг,"})
    assert told(twice) == [KETTLE]
    twice.undo()
    assert told(twice) == [NAMED, KETTLE]


def test_the_lists_go_first_also_before_anything_is_in_the_reel(twice):
    """The agent reads the speech before it cuts: there are no caption fixes yet."""
    twice.undo()
    assert not twice.reel.data["clips"]
    assert told(twice) == [NAMED, KETTLE]


def test_a_word_that_may_be_a_name_stays_a_question(twice):
    note = {"sha256": "a" * 64, "words": 10, "other": [["w6", 1, "зум"]]}
    jobs._write(jobs._analysis_path(twice.project, "s1"), note)
    assert [row["other"] for row in told(twice)] == ["зум"], "and is not made Zoom unasked"


def test_a_second_model_changes_nothing_by_itself(twice):
    assert "ютьюбинг," in shown(twice)
    assert twice.project.transcript("t1").text(5, 6) == "ютьюбинг,"
    assert "other" not in str(twice.reel.data)


def test_a_reading_that_differs_only_in_the_name_the_lists_know_is_no_question(twice):
    note = {"sha256": "a" * 64, "words": 10, "other": [["w6", 1, "ютьюбинг,"]]}
    jobs._write(jobs._analysis_path(twice.project, "s1"), note)
    assert told(twice) == []


def test_a_doubtful_name_keeps_the_words_of_the_second_model_too(root):
    """Settled by its sentence it is no question; without a hint both questions stay."""
    bench = Bench(Project.create(root, by="agent", lang="ru"))
    said = "Мне нравится зум. Созвонимся в зуме завтра".split()
    words = [(text, i * 0.4, i * 0.4 + 0.3) for i, text in enumerate(said)]
    file = {"file": "sources/s1.mp4", "sha256": "a" * 64, "kind": "video", "frames": 200}
    transcript = bench.project.write_transcript(words)
    bench.edit({"op": "add_source", **file, "transcript": transcript})
    note = {"sha256": "a" * 64, "words": 7, "other": [["w3", 1, "шум."], ["w6", 1, "шуме"]]}
    jobs._write(jobs._analysis_path(bench.project, "s1"), note)
    first = {"words": ["w3"], "heard": "зум.", "other": "шум."}
    for edits in ([], [{**ALL, "to": "w7"}]):  # before and after it comes into the reel
        if edits:
            bench.edit(*edits)
        assert told(bench) == [first]
        found = names_in(bench.project, bench.reel.data, bench.project.transcript(transcript).words)
        assert [(name.text, name.sure) for name, _ in found] == [("Zoom.", False), ("Zoom", True)]
