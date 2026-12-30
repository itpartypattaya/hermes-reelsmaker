"""A page for one reel, opened for a while: files go from a phone straight to this machine.

    python -m reelsmaker entrance <project folder> <minutes> [local]

The server listens on this computer only. The way in from outside is a temporary tunnel of
Cloudflare (`cloudflared`, a program of the person: we do not install it), opened after a yes that
was asked for this and nothing else. The address holds a random key made for this one time;
without it every answer is 404. The entrance shuts by itself when its time is over, and `local`
leaves the tunnel out.

Files come in pieces, one after another. A broken connection costs one piece, and the same file
chosen again goes on from where it stopped, also through another entrance to the same reel. A file
that has come whole is taken into the reel like any other.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import parse_qs, urlsplit

from . import jobs
from .fetch import KNOWN, MOST
from .jobs import _patiently, _read, hold
from .media import SPARE
from .project import Project, ProjectError, _write

PAGE = Path(__file__).with_name("entrance.html")
PIECE = 4 << 20  # bytes in one request; Cloudflare takes up to 100 MB
MINUTES = 30
LONGER, LONGEST = 15 * 60, 4 * 3600  # s: files on their way keep it open, but not for ever
NUMBER = re.compile(r"u-[0-9a-f]{16}")
CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": CSP,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex",
}


class NoEntrance(ProjectError):
    code = "no_entrance"


# --- from the side of Hermes ------------------------------------------------------------------


def _file(project: Project, name: str) -> Path:
    return project.folder / "jobs" / f"entrance.{name}"


def status(project: Project) -> dict | None:
    """{state, url, ends, error} of the entrance that is open or opening, else None."""
    state = _read(_file(project, "json"))
    return state if state and jobs.held(_file(project, "lock")) else None


def tunnel_program() -> str:
    found = shutil.which("cloudflared")
    if found is None:
        raise NoEntrance(
            "The page needs the program cloudflared on this machine, and it is not here. The "
            "person may install it from Cloudflare; a link of a cloud disk works without it."
        )
    return found


def start(project: Project, python: str, wait: float = 75) -> dict:
    """Open the entrance, or name the one that is open already. `python` has the media libraries."""
    if state := status(project):
        return state
    tunnel_program()
    _file(project, "close").unlink(missing_ok=True)
    _file(project, "json").unlink(missing_ok=True)
    jobs.detach(project, python, "entrance.log", "entrance", project.folder, MINUTES)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        state = _read(_file(project, "json"))
        if state and state["state"] == "open":
            return state
        if state and state["state"] == "failed":
            raise NoEntrance(state["error"])
        time.sleep(0.2)
    close(project)
    raise NoEntrance("The page did not open in time. Try again later, or use a link.")


def close(project: Project, wait: float = 15) -> None:
    if not jobs.held(_file(project, "lock")):
        return
    _file(project, "close").touch()
    end = time.monotonic() + wait
    while jobs.held(_file(project, "lock")) and time.monotonic() < end:
        time.sleep(0.1)
    if jobs.held(_file(project, "lock")):
        raise NoEntrance("The page is still open, try to close it once more.")


def coming(project: Project) -> list[dict]:
    """What has come through the page or is on its way, in the order the person chose."""
    notes = [_read(path) or {} for path in (project.folder / "uploads").glob("u-*.json")]
    return sorted((note for note in notes if note), key=lambda note: note["begun"])


# --- files ------------------------------------------------------------------------------------


class Refused(Exception):
    """Told to the page by a code, which has the words for it in the language of the phone."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


class Uploads:
    """Files on their way into one reel. One lock for all of it: pieces are small."""

    def __init__(self, project: Project):
        self.project = project
        self.folder = project.folder / "uploads"
        self.folder.mkdir(exist_ok=True)
        self.lock = threading.Lock()
        self.ready: queue.Queue[str] = queue.Queue()
        self.busy = 0  # files that have come and are not in the reel yet
        for note in coming(project):
            if note["state"] == "taking":  # the machine went down at this very moment
                self._hand_over(note["upload"])
        threading.Thread(target=self._take_in, daemon=True).start()

    def _note(self, number: str) -> dict:
        path = self.folder / f"{number}.json"
        if not NUMBER.fullmatch(number) or not path.exists():
            raise Refused(409, "again")
        return _read(path) or {}

    def _save(self, note: dict) -> None:
        _write(self.folder / f"{note['upload']}.json", note)

    def _have(self, note: dict) -> int:
        if note["state"] in ("taking", "done"):
            return note["size"]
        path = self.folder / note["upload"]
        return path.stat().st_size if path.exists() else 0

    def begin(self, name: str, size: int, mark: str) -> dict:
        """The same file is known by its size and its two ends: Safari gives it another date, and
        a gallery another name, each time it is chosen."""
        suffix = Path(name).suffix.lower()
        if suffix not in KNOWN:
            raise Refused(415, "not_media")
        if size <= 0:
            raise Refused(413, "empty")
        if size > MOST:
            raise Refused(413, "too_big")
        what = hashlib.sha256(f"{size}|{mark}|{suffix}".encode()).hexdigest()
        number = f"u-{what[:16]}"
        with self.lock:
            note = _read(self.folder / f"{number}.json") or {"state": "", "begun": time.time()}
            if note["state"] in ("", "bad"):  # a refused file may be sent once more
                (self.folder / number).unlink(missing_ok=True)
                note |= {"state": "coming", "error": ""}
            note |= {"upload": number, "name": name[:200], "size": size, "suffix": suffix}
            # It may be chosen in two ways, and asked about again after every break.
            note["names"] = list(dict.fromkeys([*note.get("names", []), name[:200]]))
            have = self._have(note)
            if 2 * size - have + SPARE > shutil.disk_usage(self.folder).free:
                raise Refused(507, "no_space")
            self._save(note)
            if note["state"] == "done":
                self._name(note)
        return {"upload": number, "have": have}

    def piece(self, number: str, at: int, sha: str, body: bytes) -> dict:
        with self.lock:
            note = self._note(number)
            have = self._have(note)
            if note["state"] != "coming" or at != have:  # sent twice: say where to go on
                return {"have": have}
            if have + len(body) > note["size"]:
                raise Refused(400, "too_long")
            if hashlib.sha256(body).hexdigest() != sha:
                raise Refused(409, "spoilt")
            with open(self.folder / number, "ab") as file:
                file.write(body)
            return {"have": have + len(body)}

    def end(self, number: str) -> dict:
        with self.lock:
            note = self._note(number)
            if note["state"] == "coming":
                if self._have(note) != note["size"]:
                    raise Refused(409, "again")
                self._save({**note, "state": "taking"})
                self._hand_over(number)
        return {}

    def report(self) -> list[dict]:
        names = ("upload", "name", "size", "state", "error")
        with self.lock:
            return [
                {**{name: note.get(name, "") for name in names}, "have": self._have(note)}
                for note in coming(self.project)
            ]

    def _hand_over(self, number: str) -> None:
        self.busy += 1
        self.ready.put(number)

    def _take_in(self) -> None:
        """One file after another, each opened by a process of its own."""
        while True:
            number = self.ready.get()
            try:
                self._take(number)
            finally:
                self.busy -= 1

    def _take(self, number: str) -> None:
        note = self._note(number)
        named = self.folder / f"{number}{note['suffix']}"
        try:
            if (self.folder / number).exists():
                _patiently(lambda: os.replace(self.folder / number, named))
            place = (self.project.folder, named, "person")
            source = jobs.helper(sys.executable, "take", *place, limit=1800)
            end = {"state": "done", "source": source["id"]}
        except ProjectError as error:
            end = {"state": "bad", "error": str(error).replace(named.name, note["name"])}
        named.unlink(missing_ok=True)
        with self.lock:
            note = {**self._note(number), **end}  # chosen once more meanwhile, by another name
            if note["state"] == "done":
                self._name(note)
            self._save(note)

    def _name(self, note: dict) -> None:
        if source := self.project.load().sources.get(note["source"]):
            for name in note["names"]:
                jobs.add_name(self.project, source, name)


# --- the server -------------------------------------------------------------------------------


class Page(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, project: Project, minutes: float):
        super().__init__(("127.0.0.1", 0), Answers)
        self.key = secrets.token_urlsafe(24)
        self.uploads = Uploads(project)
        self.began = time.time()
        self.ends = self.began + 60 * minutes

    def server_bind(self) -> None:
        """Without the question what this computer is called: nobody needs the answer, and on macOS
        it may take half a minute."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def longer(self) -> None:
        self.ends = max(self.ends, min(self.began + LONGEST, time.time() + LONGER))

    def handle_error(self, *_):  # a phone that has gone away is no news
        pass


class Answers(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 90
    server: Page

    def log_message(self, *_):  # the address holds the key
        pass

    def _say(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in HEADERS.items():
            self.send_header(name, value)
        if status >= 400:  # what was not read must not pass for the next request
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value: object, status: int = 200) -> None:
        self._say(status, json.dumps(value).encode(), "application/json")

    def _place(self) -> str | None:
        """What is asked for behind the key; None when the key is wrong or its time is over."""
        key, _, rest = urlsplit(self.path).path.removeprefix("/").partition("/")
        right = hmac.compare_digest(key.encode(), self.server.key.encode())
        if right and time.time() < self.server.ends:
            return rest
        self._say(404, b"not found", "text/plain")
        return None

    def do_GET(self):
        place = self._place()
        if place == "":
            page = PAGE.read_text(encoding="utf-8").replace("PIECE_SIZE", str(PIECE))
            self._say(200, page.encode(), "text/html")
        elif place == "report":
            self._json(self.server.uploads.report())
        elif place is not None:
            self._say(404, b"not found", "text/plain")

    def do_POST(self):
        place = self._place()
        if place is None:
            return
        try:
            self._json(self._act(place, self._body()))
        except Refused as error:
            self._json({"code": error.code}, error.status)
        except (ValueError, KeyError, TypeError):
            self._json({"code": "again"}, 400)

    def _body(self) -> bytes:
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdigit():
            raise Refused(411, "no_length")
        # Read before a refusal, or the phone hears of a broken line instead of the reason.
        body = self.rfile.read(min(int(length), 2 * PIECE))
        if int(length) > PIECE:
            raise Refused(413, "too_long")
        return body  # one cut in the middle does not pass for a piece: its sum differs

    def _act(self, place: str, body: bytes) -> dict:
        uploads = self.server.uploads
        if place == "begin":
            asked = json.loads(body)
            answer = uploads.begin(str(asked["name"]), int(asked["size"]), str(asked["mark"]))
        else:
            number, _, end = place.partition("/")
            if end == "end":
                answer = uploads.end(number)
            else:
                query = parse_qs(urlsplit(self.path).query)
                answer = uploads.piece(number, int(query["at"][0]), query["sha"][0], body)
        self.server.longer()
        return answer


# --- the way in from outside ------------------------------------------------------------------


class Tunnel:
    """A quick tunnel of Cloudflare: no account, an address that lives as long as the program."""

    def __init__(self, port: int, folder: Path):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.metrics = free.getsockname()[1]
        settings = folder / "entrance.yml"  # empty: those of the person may lead somewhere else
        settings.write_text("", encoding="utf-8")
        command = [tunnel_program(), "tunnel", "--config", str(settings), "--no-autoupdate"]
        command += ["--metrics", f"127.0.0.1:{self.metrics}", "--url", f"http://127.0.0.1:{port}"]
        quiet = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        with open(folder / "tunnel.log", "wb") as log:
            self.process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **quiet
            )

    def _ask(self, url: str, headers: dict | None = None) -> dict:
        request = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(request, timeout=5) as answer:
            return json.loads(answer.read(1 << 16) or b"{}")

    def host(self, wait: float = 60) -> str:
        """The name of the tunnel once it is connected and the name leads somewhere."""
        end = time.monotonic() + wait
        why = "it has no address yet"
        while time.monotonic() < end and self.process.poll() is None:
            time.sleep(0.5)
            with contextlib.suppress(OSError, ValueError):
                name = self._ask(f"http://127.0.0.1:{self.metrics}/quicktunnel")["hostname"]
                self._ask(f"http://127.0.0.1:{self.metrics}/ready")
                why = f"the name {name} leads nowhere yet"
                # Not by the system: it would remember for minutes that there is no such name.
                known = f"https://1.1.1.1/dns-query?type=A&name={name}"
                if self._ask(known, {"Accept": "application/dns-json"}).get("Answer"):
                    return name
        if self.process.poll() is not None:
            why = f"cloudflared ended with code {self.process.returncode}"
        raise NoEntrance(f"The tunnel did not open: {why}. Try again later, or use a link.")

    def close(self) -> None:
        self.process.kill()
        self.process.wait()


def serve(project: Project, minutes: float, local: bool = False) -> None:
    """What the process of the entrance does until the time is over or somebody closes it."""
    with hold(_file(project, "lock"), wait=5) as mine:  # a look at the lock takes it for a moment
        if not mine:
            return
        state = {"state": "opening"}
        _write(_file(project, "json"), state)  # first of all: the address before this one is dead
        page = Page(project, minutes)
        threading.Thread(target=page.serve_forever, args=(0.2,), daemon=True).start()
        tunnel = None
        try:
            host = f"http://127.0.0.1:{page.server_port}"
            if not local:
                tunnel = Tunnel(page.server_port, project.folder / "jobs")
                host = f"https://{tunnel.host()}"
            state = {"state": "open", "url": f"{host}/{page.key}/", "ends": page.ends}
            _write(_file(project, "json"), state)
            while time.time() < page.ends and not _file(project, "close").exists():
                if tunnel and tunnel.process.poll() is not None:
                    break
                if page.ends > state["ends"] + 60:
                    state["ends"] = page.ends
                    _write(_file(project, "json"), state)
                time.sleep(0.2)
            state = {"state": "closed"}
        except NoEntrance as error:
            state = {"state": "failed", "error": str(error)}
        finally:
            if tunnel:
                tunnel.close()
            page.shutdown()
            page.server_close()
            while page.uploads.busy:  # what has come is still taken into the reel
                time.sleep(0.1)
            _write(_file(project, "json"), state)
