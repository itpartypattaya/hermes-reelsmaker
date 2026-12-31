"""Chromium over a private pipe: no port, no network, and the browser dies with its parent.

Every wait has a limit and every failure is ChromeError, after which the caller starts a new one.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import platform
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import psutil

# Without --disable-gpu one capture on Windows takes 950 ms instead of 46. The features are the
# ones through which a fresh Chromium asks for google.com by itself; OmniboxEverywhere is the one
# that puts an icon beside the clock of Windows, and there it stays, for we kill the browser.
QUIET_FEATURES = (
    "AimEnabled,AimServerEligibilityEnabled,AimServerRequestOnStartupEnabled,PreconnectToSearch,"
    "NavigationPredictor,OptimizationHints,MediaRouter,Translate,DialMediaRouteProvider,"
    "AutofillServerCommunication,OmniboxEverywhere"
)
FLAGS = [
    "--headless=new",
    "--disable-gpu",
    "--hide-scrollbars",
    "--force-device-scale-factor=1",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--disable-domain-reliability",
    "--disable-breakpad",
    "--no-pings",
    "--mute-audio",
    f"--disable-features={QUIET_FEATURES}",
    "--host-resolver-rules=MAP * ~NOTFOUND",
    "--remote-debugging-pipe",
]
# For root, in Docker and in Ubuntu since 23.10 Linux refuses Chromium what it builds its sandbox
# of, and the browser ends at once. The browser of Hermes starts there with the same two flags.
NO_SANDBOX = ("--no-sandbox", "--disable-dev-shm-usage")
PROFILE = "reelsmaker-chrome-"
# Chromium expects its pipe on descriptors 3 and 4. A shell could put it there, but that of Debian
# and Ubuntu knows only descriptors of one digit. Copies first, high up: either may be 3 or 4 now.
TO_3_AND_4 = """
import fcntl, os, sys
ends = [fcntl.fcntl(int(end), fcntl.F_DUPFD_CLOEXEC, 10) for end in sys.argv[1:3]]
for end in sys.argv[1:3]:
    os.close(int(end))
for end, place in zip(ends, (3, 4)):
    os.dup2(end, place)
os.execv(sys.argv[3], sys.argv[3:])
"""
PLACES = {
    "Windows": "chrome-win64/chrome.exe",
    "Linux": "chrome-linux64/chrome",
    "Darwin": "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/"
    "Google Chrome for Testing",
}


class ChromeError(RuntimeError):
    pass


class Closed(ChromeError):
    """The browser has ended by itself."""


def find_chromium(hermes: str = "hermes") -> Path:
    """The browser Hermes installed, through its public command."""
    try:
        done = subprocess.run(
            [shutil.which(hermes) or hermes, "pm", "env", "chromium"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ChromeError(f"hermes pm env chromium: {error}") from error
    if done.returncode:
        raise ChromeError(f"hermes pm env chromium: {done.stderr.strip()[-300:]}")
    try:
        root = Path(json.loads(done.stdout)["PLAYWRIGHT_BROWSERS_PATH"])
    except (ValueError, KeyError) as error:
        raise ChromeError(f"hermes pm env chromium said {done.stdout[:200]!r}") from error
    place = PLACES[platform.system()]
    ready = [
        folder
        for folder in root.glob("chromium-*")
        if re.fullmatch(r"chromium-\d+", folder.name)
        and (folder / "INSTALLATION_COMPLETE").exists()
        and (folder / place).exists()
    ]
    if not ready:
        raise ChromeError(f"There is no complete Chromium under {root}.")
    return max(ready, key=lambda folder: int(folder.name.split("-")[1])) / place


def end_tree(process: subprocess.Popen) -> None:
    try:
        parent = psutil.Process(process.pid)
        tree = [parent, *parent.children(recursive=True)]
    except psutil.Error:
        tree = []
    for each in tree:
        with contextlib.suppress(psutil.Error):
            each.kill()
    if os.name != "nt":  # children of a browser that is already dead still keep its group
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    psutil.wait_procs(tree, timeout=5)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(5)


_no_sandbox = False  # this machine has refused it once


def start(exe: Path, folder: Path, extra: tuple = ()) -> Chrome:
    """With the sandbox wherever it works: only a browser that has ended at its start gets another
    try without it."""
    global _no_sandbox
    try:
        return Chrome(exe, folder, (*extra, *NO_SANDBOX) if _no_sandbox else extra)
    except Closed:
        if _no_sandbox or not sys.platform.startswith("linux"):
            raise
    chrome = Chrome(exe, folder, (*extra, *NO_SANDBOX))
    _no_sandbox = True
    return chrome


class Chrome:
    def __init__(self, exe: Path, folder: Path, extra: tuple = (), limit: float = 15.0):
        """`folder` holds the browser's profile: what a killed render leaves, the next removes."""
        self.limit = limit
        self.session: str | None = None
        self._count = 0
        self.profile = tempfile.mkdtemp(prefix=PROFILE, dir=folder)
        their_in, self._write_to = os.pipe()
        self._read_from, their_out = os.pipe()
        args = [str(exe), *FLAGS, *extra, f"--user-data-dir={self.profile}"]
        quiet: dict = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
        if os.name == "nt":
            import msvcrt

            handles = [msvcrt.get_osfhandle(their_in), msvcrt.get_osfhandle(their_out)]
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            startup = subprocess.STARTUPINFO()
            startup.lpAttributeList = {"handle_list": handles}
            args.insert(1, f"--remote-debugging-io-pipes={handles[0]},{handles[1]}")
            self.process = subprocess.Popen([*args, "about:blank"], startupinfo=startup, **quiet)
        else:
            ends = [str(their_in), str(their_out)]
            self.process = subprocess.Popen(
                [sys.executable, "-I", "-S", "-c", TO_3_AND_4, *ends, *args, "about:blank"],
                pass_fds=(their_in, their_out),
                start_new_session=True,
                **quiet,
            )
        os.close(their_in)
        os.close(their_out)
        self._answers: queue.Queue = queue.Queue()
        self._orders: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._write, daemon=True).start()
        try:
            self.session = self._attach()
        except BaseException:
            self.close()
            raise

    def _attach(self) -> str:
        end = time.monotonic() + self.limit
        while time.monotonic() < end:  # a slow machine answers before it has a page
            for target in self.call("Target.getTargets")["targetInfos"]:
                if target["type"] == "page":
                    page = target["targetId"]
                    return self.call("Target.attachToTarget", targetId=page, flatten=True)[
                        "sessionId"
                    ]
            time.sleep(0.05)
        raise ChromeError(f"no page in {self.limit:.0f} s")

    def _write(self) -> None:
        # A write into a hung browser blocks: here it holds only this thread, until close().
        while (data := self._orders.get()) is not None:
            try:
                while data:
                    data = data[os.write(self._write_to, data) :]
            except OSError:
                self._answers.put(None)
                break
        os.close(self._write_to)

    def _read(self) -> None:
        buffer = bytearray()
        while True:
            try:
                chunk = os.read(self._read_from, 1 << 20)
            except OSError:
                chunk = b""
            if not chunk:
                self._answers.put(None)
                os.close(self._read_from)
                return
            start = len(buffer)
            buffer += chunk
            while (end := buffer.find(b"\0", start)) >= 0:
                self._answers.put(bytes(buffer[:end]))
                del buffer[: end + 1]
                start = 0

    def call(self, method: str, limit: float | None = None, **params: Any) -> dict:
        self._count += 1
        limit = limit or self.limit
        order = {"id": self._count, "method": method, "params": params}
        if self.session:
            order["sessionId"] = self.session
        end = time.monotonic() + limit
        self._orders.put(json.dumps(order).encode() + b"\0")
        while True:
            try:
                raw = self._answers.get(timeout=max(0.0, end - time.monotonic()))
            except queue.Empty:
                raise ChromeError(f"{method}: no answer in {limit:.0f} s") from None
            if raw is None:
                code = self.process.poll()
                raise Closed(f"{method}: the browser closed (exit code {code})")
            answer = json.loads(raw)
            if answer.get("id") != self._count:
                continue
            if "error" in answer:
                raise ChromeError(f"{method}: {answer['error'].get('message')}")
            return answer["result"]

    def js(self, expression: str, limit: float | None = None) -> Any:
        answer = self.call(
            "Runtime.evaluate", limit, expression=expression, returnByValue=True, awaitPromise=True
        )
        if "exceptionDetails" in answer:
            details = answer["exceptionDetails"]
            text = details.get("exception", {}).get("description") or details.get("text")
            raise ChromeError(f"page: {str(text)[:300]}")
        return answer["result"].get("value")

    def shot(self, box: tuple[int, int, int, int]) -> bytes:
        clip = {**dict(zip(("x", "y", "width", "height"), box, strict=True)), "scale": 1}
        # Windows short of memory answers "Unable to capture screenshot" now and then.
        for attempt in range(4):
            try:
                answer = self.call(
                    "Page.captureScreenshot", format="png", optimizeForSpeed=True, clip=clip
                )
                return base64.b64decode(answer["data"])
            except ChromeError as error:
                if "no answer" in str(error) or "browser" in str(error) or attempt == 3:
                    raise
                time.sleep(0.1 * 3**attempt)
        raise AssertionError

    def close(self) -> None:
        end_tree(self.process)
        self._orders.put(None)
        for _ in range(20):  # Windows frees the files a moment after the processes end
            shutil.rmtree(self.profile, ignore_errors=True)
            if not os.path.exists(self.profile):
                break
            time.sleep(0.1)
