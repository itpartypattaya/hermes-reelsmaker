"""The environment of our own: made once, only whole, and only after a yes."""

import os
import subprocess
import sys
import time

import pytest

from reelsmaker import environment, jobs


@pytest.fixture
def small(tmp_path, monkeypatch):
    """A real environment without a single package, so that no test needs a network."""
    listing = tmp_path / "requirements.txt"
    listing.write_text("# nothing\n", encoding="utf-8")
    monkeypatch.setattr(environment, "REQUIREMENTS", listing)
    monkeypatch.setattr(environment, "NEEDED", ("json",))
    home = tmp_path / "Мои данные"
    home.mkdir()
    return home


def quiet(**state):
    pass


@pytest.mark.parametrize("uv", [True, False])
def test_it_is_made_and_used(small, monkeypatch, uv):
    if uv and not environment.shutil.which("uv"):
        pytest.skip("uv is not in PATH")
    if not uv:
        monkeypatch.setattr(environment.shutil, "which", lambda name: None)
    python = environment.install(small, quiet)
    monkeypatch.setattr(environment, "NEEDED", ("no_such_module",))
    assert environment.python_for_media(small) == python
    said = subprocess.run(
        [python, "-c", "import sys; print(ascii(sys.prefix))"], capture_output=True
    )
    assert "env-" in said.stdout.decode()


def test_a_half_made_one_is_not_used_and_is_made_again(small, monkeypatch):
    python = environment.install(small, quiet)
    place = environment._place(small)
    (place / environment.READY).unlink()
    (place / "rubbish").touch()
    monkeypatch.setattr(environment, "NEEDED", ("no_such_module",))
    with pytest.raises(environment.NoLibraries):
        environment.python_for_media(small)
    monkeypatch.setattr(environment, "NEEDED", ("json",))
    assert environment.install(small, quiet) == python
    assert not (place / "rubbish").exists()


def test_new_requirements_make_a_new_one_and_remove_the_old(small):
    old = environment.install(small, quiet)
    environment.REQUIREMENTS.write_text("# other pins\n", encoding="utf-8")
    new = environment.install(small, quiet)
    assert new != old
    assert len(list(small.glob("env-*"))) == 1


def test_folders_of_somebody_else_are_left_alone(small):
    (small / "env-backup").mkdir()
    (small / "env-backup" / "letter.txt").touch()
    environment.install(small, quiet)
    assert (small / "env-backup" / "letter.txt").exists()


def test_a_stop_ends_a_long_download_at_once(tmp_path):
    """The command would write its mark after three seconds."""
    mark = tmp_path / "mark"
    script = f"import time, pathlib; time.sleep(3); pathlib.Path({str(mark)!r}).touch()"
    asked = []

    def say():
        asked.append(1)
        if len(asked) > 1:
            raise jobs.Stopped

    began = time.monotonic()
    with pytest.raises(jobs.Stopped):
        environment.watched([sys.executable, "-c", script], say, 60, dict(os.environ))
    assert time.monotonic() - began < 2.5
    time.sleep(3)
    assert not mark.exists()


def test_a_failed_install_is_told_and_leaves_nothing_that_looks_ready(small):
    listing = "no-such-package-at-all @ file:///nowhere\n"
    environment.REQUIREMENTS.write_text(listing, encoding="utf-8")
    with pytest.raises(environment.ProjectError, match="were not installed"):
        environment.install(small, quiet)
    assert not list(small.glob("env-*/ready"))


def test_the_question_names_the_sizes_and_the_places(small, monkeypatch):
    monkeypatch.setattr(environment, "NEEDED", ("no_such_module",))
    with pytest.raises(environment.NoLibraries) as asked:
        environment.python_for_media(small)
    for part in (
        "450 MB",
        "pypi.org",
        "40 MB from raw.githubusercontent.com",
        "faces, 0.2 MB from media.githubusercontent.com",
        "Ask the person",
    ):
        assert part in str(asked.value)


def test_setup_brings_the_libraries_and_then_the_model(small, empty, monkeypatch):
    asked = []
    monkeypatch.setattr(jobs, "helper", lambda *arguments, **options: asked.append(arguments))
    jobs._setup(empty.project, {"options": {"home": str(small)}}, quiet)
    assert [(call[0], call[1]) for call in asked] == [(environment.install(small, quiet), "model")]
