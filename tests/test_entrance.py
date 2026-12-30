"""The page for uploads from a phone, driven by the same requests that the page sends."""

import hashlib
import http.client
import io
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from reelsmaker import entrance, jobs
from reelsmaker.entrance import PIECE

ROOT = Path(__file__).resolve().parent.parent
BIG = random.Random(4).randbytes(3 * PIECE + 1234)


class Phone:
    """What the page does, without a browser."""

    def __init__(self, url: str):
        self.at = urlsplit(url)

    def ask(self, path: str, body: bytes | None = None, **headers) -> tuple[int, dict]:
        line = http.client.HTTPConnection(self.at.hostname, self.at.port, timeout=20)
        line.request("POST" if body is not None else "GET", self.at.path + path, body, headers)
        answer = line.getresponse()
        said = answer.read()
        line.close()
        kind = answer.headers.get_content_type()
        return answer.status, json.loads(said) if kind == "application/json" else {}

    def begin(self, data: bytes, name: str = "IMG_0001.MOV", size: int | None = None):
        mark = hashlib.sha256(data[:65536] + data[-65536:]).hexdigest()
        asked = {"name": name, "size": len(data) if size is None else size, "mark": mark}
        return self.ask("begin", json.dumps(asked).encode())

    def piece(self, number: str, data: bytes, at: int):
        part = data[at : at + PIECE]
        return self.ask(f"{number}?at={at}&sha={hashlib.sha256(part).hexdigest()}", part)

    def send(self, data: bytes, name: str = "IMG_0001.MOV", upto: int | None = None) -> str:
        begun = self.begin(data, name)[1]
        number, have = begun["upload"], begun["have"]
        while have < (upto or len(data)):
            have = self.piece(number, data, have)[1]["have"]
        if upto is None:
            assert self.ask(f"{number}/end", b"")[0] == 200
        return number

    def cut(self, number: str, data: bytes, at: int) -> None:
        """Half of a piece, and the line is gone."""
        part = data[at : at + PIECE]
        sha = hashlib.sha256(part).hexdigest()
        line = http.client.HTTPConnection(self.at.hostname, self.at.port, timeout=20)
        line.putrequest("POST", f"{self.at.path}{number}?at={at}&sha={sha}")
        line.putheader("Content-Length", str(len(part)))
        line.endheaders()
        line.send(part[: len(part) // 2])
        line.sock.shutdown(socket.SHUT_RDWR)
        line.close()

    def until(self, number: str, *states: str, limit: float = 30) -> dict:
        end = time.monotonic() + limit
        while time.monotonic() < end:
            for file in self.ask("report")[1]:
                if file["upload"] == number and file["state"] in states:
                    return file
            time.sleep(0.05)
        raise AssertionError(self.ask("report"))


def opened(project, minutes=5) -> tuple[subprocess.Popen, Phone]:
    """The real process, without the tunnel."""
    command = [sys.executable, "-P", "-m", "reelsmaker", "entrance"]
    command += [str(project.folder), str(minutes), "local"]
    (project.folder / "jobs" / "entrance.json").unlink(missing_ok=True)  # as `start` does
    path = os.pathsep.join([str(ROOT), os.environ.get("PYTHONPATH", "")])
    process = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": path}
    )
    end = time.monotonic() + 20
    while time.monotonic() < end:
        state = entrance.status(project)
        if state and state["state"] == "open":
            return process, Phone(state["url"])
        time.sleep(0.05)
    process.kill()
    process.wait()
    raise AssertionError("it did not open")


@pytest.fixture
def page(empty):
    process, phone = opened(empty.project)
    phone.process, phone.project = process, empty.project
    phone.folder = empty.project.folder / "uploads"
    yield phone
    entrance.close(empty.project)
    process.wait(20)


# --- files ------------------------------------------------------------------------------------


def test_a_photo_from_the_phone_becomes_a_material_of_the_reel(page):
    Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")
    out = io.BytesIO()
    Image.frombytes("RGB", (1300, 1200), BIG[: 1300 * 1200 * 3]).save(out, "PNG")
    data = out.getvalue()
    assert len(data) > PIECE
    number = page.send(data, "Вывеска.png")
    assert page.until(number, "done", "bad")["state"] == "done"
    source = page.project.load().data["sources"][0]
    assert (page.project.folder / source["file"]).exists()
    assert [path.suffix for path in page.folder.iterdir()] == [".json"], "a copy is left"
    # The answer was lost on its way, or the same photo is chosen again: it is not sent twice.
    assert page.begin(data, "Вывеска.png")[1]["have"] == len(data)


def test_one_file_chosen_in_two_ways_has_both_names(page):
    """A gallery and a file manager call the same photo differently."""
    Image = pytest.importorskip("PIL.Image", reason="photos are read with Pillow")
    out = io.BytesIO()
    Image.new("RGB", (300, 400), "#305090").save(out, "PNG")
    number = page.send(out.getvalue(), "Вывеска.png")
    page.begin(out.getvalue(), "1000001.png")  # it may still be on its way into the reel
    page.until(number, "done")
    page.begin(out.getvalue(), "третье имя.png")
    source = page.project.load().data["sources"][0]
    known = jobs.names(page.project)[source["sha256"]]
    assert known == ["Вывеска.png", "1000001.png", "третье имя.png"]


def test_a_file_that_cannot_be_opened_is_named_and_may_be_sent_again(page):
    number = page.send(BIG)
    said = page.until(number, "done", "bad")
    assert said["state"] == "bad"
    assert number not in said["error"]
    assert page.begin(BIG)[1] == {"upload": number, "have": 0}
    assert page.piece(number, BIG, 0)[1] == {"have": PIECE}


def test_a_broken_line_costs_one_piece(page):
    number = page.send(BIG, upto=PIECE)
    page.cut(number, BIG, PIECE)
    assert page.begin(BIG)[1] == {"upload": number, "have": PIECE}
    page.send(BIG, upto=len(BIG))
    assert (page.folder / number).read_bytes() == BIG


def test_another_entrance_to_the_same_reel_goes_on_with_the_file(page):
    number = page.send(BIG, upto=2 * PIECE)
    page.process.kill()
    page.process.wait()
    process, phone = opened(page.project)
    assert phone.at.path != page.at.path, "a key is for one time"
    assert phone.begin(BIG)[1] == {"upload": number, "have": 2 * PIECE}
    entrance.close(page.project)
    process.wait(20)


def test_a_file_that_came_before_a_crash_is_still_taken(page):
    number = page.send(BIG, upto=len(BIG))
    page.process.kill()
    page.process.wait()
    note = page.folder / f"{number}.json"
    note.write_text(json.dumps({**json.loads(note.read_text("utf-8")), "state": "taking"}))
    process, phone = opened(page.project)
    assert phone.until(number, "bad", "done")
    entrance.close(page.project)
    process.wait(20)


def test_a_piece_sent_twice_is_written_once(page):
    number = page.send(BIG, upto=PIECE)
    assert page.piece(number, BIG, 0)[1] == {"have": PIECE}
    assert (page.folder / number).stat().st_size == PIECE


def test_a_spoilt_piece_is_not_written(page):
    number = page.send(BIG, upto=PIECE)
    right = hashlib.sha256(BIG[PIECE : 2 * PIECE]).hexdigest()
    spoilt = b"x" + BIG[PIECE + 1 : 2 * PIECE]
    assert page.ask(f"{number}?at={PIECE}&sha={right}", spoilt) == (409, {"code": "spoilt"})
    assert (page.folder / number).stat().st_size == PIECE


def test_more_than_was_promised_is_not_taken(page):
    number = page.begin(BIG, size=100)[1]["upload"]
    assert page.piece(number, BIG, 0)[0] == 400
    assert page.ask("begin", b"x" * (PIECE + 1)) == (413, {"code": "too_long"})
    assert not (page.folder / number).exists()


def test_an_unfinished_file_is_not_taken_into_the_reel(page):
    number = page.send(BIG, upto=PIECE)
    assert page.ask(f"{number}/end", b"")[0] == 409
    assert page.until(number, "coming")["have"] == PIECE


@pytest.mark.parametrize(
    ("name", "size", "code"),
    [
        ("a.mp4", 0, "empty"),
        ("a.mp4", (4 << 30) + 1, "too_big"),
        ("a.exe", 100, "not_media"),
        ("a", 100, "not_media"),
    ],
)
def test_what_cannot_be_taken_is_said_before_it_is_sent(page, name, size, code):
    status, said = page.begin(b"x" * 100, name, size)
    assert (status >= 400, said) == (True, {"code": code})


def test_a_full_disk_is_said_before_the_file_is_sent(empty, monkeypatch):
    uploads = entrance.Uploads(empty.project)
    usage = SimpleNamespace(free=2 * 1000 + entrance.SPARE - 1)
    monkeypatch.setattr(entrance.shutil, "disk_usage", lambda place: usage)
    with pytest.raises(entrance.Refused, match="no_space"):
        uploads.begin("a.mp4", 1000, "")
    usage.free += 1
    assert uploads.begin("a.mp4", 1000, "")["have"] == 0


@pytest.mark.parametrize("number", ["u-../../x", "..", "u-0123456789abcdeg", "u-0123456789abcdef"])
def test_a_number_is_never_a_path(page, number):
    (page.project.folder / "x.json").write_text("{}")
    assert page.piece(number, b"x", 0)[0] in (400, 409)
    assert not (page.project.folder / "x").exists()


# --- the door ---------------------------------------------------------------------------------


def test_without_the_key_there_is_nothing(page):
    key = page.at.path.strip("/")
    assert len(key) == 32, "192 random bits"
    for path in ("/", f"/{key[:-1]}/", f"/{key}x/report", "/report", "//"):
        stranger = Phone(f"http://127.0.0.1:{page.at.port}{path}")
        assert stranger.ask("")[0] == 404, path
        assert stranger.ask("begin", b"{}")[0] == 404, path


def test_the_page_is_closed_when_asked_and_when_its_time_is_over(empty):
    process, phone = opened(empty.project)
    assert phone.ask("")[0] == 200
    entrance.close(empty.project)
    process.wait(20)
    assert entrance.status(empty.project) is None
    with pytest.raises(OSError):
        phone.ask("")
    process, phone = opened(empty.project, minutes=0.02)
    process.wait(20)
    assert entrance.status(empty.project) is None


def test_files_on_their_way_keep_it_open_but_not_for_ever(empty, monkeypatch):
    page = entrance.Page(empty.project, 0.5)
    page.longer()
    assert page.ends - time.time() > entrance.LONGER - 5
    page.began = time.time() - entrance.LONGEST + 60
    page.ends = time.time() + 30
    page.longer()
    assert page.ends - time.time() < 61
    page.server_close()


def test_the_page_opens_without_asking_the_network_for_its_own_name(empty, monkeypatch):
    """A server of Python does it by itself, and on macOS the answer may take half a minute."""
    asked = []
    monkeypatch.setattr(socket, "getfqdn", lambda name="": asked.append(name) or name)
    entrance.Page(empty.project, 1).server_close()
    assert asked == []


def test_it_listens_on_this_computer_only(empty):
    page = entrance.Page(empty.project, 1)
    assert page.server_address[0] == "127.0.0.1"
    page.server_close()


def test_the_page_brings_nothing_from_elsewhere(page):
    line = http.client.HTTPConnection("127.0.0.1", page.at.port, timeout=20)
    line.request("GET", page.at.path)
    answer = line.getresponse()
    html = answer.read().decode()
    line.close()
    assert "default-src 'none'" in answer.headers["Content-Security-Policy"]
    assert answer.headers["Referrer-Policy"] == "no-referrer"
    assert "http://" not in html and "https://" not in html
    assert f"PIECE = {PIECE}" in html


# --- the tunnel -------------------------------------------------------------------------------

CLOUDFLARED = """
import http.server, json, socketserver, sys
port = int(sys.argv[sys.argv.index("--metrics") + 1].rpartition(":")[2])
class Metrics(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = json.dumps({"hostname": "made-up.trycloudflare.com"}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
socketserver.TCPServer(("127.0.0.1", port), Metrics).serve_forever()
"""


@pytest.fixture
def cloudflared(monkeypatch):
    """A stand-in program. `known` is whether the world knows the name of the tunnel."""
    world = SimpleNamespace(known=True, commands=[], processes=[], script=CLOUDFLARED)

    def popen(command, **more):
        world.commands.append(command)
        world.processes.append(
            subprocess.Popen([sys.executable, "-c", world.script, *command[1:]], **more)
        )
        return world.processes[-1]

    known = {name: getattr(subprocess, name) for name in ("DEVNULL",)}
    known["CREATE_NO_WINDOW"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    monkeypatch.setattr(entrance, "subprocess", SimpleNamespace(Popen=popen, **known))
    monkeypatch.setattr(entrance, "tunnel_program", lambda: "cloudflared")
    real = entrance.Tunnel._ask

    def ask(self, url, headers=None):
        if url.startswith("https://1.1.1.1/"):
            return {"Answer": [{}]} if world.known else {}
        return real(self, url, headers)

    monkeypatch.setattr(entrance.Tunnel, "_ask", ask)
    yield world
    for process in world.processes:
        process.kill()
        process.wait()


def test_the_tunnel_leads_to_the_page_and_ends_with_it(empty, cloudflared):
    thread = threading.Thread(target=entrance.serve, args=(empty.project, 1))
    thread.start()
    end = time.monotonic() + 20
    while (entrance.status(empty.project) or {}).get("state") != "open":
        assert time.monotonic() < end
        time.sleep(0.05)
    url = entrance.status(empty.project)["url"]
    assert url.startswith("https://made-up.trycloudflare.com/")
    command = cloudflared.commands[0]
    assert command[command.index("--url") + 1].startswith("http://127.0.0.1:")
    # The settings of the person might send the tunnel somewhere else.
    assert Path(command[command.index("--config") + 1]).read_bytes() == b""
    entrance.close(empty.project)
    thread.join(20)
    assert cloudflared.processes[0].poll() is not None, "the tunnel is still there"


def test_a_name_that_leads_nowhere_is_not_given_to_the_person(empty, cloudflared):
    """Seen with the real Cloudflare: the tunnel is up, and its name exists nowhere."""
    cloudflared.known = False
    tunnel = entrance.Tunnel(1, empty.project.folder)
    with pytest.raises(entrance.NoEntrance, match="leads nowhere"):
        tunnel.host(wait=3)
    tunnel.close()


def test_a_tunnel_that_ended_is_not_waited_for(empty, cloudflared):
    cloudflared.script = "raise SystemExit(3)"
    tunnel = entrance.Tunnel(1, empty.project.folder)
    began = time.monotonic()
    with pytest.raises(entrance.NoEntrance, match="code 3"):
        tunnel.host(wait=30)
    assert time.monotonic() - began < 15


def test_without_the_program_the_person_hears_of_another_way(monkeypatch):
    monkeypatch.setattr(entrance.shutil, "which", lambda name: None)
    with pytest.raises(entrance.NoEntrance, match="link of a cloud disk"):
        entrance.tunnel_program()


def test_nothing_is_running_before(empty):
    assert entrance.status(empty.project) is None
    entrance.close(empty.project)  # is no error
    assert not jobs.held(empty.project.folder / "jobs" / "entrance.lock")


# --- the script of the page -------------------------------------------------------------------


def read_by_the_person(scene: str, how: str = "") -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node runs the script of the page, it is not here")
    script = Path(__file__).with_name("entrance_page.js")
    done = subprocess.run(
        [node, str(script), scene, how], capture_output=True, stdin=subprocess.DEVNULL, timeout=60
    )
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-2000:]
    return json.loads(done.stdout)


def test_the_page_waits_for_the_end_of_a_long_check():
    assert "Everything is there" in read_by_the_person("good")["total"]
    said = read_by_the_person("slow")
    assert "Did not come: a.mov" in said["total"]
    assert "cannot be opened" in said["file"]


@pytest.mark.parametrize("scene", ["shut", "lost"])
def test_the_page_does_not_say_ready_when_it_cannot_know(scene):
    said = read_by_the_person(scene)
    assert "Everything is there" not in said["total"]
    assert "not checked yet: a.mov" in said["total"]
    assert said["asked"] < 200, "it asks for ever"


def test_a_reloaded_page_hears_how_the_check_ended():
    assert "Ready" in read_by_the_person("good", "reloaded")["file"]
    assert "cannot be opened" in read_by_the_person("slow", "reloaded")["file"]
