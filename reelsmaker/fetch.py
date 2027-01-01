"""The original file behind a "share" link of a cloud disk: no keys, no sign-in.

Two halves in two processes. `locate` runs inside Hermes, within a call of a tool: it follows the
link to the file itself and asks Hermes about every address on the way, before a request to it is
sent. `download` runs for as long as it takes in a worker, where Hermes cannot be asked, so it goes
to that one address and nowhere else: a redirect or an address that has expired is `Stale`, and the
link has to be located again. What has come by then stays, and the download goes on from there.
An address of Dropbox serves one request, so `locate` hands over one that it has not used itself.

The rest of the file is asked for in one request: Google may close a file that is asked for too
often. Only the standard library here.
"""

from __future__ import annotations

import contextlib
import hashlib
import html
import http.client
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urljoin, urlsplit

from .media import MUSIC, PHOTOS, SPARE, VIDEOS
from .project import ProjectError

MOST = 4 << 30  # bytes of one file, as in the Studio
SLOW = (4_000, 60)  # fewer bytes a second than this, over so many seconds, is no download
PATIENCE = 30  # s for a connection, for the headers and for the next bytes
PAUSES = (1, 2, 4, 8, 15, 30, 30)  # s between tries that bring nothing; after them we give up
REDIRECTS = (301, 302, 303, 307, 308)
AGENT = "Mozilla/5.0 (compatible; file-fetch/1.0)"
KNOWN = VIDEOS | PHOTOS | MUSIC
# When the disk does not tell the name of the file.
KINDS = {
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
    "video/x-matroska": ".mkv",
    "video/3gpp": ".3gp",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/heic": ".heic",
    "image/webp": ".webp",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/wav": ".wav",
}

Check = Callable[[str], str | None]  # why Hermes would not go to this address, or None


class BadLink(ProjectError):
    """The link gives no file, and trying again will not help."""

    def __init__(self, text: str, code: str = "bad_link"):
        super().__init__(text)
        self.code = code


class Stale(ProjectError):
    """The address does not lead to the file any more; the link may still do."""

    code = "stale"


class Lost(ProjectError):
    """The line keeps breaking. What has come is kept."""

    code = "lost"


# --- addresses and one request ----------------------------------------------------------------


def is_link(name: str) -> bool:
    return re.match(r"[a-z][a-z0-9+.-]+://", name.strip(), re.IGNORECASE) is not None


def shown(name: str) -> str:
    """A link without what opens it: a password, a signature. Another name stays as it is."""
    if not is_link(name):
        return name
    scheme, rest = re.split("[?#]", name.strip())[0].split("://", 1)
    host, slash, path = rest.partition("/")
    return f"{scheme}://{host.rpartition('@')[2]}{slash}{path}"


def _not_https(url: str) -> str | None:
    try:
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            return "only https links are taken"
        if parts.username or parts.password or parts.port not in (None, 443):
            return "links with a login or an unusual port are not taken"
    except ValueError:
        return "this is not a link"
    return None


# IPv6 addresses that carry any IPv4 address inside.
CARRIED = ("64:ff9b::/96", "2002::/16", "2001::/32", "::/96", "::ffff:0:0:0/96")
CARRIERS = [ipaddress.ip_network(net) for net in CARRIED]


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    inner = getattr(ip, "is_site_local", False)  # Python calls fec0::/10 global
    carries = any(ip in net for net in CARRIERS)
    return ip.is_global and not (ip.is_multicast or inner or carries)


def dial(host: str) -> ssl.SSLSocket:
    """Connect to the very address that was checked: the name may lead elsewhere a moment later."""
    found = {row[4][0] for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    if not found or not all(map(is_public, found)):
        raise BadLink(f"{host} is a private or local address.", "address")
    error: OSError | None = None
    for ip in sorted(found, key=lambda address: ":" in address):
        try:
            plain = socket.create_connection((ip, 443), timeout=PATIENCE)
            return ssl.create_default_context().wrap_socket(plain, server_hostname=host)
        except OSError as failure:
            error = failure
    raise error or OSError(f"{host} does not answer")


def _send(
    url: str, headers: dict, body: bytes | None
) -> tuple[int, dict, http.client.HTTPResponse]:
    """One request without redirects."""
    parts = urlsplit(url)
    line = http.client.HTTPConnection(parts.hostname, 443)
    line.default_port = 443  # Yandex signs addresses for the bare name and refuses "name:443"
    line.sock = sock = dial(parts.hostname)
    # Headers may come a byte at a time, and then the timeout of the socket never ends.
    late = threading.Timer(PATIENCE, lambda: sock.shutdown(socket.SHUT_RDWR))
    late.daemon = True
    late.start()
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    try:
        method = "GET" if body is None else "POST"
        line.request(method, path, body, headers | {"Connection": "close"})
        answer = line.getresponse()
    except BaseException:
        line.close()
        raise
    finally:
        late.cancel()
    return answer.status, {k.lower(): v for k, v in answer.getheaders()}, answer


def _blocks(stream: Any, length: int) -> Iterator[bytes]:
    """At most `length` bytes. A server that gives a byte now and then does not keep us for ever."""
    since, got = time.monotonic(), 0
    while length and (block := stream.read1(min(1 << 20, length))):
        yield block
        length -= len(block)
        got += len(block)
        passed = time.monotonic() - since
        if passed >= SLOW[1]:
            if got < SLOW[0] * passed:
                raise Lost(f"the disk gives {got} bytes in {passed:.0f} s")
            since, got = time.monotonic(), 0


def _allow(url: str, check: Check | None) -> None:
    if why := _not_https(url) or (check and check(url)):
        raise BadLink(f"This address cannot be used: {why}.", "address")


@contextlib.contextmanager
def _asked(
    url: str, headers: dict, check: Check | None, body: bytes | None = None
) -> Iterator[tuple[int, dict, Any, list[str]]]:
    """One request: (status, headers, stream, the addresses it went through). With `check`
    redirects are followed, each after a question to Hermes; without it there is nobody to ask."""
    way = []
    for _ in range(8):
        _allow(url, check)
        way.append(url)
        # An answer in a packed form would have another length than the file.
        plain = {"User-Agent": AGENT, "Accept-Encoding": "identity", **headers}
        status, got, stream = _send(url, plain, body)
        with contextlib.closing(stream):
            if status not in REDIRECTS:
                yield status, got, stream, way
                return
        if check is None:
            raise Stale("The address of the file has changed.")
        url = urljoin(url, got.get("location", ""))
        if urlsplit(url).hostname in ("accounts.google.com", "passport.yandex.ru"):
            raise BadLink("The disk asks to sign in: open the access by link.", "private")
    raise BadLink("The link leads in a circle.", "address")


# --- link -> file -----------------------------------------------------------------------------

CLOSED = "The disk does not give this file: open the access by link for everybody."
FOLDER = "This is a folder. Share the file itself."
GONE = "There is nothing under this link: the file was deleted or the access was closed."


def _resolve(link: str, check: Check) -> dict:
    """{url} and, when the disk tells them, name, size, sha256."""

    def ask(url: str, **more: Any) -> bytes:
        with _asked(url, {}, check, **more) as (status, _, stream, _):
            body = b"".join(_blocks(stream, 4 << 20))
        if status == 404:
            raise BadLink(GONE, "missing")
        if status in (401, 403):
            raise BadLink(CLOSED, "private")
        if status != 200:
            raise Lost(f"The disk answered {status}, try again later.")
        return body

    _allow(link, check)
    parts = urlsplit(link)
    host = parts.hostname.removeprefix("www.")
    query = parse_qs(parts.query)
    if host in ("drive.google.com", "docs.google.com", "drive.usercontent.google.com"):
        if "/folders/" in parts.path:
            raise BadLink(FOLDER, "folder")
        named = re.search(r"/d/([\w-]{20,})", parts.path)
        file_id = named[1] if named else query.get("id", [""])[0]
        if not re.fullmatch(r"[\w-]{20,}", file_id):
            raise BadLink("There is no file in this Google link.", "missing")
        # "confirm" is the button "Download anyway" that Google shows for large files.
        asked = {"id": file_id, "export": "download", "confirm": "t"}
        if "resourcekey" in query:
            asked["resourcekey"] = query["resourcekey"][0]
        return {"url": f"https://drive.usercontent.google.com/download?{urlencode(asked)}"}
    if re.fullmatch(r"disk\.(360\.)?yandex\.[a-z.]{2,6}|yadi\.sk", host):
        api = "https://cloud-api.yandex.net/v1/disk/public/resources"
        key = urlencode({"public_key": f"https://{parts.hostname}{parts.path}"})
        facts = json.loads(ask(f"{api}?{key}&fields=type,name,size,sha256&limit=1"))
        if facts["type"] != "file":
            raise BadLink(FOLDER, "folder")
        url = json.loads(ask(f"{api}/download?{key}"))["href"]
        return {"url": url, **{name: facts.get(name) for name in ("name", "size", "sha256")}}
    if host == "dropbox.com":
        if re.match(r"/(scl/fo|sh)/", parts.path):
            raise BadLink(FOLDER, "folder")
        rest = [(name, value) for name, value in parse_qsl(parts.query) if name != "dl"]
        rest = urlencode([*rest, ("dl", "1")])
        return {"url": f"https://www.dropbox.com{parts.path}?{rest}"}
    # The two below are nowhere described by their owners: their own pages do the same.
    if host == "cloud.mail.ru":
        page = ask(link).decode("utf-8", "replace")
        begin = r'"weblink_get":\s*(?:\[\s*)?\{[^}]*?"url":\s*"([^"]+)"'
        found = re.search(begin, page)
        if not found:
            raise BadLink("Mail.ru has changed its page, this link cannot be read.", "page")
        place = unquote(parts.path).removeprefix("/public/").strip("/")
        base = found[1].replace("\\u002F", "/").rstrip("/")
        return {"url": f"{base}/{quote(place)}"}
    if host == "icloud.com" and parts.path.startswith("/iclouddrive/"):
        number = parts.path.split("/")[2]
        records = "https://ckdatabasews.icloud.com/database/1/com.apple.cloudkit/production"
        body = json.dumps({"shortGUIDs": [{"value": number}]}).encode()
        said = json.loads(ask(f"{records}/public/records/resolve", body=body))["results"][0]
        fields = said.get("rootRecord", {}).get("fields", {})
        if "fileContent" not in fields:
            raise BadLink(GONE, "missing")
        file = fields["fileContent"]["value"]
        name = f"file.{fields.get('extension', {}).get('value', '')}"
        return {"url": file["downloadURL"].replace("${f}", "file"), "name": name}
    return {"url": link}


def locate(link: str, check: Check) -> dict:
    """What `download` needs, and what the disk says about the file: link, url, name, suffix, size,
    mark (of this version of the file), sha256, goes_on (whether a break can be mended)."""
    link = link.strip()
    try:
        found = _resolve(link, check)
        with _asked(found["url"], {"Range": "bytes=0-0"}, check) as answer:
            status, headers, stream, way = answer
            size, first, mark = _measure(status, headers, stream)
        url = _unused(way, check)
    except (ValueError, KeyError, TypeError, IndexError) as error:
        raise BadLink(f"The disk answers in an unknown way: {error!r}.", "page") from error
    except (OSError, http.client.HTTPException) as error:
        raise Lost(f"The disk does not answer: {error}. Try again later.") from error
    if first not in (None, 0):
        raise BadLink("The server gives another part of the file than asked for.", "page")
    if found.get("size") not in (None, size):
        raise BadLink(f"The disk names {found['size']} bytes and gives {size}.", "size")
    name = found.get("name") or _name(headers, url)
    suffix = Path(name).suffix.lower()
    if not suffix:
        suffix = KINDS.get(headers.get("content-type", "").partition(";")[0].strip().lower(), "")
    if suffix not in KNOWN:
        what = f"“{name}”" if name else "a file of an unknown kind"
        raise BadLink(f"The link leads to {what}: it is no video, photo or music.", "bad_file")
    if size > MOST:
        raise BadLink(f"The file is {size >> 20} MB, the limit is {MOST >> 20} MB.", "too_big")
    return {
        "link": link,
        "url": url,
        "name": name or f"file{suffix}",
        "suffix": suffix,
        "size": size,
        "mark": mark,
        "sha256": found.get("sha256"),
        "goes_on": status == 206 and bool(mark or found.get("sha256")),
    }


def _unused(way: list[str], check: Check) -> str:
    """The end of the same way, gone once more up to its last address, which is not asked."""
    url = way[0]
    for _ in way[1:]:
        headers = {"User-Agent": AGENT, "Range": "bytes=0-0"}
        _, got, stream = _send(url, headers, None)
        stream.close()
        url = urljoin(url, got.get("location", ""))
        _allow(url, check)
    return url


def _name(headers: dict, url: str) -> str:
    """As the server names the file, else the end of its address."""
    said = headers.get("content-disposition", "")
    if coded := re.search(r"filename\*\s*=\s*utf-8''([^;]+)", said, re.IGNORECASE):
        name = unquote(coded[1].strip())
    elif plain := re.search(r'filename\s*=\s*"?([^";]+)', said, re.IGNORECASE):
        name = plain[1]
        with contextlib.suppress(UnicodeError):  # headers are read as Latin-1, and many are UTF-8
            name = name.encode("latin-1").decode("utf-8")
    else:
        name = unquote(urlsplit(url).path.rpartition("/")[2])
        name = name if Path(name).suffix.lower() in KNOWN else ""
    return " ".join(re.split(r"[\\/]", name)[-1].split())[:100]


def _measure(status: int, headers: dict, stream: Any) -> tuple[int, int | None, str | None]:
    """(size of the whole file, where this answer begins or None for a whole one, the mark of this
    version of the file or None). Anything but a file is refused in words."""
    if status in (404, 410):
        raise BadLink(GONE, "missing")
    if headers.get("content-type", "").lower().startswith("text/html"):
        page = b"".join(_blocks(stream, 1 << 18)).decode("utf-8", "replace")
        page = re.sub(r"(?s)<style.*?</style>|<script.*?</script>|<[^>]+>", " ", page)
        page = " ".join(html.unescape(page).split())[:200]
        if re.search(r"quota exceeded|too many users", page, re.IGNORECASE):
            text = "The disk has closed the file for a day: it was downloaded too often. "
            raise BadLink(text + "Upload another copy or use another disk.", "quota")
        if status in (401, 403):
            raise BadLink(CLOSED, "private")
        raise BadLink(f"A web page came instead of a file: “{page}”.", "page")
    if status in (401, 403):
        raise BadLink(CLOSED, "private")
    if status not in (200, 206):
        raise Lost(f"The disk answered {status}, try again later.")
    if headers.get("content-encoding", "identity").strip().lower() not in ("", "identity"):
        raise BadLink("The server gives the file packed, although it was asked not to.", "page")
    etag = headers.get("etag", "")
    # A weak mark may stay the same when the bytes change.
    mark = etag if etag and not etag.startswith("W/") else headers.get("last-modified")
    if status == 206:
        part = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", headers.get("content-range", ""))
        first, last, size = map(int, part.groups()) if part else (1, 0, 0)
        if not first <= last < size:
            raise BadLink("The server gives an impossible part of the file.", "page")
        return size, first, mark
    if not re.fullmatch(r"[1-9]\d*", headers.get("content-length", "")):
        raise BadLink("The server does not tell the size of the file.", "size")
    return int(headers["content-length"]), None, mark


# --- the file ---------------------------------------------------------------------------------


def parts_of(found: dict, folder: Path) -> tuple[Path, Path]:
    """Where the finished file and its unfinished part lie. The name holds the version of the file:
    halves of two files under one link never meet."""
    link = hashlib.sha256(found["link"].encode()).hexdigest()[:8]
    version = json.dumps([found["size"], found["mark"], found["sha256"]]).encode()
    whole = folder / f"{link}-{hashlib.sha256(version).hexdigest()[:8]}{found['suffix']}"
    return whole, whole.with_suffix(".part")


def kept(found: dict, folder: Path) -> int:
    """Bytes that are here already and will not be asked for again."""
    whole, part = parts_of(found, folder)
    if whole.exists():
        return found["size"]
    return part.stat().st_size if found["goes_on"] and part.exists() else 0


def room_for(found: dict, folder: Path) -> None:
    """The file, its copy in the project and what must stay free."""
    need = 2 * found["size"] - kept(found, folder) + SPARE
    if need > shutil.disk_usage(folder).free:
        size = found["size"] >> 20
        raise BadLink(
            f"There is no room for {found['name']}: it takes twice its {size} MB, and 1 GB must "
            "stay free.",
            "no_space",
        )


def download(found: dict, folder: Path, tick: Callable[[int], None]) -> Path:
    """The whole file, checked. `tick` hears how many bytes are here, at least once a second or
    two while bytes come, and may raise to stop; the part stays for the next time."""
    folder.mkdir(exist_ok=True)
    whole, part = parts_of(found, folder)
    for old in folder.glob(f"{whole.name[:8]}-*"):  # of another version of the file
        if old not in (whole, part):
            old.unlink()
    if whole.exists():
        return whole
    failed = 0
    with open(part, "ab") as file:
        while (have := _begin(file, found)) < found["size"]:
            room_for(found, folder)
            try:
                _take_rest(found, file, have, tick)
                error: Exception = OSError("the disk hung up before the end")
            except (Lost, OSError, http.client.HTTPException) as failure:
                error = failure
            file.flush()
            if file.tell() == found["size"]:
                break
            # A few bytes a minute, or bytes that will be thrown away, are no progress.
            gained = found["goes_on"] and file.tell() > have and not isinstance(error, Lost)
            failed = 0 if gained else failed + 1
            if failed > len(PAUSES):
                size = found["size"] >> 20
                raise Lost(
                    f"The line broke at {file.tell() >> 20} of {size} MB: {error}. What has come "
                    "is kept: the same link given again goes on from there."
                )
            for _ in range(PAUSES[max(failed, 1) - 1]):
                tick(file.tell())
                time.sleep(1)
        os.fsync(file.fileno())
    if found["sha256"]:
        with open(part, "rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != found["sha256"]:
                file.close()
                part.unlink()
                raise BadLink("The file came damaged: the disk names another checksum.", "size")
    os.replace(part, whole)
    return whole


def _begin(file: BinaryIO, found: dict) -> int:
    """How much of the part can be trusted. Going on is safe when the halves are known to be of
    one file: by the mark of the server, or by the checksum at the end."""
    have = file.seek(0, os.SEEK_END)
    if not found["goes_on"] and have != found["size"] or have > found["size"]:
        file.truncate(0)
        have = file.seek(0)
    return have


def _take_rest(found: dict, file: BinaryIO, have: int, tick: Callable[[int], None]) -> None:
    with _asked(found["url"], {"Range": f"bytes={have}-"}, None) as answer:
        status, headers, stream, _ = answer
        if status in (401, 403, 404, 410):
            raise Stale("The address of the file has expired.")
        size, first, mark = _measure(status, headers, stream)
        if size != found["size"] or found["mark"] not in (None, mark):  # None: nobody has seen one
            raise Stale("Another file lies under the link now.")
        if (first or 0) != have:
            raise BadLink("The server cannot go on after a break. Try another disk.", "page")
        last = size
        if status == 206:
            last = int(headers["content-range"].partition("-")[2].partition("/")[0]) + 1
        for block in _blocks(stream, last - have):
            file.write(block)
            tick(file.tell())
