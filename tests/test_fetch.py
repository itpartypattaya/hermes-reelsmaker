"""The file behind a link of a cloud disk, against a stand-in on this computer."""

import hashlib
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from disk import DATA, GOOGLE, LINK, OTHER, YANDEX, Disk, lead

from reelsmaker import fetch

DROPBOX = "https://www.dropbox.com/scl/fi/x/a.mov?rlkey=1&dl=0"
SHA = hashlib.sha256(DATA).hexdigest()


@pytest.fixture
def disk(monkeypatch):
    server = Disk()
    monkeypatch.setattr(fetch, "dial", lead(server.server_port, fetch.dial))
    monkeypatch.setattr(fetch, "PAUSES", (0,) * 5)
    yield server
    server.drip = False
    server.shutdown()
    server.server_close()


def locate(link=LINK, check=lambda url: None):
    return fetch.locate(link, check)


def get(folder: Path, link=LINK, tick=lambda have: None) -> Path:
    return fetch.download(locate(link), folder / "in", tick)


def refused(link=LINK, **more) -> fetch.BadLink:
    with pytest.raises(fetch.BadLink) as error:
        locate(link, **more)
    return error.value


def alone(path: Path) -> list[str]:
    """Nothing but the finished file is left beside it."""
    return [each.name for each in path.parent.iterdir() if each != path]


# --- from a link to the file ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("link", "asked"),
    [
        (LINK, "/a.mov"),
        (YANDEX, "/signed/1"),
        (GOOGLE, "/download"),
        (DROPBOX, "/once/2"),
        ("https://cloud.mail.ru/public/Ab1/Cd2", "/g/Ab1/Cd2"),
        ("https://www.icloud.com/iclouddrive/0a1b2c#IMG_1", "/i/file"),
    ],
)
def test_a_share_link_of_every_disk_leads_to_the_original(disk, tmp_path, link, asked):
    file = get(tmp_path, link)
    assert file.read_bytes() == DATA
    assert file.suffix == ".mov"
    assert disk.asked[-1] == (asked, 0)


def test_the_person_is_told_about_a_file_that_is_no_video_before_it_is_downloaded(disk):
    disk.name = "Архив.zip"
    assert "“Архив.zip”: it is no video, photo or music" in str(refused())
    assert disk.sent == 0


def test_a_russian_name_from_the_headers_is_readable(disk):
    disk.name = "Отпуск.MOV"
    found = locate()
    assert (found["name"], found["suffix"]) == ("Отпуск.MOV", ".mov")


def test_a_name_is_never_a_path(disk):
    disk.name = "../../up/a.mov"
    assert locate()["name"] == "a.mov"


@pytest.mark.parametrize(
    ("link", "code"),
    [
        ("https://files.example/page", "page"),
        ("https://files.example/quota", "quota"),
        ("https://drive.google.com/drive/folders/1mJNhFKvzZabcdefghijklmnop", "folder"),
        ("https://www.dropbox.com/scl/fo/abc/h?dl=0", "folder"),
        ("https://files.example/signed/7", "private"),
        ("https://files.example/jump?to=https://accounts.google.com/v3", "private"),
        ("https://files.example/jump?to=/jump?to=/a", "bad_file"),
    ],
)
def test_what_is_not_a_file_is_told_apart(disk, link, code):
    disk.name = ""
    assert refused(link).code == code


def test_a_folder_of_yandex_is_told_from_a_file(disk):
    disk.listed = {"type": "dir"}
    assert refused(YANDEX).code == "folder"


@pytest.mark.parametrize(
    "to",
    [
        "https://127.0.0.1/a",
        "https://localhost/a",
        "https://[::1]/a",
        "https://[::ffff:127.0.0.1]/a",
        "https://[fec0::1]/a",
        "https://[64:ff9b::7f00:1]/a",
        "https://[2002:7f00:1::1]/a",
        "https://[2001:0:7f00:1::1]/a",
        "https://[::127.0.0.1]/a",
        "https://[::ffff:0:7f00:1]/a",
        "https://169.254.169.254/latest",
        "https://inner.example/a",
        "http://files.example/a.mov",
        "https://files.example:8443/a.mov",
        "https://name:word@files.example/a.mov",
        "file:///C:/Users/a.mov",
    ],
)
def test_no_link_and_no_redirect_leads_inside(disk, monkeypatch, to):
    """This computer, the home network and plain http, whatever the address looks like."""
    real = socket.getaddrinfo

    def names(host, *rest, **more):
        if host == "inner.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))]
        return real(host, *rest, **more)

    monkeypatch.setattr(socket, "getaddrinfo", names)
    assert refused(to).code == "address"
    assert refused(f"https://files.example/jump?to={to}").code == "address"


def test_hermes_is_asked_about_the_link_and_about_every_address(disk):
    seen = []
    jump = f"https://files.example/jump?to={LINK}"
    found = locate(jump, check=lambda url: seen.append(url))
    assert (seen[0], found["url"]) == (jump, LINK)
    assert LINK in seen
    assert set(seen) == {jump, LINK}
    seen.clear()
    assert locate(DROPBOX, check=lambda url: seen.append(url))["url"] == seen[-1]
    # A disk that the owner has forbidden is refused by the link itself, before any request.
    disk.asked.clear()
    forbidden = refused(GOOGLE, check=lambda url: "forbidden" if "drive.google" in url else None)
    assert "forbidden" in str(forbidden)
    assert disk.asked == []
    refused(
        f"https://files.example/jump?to={YANDEX}",
        check=lambda url: "forbidden" if url == YANDEX else None,
    )
    assert disk.asked == [("/jump", 0)]


def test_the_worker_goes_only_to_the_address_that_was_checked(disk, tmp_path):
    """Nobody can be asked there, so a redirect ends the work instead of being followed."""
    found = locate()
    disk.asked.clear()
    with pytest.raises(fetch.Stale):
        moved = {**found, "url": f"https://files.example/jump?to={LINK}"}
        fetch.download(moved, tmp_path / "in", lambda have: None)
    assert disk.asked == [("/jump", 0)]


def test_the_host_is_named_without_a_port(disk):
    """Yandex signs its addresses for the bare name and answers 401 to "name:443"."""
    locate()
    assert disk.hosts == {"files.example"}


@pytest.mark.parametrize(
    ("odd", "code"),
    [
        ({"Content-Encoding": "gzip", "Content-Length": "100"}, "page"),
        ({"Content-Length": "-5"}, "size"),
        ({"Content-Length": "many"}, "size"),
        ({"Content-Length": "0"}, "size"),
        ({}, "size"),
    ],
)
def test_an_answer_without_a_believable_length_is_refused(disk, odd, code):
    disk.odd = odd
    assert refused("https://files.example/odd").code == code


def test_a_file_over_the_limit_is_refused_before_it_fills_the_disk(disk, monkeypatch):
    monkeypatch.setattr(fetch, "MOST", 1_000_000)
    assert refused().code == "too_big"


def test_room_is_needed_for_the_file_and_its_copy(disk, tmp_path, monkeypatch):
    free = [2 * len(DATA) + fetch.SPARE]
    monkeypatch.setattr(fetch.shutil, "disk_usage", lambda place: type("", (), {"free": free[0]}))
    fetch.room_for(locate(), tmp_path)
    free[0] -= 1
    with pytest.raises(fetch.BadLink, match="no room"):
        fetch.room_for(locate(), tmp_path)


def test_the_size_that_the_disk_names_has_to_be_the_size_it_gives(disk):
    disk.listed = {"size": len(DATA) + 1}
    assert refused(YANDEX).code == "size"


# --- the file ---------------------------------------------------------------------------------


def test_a_download_goes_on_after_breaks(disk, tmp_path):
    disk.cuts = 3
    file = get(tmp_path)
    assert file.read_bytes() == DATA
    assert alone(file) == []
    assert disk.sent == len(DATA), "something was downloaded twice"


def test_a_download_goes_on_after_its_process_was_killed(disk, tmp_path):
    disk.slow = 0.02
    script = (
        "import sys, pathlib; sys.path[:0] = sys.argv[3:]\n"
        "import socket; from reelsmaker import fetch\n"
        "fetch.dial = lambda host: socket.create_connection(('127.0.0.1', int(sys.argv[1])))\n"
        f"found = fetch.locate({LINK!r}, lambda url: None)\n"
        "fetch.download(found, pathlib.Path(sys.argv[2]), lambda have: None)\n"
    )
    root = str(Path(__file__).resolve().parent.parent)
    child = [sys.executable, "-c", script, str(disk.server_port), str(tmp_path / "in"), root]
    process = subprocess.Popen(child, stdin=subprocess.DEVNULL)
    part = fetch.parts_of(locate(), tmp_path / "in")[1]
    end = time.monotonic() + 20
    while time.monotonic() < end and not (part.exists() and part.stat().st_size > 1_000_000):
        time.sleep(0.01)
    process.kill()
    process.wait()
    kept = part.stat().st_size
    assert 1_000_000 < kept < len(DATA)
    disk.slow = 0
    disk.asked.clear()
    assert get(tmp_path).read_bytes() == DATA
    assert disk.asked == [("/a.mov", 0), ("/a.mov", kept)]


def test_an_expired_address_is_told_and_the_part_waits_for_the_new_one(disk, tmp_path):
    found = locate(YANDEX)
    disk.cuts = 1
    with pytest.raises(fetch.Stale):
        fetch.download(found, tmp_path / "in", lambda have: setattr(disk, "token", 9))
    assert fetch.kept(found, tmp_path / "in") == disk.cut_at
    assert get(tmp_path, YANDEX).read_bytes() == DATA
    assert disk.sent == len(DATA)


def test_an_address_for_one_request_is_not_spent_before_the_download(disk, tmp_path):
    """Seen on the real Dropbox: the second request to a direct address is answered 403."""
    disk.cuts = 1
    with pytest.raises(fetch.Stale):
        get(tmp_path, DROPBOX)
    assert get(tmp_path, DROPBOX).read_bytes() == DATA
    assert disk.sent == len(DATA)


def test_a_file_that_never_comes_whole_is_not_handed_over(disk, tmp_path):
    disk.cuts, disk.cut_at = 99, 0
    with pytest.raises(fetch.Lost, match="goes on from there"):
        get(tmp_path)
    assert [path.suffix for path in (tmp_path / "in").iterdir()] == [".part"]


def test_a_checksum_that_differs_is_noticed(disk, tmp_path):
    disk.listed = {"sha256": "0" * 64}
    with pytest.raises(fetch.BadLink, match="damaged"):
        get(tmp_path, YANDEX)
    assert list((tmp_path / "in").iterdir()) == []


def test_halves_of_two_files_are_never_glued(disk, tmp_path):
    """The person has put another file under the same link after a break."""

    def swap(have):
        if have >= disk.cut_at:
            disk.data = OTHER

    disk.cuts = 1
    with pytest.raises(fetch.Stale, match="Another file"):
        get(tmp_path, tick=swap)
    file = get(tmp_path)
    assert file.read_bytes() == OTHER
    assert alone(file) == []


@pytest.mark.parametrize("mark", [None, lambda data: ("ETag", 'W/"1"')])
def test_without_a_reliable_mark_a_break_means_from_the_beginning(disk, tmp_path, mark):
    disk.mark = mark
    disk.cuts = 1
    assert get(tmp_path, tick=lambda have: setattr(disk, "data", OTHER)).read_bytes() == OTHER


def test_a_checksum_is_as_good_as_a_mark(disk, tmp_path):
    disk.mark = None
    disk.cuts = 1
    disk.listed = {"sha256": SHA}
    assert get(tmp_path, YANDEX).read_bytes() == DATA
    assert disk.sent == len(DATA)


def test_a_server_that_cannot_go_on_gives_the_file_from_the_beginning(disk, tmp_path):
    disk.ranges = False
    found = locate()
    disk.cuts = 1
    file = fetch.download(found, tmp_path / "in", lambda have: None)
    assert (file.read_bytes(), disk.cuts) == (DATA, 0)


def test_only_the_promised_bytes_are_taken(disk, tmp_path):
    """The file comes in parts, each with something more behind it."""
    disk.at_most = lambda first, size: min(first + 999_999, size - 1)
    assert get(tmp_path).read_bytes() == DATA


def test_an_impossible_part_is_refused(disk, tmp_path):
    disk.at_most = lambda first, size: size + 6
    calls = []

    def tick(have):
        calls.append(have)
        assert len(calls) < 5000, "round and round"

    with pytest.raises(fetch.BadLink, match="impossible"):
        get(tmp_path, tick=tick)


def test_a_part_longer_than_the_file_is_not_trusted(disk, tmp_path):
    part = fetch.parts_of(locate(), tmp_path / "in")[1]
    part.parent.mkdir()
    part.write_bytes(DATA + b"rubbish")
    assert get(tmp_path).read_bytes() == DATA


def test_a_dripping_server_is_given_up(disk, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "SLOW", (10_000, 0.3))
    disk.drip = True
    said = []

    def run():
        try:
            get(tmp_path)
        except fetch.Lost as error:
            said.append(str(error))

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(15)
    assert said, "it still waits"


def test_a_stop_is_heard_while_the_line_is_down_and_the_part_stays(disk, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "PAUSES", (15,))
    disk.cuts = 99
    calls = []

    def tick(have):
        calls.append(have)
        if have == disk.cut_at and calls.count(have) > 1:
            raise KeyboardInterrupt

    began = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        get(tmp_path, tick=tick)
    assert time.monotonic() - began < 10
    assert fetch.kept(locate(), tmp_path / "in") == disk.cut_at
