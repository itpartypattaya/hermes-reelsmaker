"""A stand-in for the cloud disks, on this computer. `Disk.faults` are the troubles of the day.

`dial` leads only the made-up hosts here; every other host goes through the real one with its
checks, so a test never leaves the machine and never skips a protection.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import random
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DATA = random.Random(1).randbytes(3_000_000)
OTHER = random.Random(2).randbytes(len(DATA))
HOSTS = (
    "files.example",
    "disk.yandex.ru",
    "cloud-api.yandex.net",
    "drive.usercontent.google.com",
    "www.dropbox.com",
    "cloud.mail.ru",
    "ckdatabasews.icloud.com",
)
LINK = "https://files.example/a.mov"
YANDEX = "https://disk.yandex.ru/d/abc"
GOOGLE = "https://drive.google.com/file/d/1mJNhFKvzZabcdefghijklmnop/view"


# The real worker in its own process; only the made-up hosts lead to the stand-in.
WORKER = """
import pathlib, sys
sys.path[:0] = [{root!r}, {tests!r}]
import disk
from reelsmaker import fetch, jobs
fetch.dial = disk.lead({port}, fetch.dial)
fetch.PAUSES = (0, 0, 0)
jobs.work(pathlib.Path(sys.argv[1]), sys.argv[2])
"""


def lead(port: int, real):
    def dial(host: str):
        if host in HOSTS:
            return socket.create_connection(("127.0.0.1", port), timeout=5)
        return real(host)

    return dial


def spawner(port: int, started: list):
    """In place of `jobs._spawn`."""
    tests = Path(__file__).resolve().parent
    script = WORKER.format(root=str(tests.parent), tests=str(tests), port=port)

    def spawn(project, python, state):
        command = [sys.executable, "-c", script, str(project.folder), state["launch"]]
        with open(project.folder / "jobs" / "worker.log", "ab") as log:
            started.append(
                subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            )

    return spawn


def close(started: list) -> None:
    """End the workers and wait until they are really gone. A Python of uv or of a venv on Windows
    is a small program that has started the real one: waiting for the first is not enough, the
    second still holds the files of the test for a moment."""
    import psutil

    for process in started:
        with contextlib.suppress(psutil.NoSuchProcess):
            whole = psutil.Process(process.pid)
            family = [*whole.children(recursive=True), whole]
            for each in family:
                with contextlib.suppress(psutil.NoSuchProcess):
                    each.kill()
            psutil.wait_procs(family, timeout=10)
        process.wait()


def etag(data: bytes) -> tuple[str, str]:
    return "ETag", f'"{hashlib.md5(data).hexdigest()}"'


class Disk(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, data: bytes = DATA):
        super().__init__(("127.0.0.1", 0), Answers)
        self.data = data
        self.asked: list[tuple[str, int]] = []  # path and the first byte asked for
        self.hosts: set[str] = set()
        self.sent = 0  # bytes of files
        self.listed: dict = {}  # what Yandex tells differently
        self.name = "IMG_0001.MOV"
        self.mark = etag
        self.ranges = True
        self.cuts = 0  # so many answers break off
        self.cut_at = 700_001
        self.at_cut = lambda: None
        self.slow = 0.0  # s between blocks
        self.drip = False
        self.token = 0  # the only signed address that works now
        self.once = 0
        self.used: set[str] = set()
        self.odd: dict = {}
        self.at_most = None  # (first byte, size) -> the last byte of an answer
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    def handle_error(self, *_):  # the client hangs up on purpose
        pass


class Answers(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Disk

    def log_message(self, *_):
        pass

    def head(self, status: int, **headers) -> None:
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), str(value))
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def say(self, body: bytes, status: int = 200, **headers) -> None:
        self.head(status, Content_Length=len(body), **headers)
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        file = {"value": {"downloadURL": "https://files.example/i/${f}"}}
        fields = {"fileContent": file, "extension": {"value": "MOV"}}
        self.say(json.dumps({"results": [{"rootRecord": {"fields": fields}}]}).encode())

    def do_GET(self):
        disk = self.server
        parts = urlsplit(self.path)
        query = parse_qs(parts.query)
        first = int((re.match(r"bytes=(\d+)-", self.headers.get("Range", "")) or [0, 0])[1])
        disk.asked.append((parts.path, first))
        disk.hosts.add(self.headers["Host"])
        host = self.headers["Host"]
        if parts.path == "/v1/disk/public/resources":
            facts = {"type": "file", "name": disk.name, "size": len(disk.data)} | disk.listed
            return self.say(json.dumps(facts).encode())
        if parts.path == "/v1/disk/public/resources/download":
            disk.token += 1
            address = {"href": f"https://files.example/signed/{disk.token}"}
            return self.say(json.dumps(address).encode())
        if host == "cloud.mail.ru":
            page = '{"weblink_get":[{"count":1,"url":"https:\\u002F\\u002Ffiles.example\\u002Fg"}]}'
            return self.say(page.encode(), Content_Type="text/html")
        if parts.path == "/jump":
            return self.say(b"", 302, Location=query["to"][0])
        if host == "www.dropbox.com":
            disk.once += 1
            return self.say(b"", 302, Location=f"https://files.example/once/{disk.once}")
        if parts.path.startswith("/once/"):  # an address of Dropbox serves one request
            if parts.path in disk.used:
                return self.say(b"<title>Dropbox - 403", 403, Content_Type="text/html")
            disk.used.add(parts.path)
        if parts.path == "/page":
            return self.say(b"<title>Sign in</title><p>Virus scan", Content_Type="text/html")
        if parts.path == "/quota":
            return self.say(b"<p>Google Drive - Quota exceeded", Content_Type="text/html")
        if parts.path == "/odd":
            self.head(200, **disk.odd)
            self.wfile.write(b"x" * 100)
            return
        if parts.path.startswith("/signed/") and int(parts.path[8:]) != disk.token:
            return self.say(b"expired", 403)
        self.file(first)

    def file(self, first: int) -> None:
        disk = self.server
        size = len(disk.data)
        headers = dict([disk.mark(disk.data)]) if disk.mark else {}
        if disk.name:
            said = f'attachment; filename="{disk.name}"'
            # The way servers send Cyrillic: bytes of UTF-8 where the rules know only Latin-1.
            headers["Content-Disposition"] = said.encode().decode("latin-1")
        ranged = disk.ranges and "Range" in self.headers
        body = disk.data[first:] if ranged else disk.data
        if ranged:
            end = re.match(r"bytes=\d+-(\d+)", self.headers["Range"])
            last = int(end[1]) if end else size - 1
            if disk.at_most and not end:  # promises a part, and does not stop there
                last = disk.at_most(first, size)
                body = body[: last + 1 - first] + b"rubbish"
            else:
                body = body[: last + 1 - first]
                headers["Content-Length"] = len(body)
            headers["Content-Range"] = f"bytes {first}-{last}/{size}"
        else:
            headers["Content-Length"] = len(body)
        self.head(206 if ranged else 200, **headers)
        if len(body) == 1:
            self.wfile.write(body)
            return
        if disk.cuts:  # promised everything, sent a part, hung up
            disk.cuts -= 1
            body = body[: disk.cut_at]
            disk.at_cut()
        while disk.drip:
            self.wfile.write(b"x")
            time.sleep(0.02)
        for i in range(0, len(body), 1 << 16):
            block = body[i : i + (1 << 16)]
            self.wfile.write(block)
            disk.sent += len(block)
            time.sleep(disk.slow)
