"""Files of the person: what they are, and how they get into a project.

The person's own files are only read. A video is copied as it is and never re-encoded: the renderer
puts any frame rate on the grid by itself. A photo becomes an upright sRGB PNG once, here, so that
nothing after this has to know about EXIF, HEIC or colour profiles.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

from .ops import edit_now
from .project import FPS, Project, ProjectError

# Containers a phone, a camera or a screen recorder makes. A playlist is not among them: it could
# lead the reader to other files and addresses.
CONTAINERS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts"
LOCAL = {"protocol_whitelist": "file,pipe", "format_whitelist": CONTAINERS}
VIDEOS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp", ".ts", ".mts", ".m2ts"}
MUSIC = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus"}
TRACKS = {**LOCAL, "format_whitelist": "mp3,mov,mp4,m4a,aac,wav,flac,ogg"}
PHOTOS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}
# What may lie in a photo or a logo, whatever its name says. Pillow knows many more kinds and hands
# one of them, PostScript, to a program of the system.
PICTURES = ("JPEG", "PNG", "WEBP", "HEIF", "AVIF", "GIF", "BMP", "TIFF")
PHOTO_BOX = (2160, 3840)  # twice the reel: enough for any zoom
SPARE = 1 << 30  # bytes that must stay free on the disk
STANDS = 1.0  # s: a sound that is longer than the picture by more goes on over the last picture
LASTS = "tpad=stop_duration=1:stop_mode=clone,"  # the last picture of a film for a second more
HDR = {18: "arib-std-b67", 16: "smpte2084"}  # transfer curves by their number in the file


# The sound of a whole file stands in the memory while it is listened to, 230 MB for an hour, and a
# small file may say that it lasts for days.
LONGEST = 6 * 3600


class BadFile(ProjectError):
    """The file cannot be used; the text says why."""

    code = "bad_file"


class Video(NamedTuple):
    frames: int  # of the grid, 30 a second
    width: int  # as shown, the rotation of the phone applied
    height: int
    sound: bool
    curve: str  # transfer curve of an HDR video, "" for an ordinary one
    matrix: str  # the colour matrix to assume when the file does not name one, "" when it does
    moves: int  # frames until the end of the picture; the last one stands from there to `frames`


def probe(path: Path) -> Video:
    import av

    try:
        with av.open(str(path), options=LOCAL) as file:
            stream = _picture_of(file, path)
            origin = (file.start_time or 0) / av.time_base
            tracks = [stream, *file.streams.audio[:1]]
            if stream.duration:  # a plain sound in an AVI has only the number of its samples
                longs = [track.duration or track.frames for track in tracks]
                ends = [
                    float(((track.start_time or 0) + long) * track.time_base)
                    for track, long in zip(tracks, longs, strict=True)
                ]
            else:  # MKV and WebM: some count their length from zero, some from the first picture
                last = {track.index: 0.0 for track in tracks}
                for packet in file.demux(tracks):
                    if packet.pts is not None:
                        ends_at = float((packet.pts + (packet.duration or 0)) * packet.time_base)
                        last[packet.stream.index] = max(last[packet.stream.index], ends_at)
                ends = list(last.values())
                if max(ends) < (file.duration or 0) / av.time_base - 1.2:
                    raise BadFile(f"{path.name} cannot be read to its end: a part is missing.")
                file.seek(0)
            if max(ends) - origin > LONGEST:
                long = f"{path.name} is {(max(ends) - origin) / 3600:.0f} hours long"
                raise BadFile(f"{long}, {LONGEST // 3600} hours at most: cut the needed part out.")
            end = ends[0]
            # A recorder of the screen writes no picture while nothing moves, and the voice goes on.
            # Not where the sound is only promised: an AVI that broke off still has its old length.
            stands = max(ends) > end + STANDS and _sounds(path, max(ends) - origin - STANDS)
            whole = max(ends) if stands else end
            codec = stream.codec_context
            width, height = codec.width, codec.height
            matrix = ""
            if codec.colorspace == 2:  # not named: players take BT.709 for HD and BT.601 below it
                matrix = "smpte170m" if min(width, height) < 600 else "bt709"
            picture = next(file.decode(stream))
            if picture.rotation % 180:
                width, height = height, width
            _check_end(file, tracks, end, path)
            return Video(
                int((whole - origin) * FPS + 1e-6),
                width,
                height,
                bool(file.streams.audio),
                HDR.get(codec.color_trc, ""),
                matrix,
                max(1, int((end - origin) * FPS + 1e-6)),
            )
    except (av.FFmpegError, StopIteration) as error:
        reason = _reason(error) or "there are no pictures where they should be"
        raise BadFile(f"{path.name} cannot be read to its end: {reason}.") from error


def _reason(error: Exception) -> str:
    """What the library says of a file, without the path: that one is ours."""
    return getattr(error, "strerror", None) or str(error)


def _check_end(file: Any, streams: list, end: float, path: Path) -> None:
    """A copy that broke off opens well and ends early.

    MP4 and MOV keep a list of all their packets: the last one of the picture and of the sound have
    to be there. A picture may stand still for long before the end, so its time says nothing.
    Without a list there has to be something in the last second.
    """
    import av

    last = {
        stream.index: stream.index_entries[len(stream.index_entries) - 1].timestamp
        for stream in streams
        if len(stream.index_entries) > 1
    }
    whole = file.format.name.startswith("mov") and streams[0].index in last
    if not whole:
        if end > 2:
            origin = (file.start_time or 0) / av.time_base
            with _reading(path, end - 1 - origin) as again:
                pictures = again.decode(_picture_of(again, path))
                next(shown for shown in pictures if shown.time >= end - 1.2)
        return
    for stream in streams:
        if stream.index not in last:
            continue
        file.seek(last[stream.index], stream=stream)
        packets = (packet for packet in file.demux(stream) if packet.dts is not None)
        next(p for p in packets if p.dts >= last[stream.index] and p.size and not p.is_corrupt)
    file.seek(last[streams[0].index], stream=streams[0])
    next(file.decode(streams[0]))


def _picture_of(file: Any, path: Path) -> Any:
    """The video track, not the cover picture that some files carry beside it."""
    stream = next((s for s in file.streams.video if not s.disposition & 0x400), None)
    if stream is None:
        raise BadFile(f"{path.name} has no picture in it.")
    return stream


def before(path: Path, moment: float) -> float:
    """Where to begin reading, in seconds, to have the picture that is seen at this moment.

    A recorder of the screen writes nothing while it stands still. The picture after such a stretch
    is found in an MP4 by the time of its decoding, and with B-frames that lies before the stretch:
    a jump into it lands behind it. In the TS of a camera a jump lands anywhere, and nothing can be
    seen until the next whole picture. 0 is the very beginning: read from there without a jump.
    """
    import av

    with av.open(str(path), options=LOCAL) as file:
        stream = _picture_of(file, path)
        origin = (file.start_time or 0) / av.time_base
        at, step = moment, 0.001
        while at > 0:
            file.seek(int((origin + at) * av.time_base))
            whole = (p for p in file.demux(stream) if p.pts is not None and p.is_keyframe)
            first = next(whole, None)
            if first and first.pts * first.time_base - origin <= moment:
                return at
            if first is None:  # it lies before this place
                at, step = at - step, 2 * step
                continue
            decoded = first.pts if first.dts is None else first.dts
            # Before a picture that begins long after the sound there is none to be found.
            at, step = min(at, float(decoded * first.time_base) - origin) - step, 2 * step
        return 0.0


@contextlib.contextmanager
def _reading(path: Path, moment: float) -> Iterator[Any]:
    """The file, to be decoded from the picture that is seen at this moment or from before it."""
    import av

    at = before(path, moment)
    with av.open(str(path), options=LOCAL) as file:
        if at > 0:
            file.seek(int((file.start_time or 0) + at * av.time_base))
        yield file


def _sounds(path: Path, moment: float) -> bool:
    """Whether the sound still goes on at this moment, in seconds."""
    import av

    with av.open(str(path), options=LOCAL) as file:
        if not file.streams.audio:
            return False
        moment += (file.start_time or 0) / av.time_base
        file.seek(int(moment * av.time_base))
        packets = (p for p in file.demux(file.streams.audio[0]) if p.pts is not None)
        return any((p.pts + (p.duration or 0)) * p.time_base > moment for p in packets)


def take(project: Project, path: Path, by: str = "agent") -> dict:
    """Copy a file into the project and add it as a source. The same file twice is one source."""
    path = Path(path)
    kinds = {"video": VIDEOS, "photo": PHOTOS, "music": MUSIC}
    kind = next((kind for kind, ends in kinds.items() if path.suffix.lower() in ends), "")
    if not kind:
        raise BadFile(
            f"{path.name}: only videos, photos and music can be taken, not {path.suffix or path}"
        )
    if not path.is_file():
        raise BadFile(f"There is no file {path}.")
    folder = project.folder / "sources"
    folder.mkdir(exist_ok=True)
    size = path.stat().st_size
    if not size:
        raise BadFile(f"{path.name} is empty.")
    if shutil.disk_usage(folder).free < size + SPARE:
        raise BadFile(
            f"There is no room for {path.name}: {size >> 20} MB, and 1 GB must stay free."
        )
    draft = folder / f".{os.getpid()}.part"
    try:
        if kind != "photo":
            digest = _copy(path, draft)
            name = f"{digest[:12]}{path.suffix.lower()}"
            long = probe_as(draft, path.name).frames if kind == "video" else track(draft, path.name)
            frames = {"frames": long}
            if not long:
                raise BadFile(f"{path.name} is shorter than one frame.")
        else:
            content = upright(path)
            digest = hashlib.sha256(content).hexdigest()
            name, frames = f"{digest[:12]}.png", {}
            draft.write_bytes(content)
        for source in project.load().data["sources"]:
            if source["sha256"] == digest:
                return {**source, "new": False}
        os.replace(draft, folder / name)
    finally:
        draft.unlink(missing_ok=True)
    added = {"op": "add_source", "file": f"sources/{name}", "sha256": digest, "kind": kind}
    answer = edit_now(project, by, [{**added, **frames}])
    source_id = answer["changes"][0]["source"]
    return {**project.load().sources[source_id], "new": True}


def track(path: Path, name: str) -> int:
    """The length of a music file in frames of the grid, by reading it to its end: many MP3 say
    nothing true about it, and a copy that broke off has to be noticed here."""
    import av

    try:
        with av.open(str(path), options=TRACKS) as file:
            if not file.streams.audio:
                raise BadFile(f"{name} has no sound in it.")
            stream = file.streams.audio[0]
            samples = sum(frame.samples for frame in file.decode(stream))
            seconds = samples / stream.rate
            named = float((stream.duration or 0) * (stream.time_base or 0))
    except av.FFmpegError as error:
        raise BadFile(f"{name} cannot be read as music: {_reason(error)}.") from error
    if named and seconds < named - 2:
        raise BadFile(f"{name} cannot be read to its end: a part is missing.")
    return int(seconds * FPS)


def probe_as(path: Path, name: str) -> Video:
    try:
        return probe(path)
    except BadFile as error:
        raise BadFile(str(error).replace(path.name, name)) from error


def _copy(source: Path, target: Path) -> str:
    digest = hashlib.sha256()
    with open(source, "rb") as read, open(target, "wb") as write:
        while block := read.read(1 << 20):
            digest.update(block)
            write.write(block)
    return digest.hexdigest()


def open_picture(path: Path) -> Any:
    """A picture from outside as Pillow opens it, if it is of an ordinary kind."""
    from PIL import Image

    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except ImportError:  # Hermes has it; without it only HEIC photos are refused
        pass
    Image.init()  # only now it knows all its kinds
    return Image.open(path, formats=[kind for kind in PICTURES if kind in Image.OPEN])


def upright(path: Path) -> bytes:
    """A photo as PNG: turned the right way, in sRGB, opaque, no larger than needed."""
    from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

    try:
        with open_picture(path) as opened:
            profile = opened.info.get("icc_profile")
            image = ImageOps.exif_transpose(opened)
            image.load()
    except Image.DecompressionBombError as error:
        most = f"{2 * Image.MAX_IMAGE_PIXELS / 1e6:.0f} megapixels at most"
        raise BadFile(f"{path.name} is too large a photo, {most}: save it smaller.") from error
    except (UnidentifiedImageError, OSError) as error:
        raise BadFile(f"{path.name} cannot be opened as a photo: {error}.") from error
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        image = image.convert("RGBA")
        paper = Image.new("RGBA", image.size, "white")
        image = Image.alpha_composite(paper, image)
    if profile and image.mode in ("RGB", "RGBA", "L", "CMYK"):
        if image.mode == "RGBA":
            image = image.convert("RGB")
        try:
            own = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            srgb = ImageCms.createProfile("sRGB")
            image = ImageCms.profileToProfile(image, own, srgb, outputMode="RGB")
        except ImageCms.PyCMSError:
            pass  # a damaged profile: the numbers as they are look closer than nothing at all
    image = image.convert("RGB")
    image.thumbnail(PHOTO_BOX if image.height >= image.width else PHOTO_BOX[::-1])
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=3)
    return out.getvalue()


def still(path: Path, frame: int = 0):
    """The picture of a source at a frame of the grid, as a Pillow image."""
    import av
    from PIL import Image

    if path.suffix == ".png":
        return Image.open(path).convert("RGB")
    with _reading(path, frame / FPS) as file:
        stream = _picture_of(file, path)
        moment = (file.start_time or 0) / av.time_base + frame / FPS
        shown = None
        for picture in file.decode(stream):
            if shown is None or picture.time <= moment + 0.5 / FPS:
                shown = picture
            if picture.time >= moment:
                break
        # The last one may stand for long, where nothing moves on a screen.
        long = float((shown.duration or 0) * shown.time_base) if shown else 0
        ended = shown is not None and picture.time < moment - max(2, long)
        if shown is None or (ended and not _sounds(path, frame / FPS)):
            raise BadFile(f"{path.name} is shorter than {frame / FPS:.1f} s.")
        curve = HDR.get(stream.codec_context.color_trc, "")
        image = _as_in_the_reel(shown, curve) if curve else shown.to_image()
        return image.rotate(shown.rotation, expand=True)


def _as_in_the_reel(shown: Any, curve: str) -> Any:
    """A picture of an HDR film as the renderer shows it. Taken as it is, it would be pale."""
    from PIL import Image

    from .render import to_sdr

    scale = min(1.0, PHOTO_BOX[0] / 2 / min(shown.width, shown.height))
    wide, high = (max(2, round(side * scale / 2) * 2) for side in (shown.width, shown.height))
    even = shown.reformat(width=wide, height=high, format="yuv420p10le")
    bounds = "pc" if shown.color_range == 2 else "tv"
    chain = f"setparams=color_primaries=bt2020:color_trc={curve}:colorspace=bt2020nc:"
    chain += f"range={bounds},{to_sdr(curve)}"
    chain += "scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb24"
    command = ["ffmpeg", "-v", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "yuv420p10le"]
    command += ["-s", f"{wide}x{high}", "-i", "pipe:0", "-vf", chain, "-f", "rawvideo", "pipe:1"]
    raw = even.to_ndarray().tobytes()
    done = subprocess.run(command, input=raw, capture_output=True, timeout=60)
    if done.returncode:
        reason = done.stderr.decode("utf-8", "replace").strip()[-200:]
        raise BadFile(f"A picture of the film could not be made: {reason}")
    return Image.frombytes("RGB", (wide, high), done.stdout)


def sheet(project: Project, sources: list[dict], tile: int = 270) -> bytes:
    """A numbered sheet of the materials, for the person to say "the third one"."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    # A number is that of the list, so music keeps its own and is not drawn.
    seen = [(i, source) for i, source in enumerate(sources, 1) if source["kind"] != "music"]
    if not seen:
        raise BadFile("There are no pictures among the materials yet, only music.")
    columns = min(5, len(seen))
    rows = -(-len(seen) // columns)
    high = tile * 16 // 9
    page = Image.new("RGB", (columns * (tile + 12) + 12, rows * (high + 12) + 12), "#202124")
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=40)
    for i, (place, source) in enumerate(seen):
        picture = still(project.folder / source["file"], source.get("frames", 0) // 4)
        x, y = 12 + i % columns * (tile + 12), 12 + i // columns * (high + 12)
        page.paste(ImageOps.pad(picture, (tile, high), color="#000000"), (x, y))
        label = str(place)
        if "frames" in source:
            seconds = round(source["frames"] / FPS)
            label += f"  {seconds // 60}:{seconds % 60:02d}"
        box = draw.textbbox((x + 14, y + 10), label, font=font)
        draw.rectangle((box[0] - 10, box[1] - 8, box[2] + 10, box[3] + 8), fill="#000000")
        draw.text((x + 14, y + 10), label, font=font, fill="#ffffff")
    out = io.BytesIO()
    page.save(out, "JPEG", quality=85)
    return out.getvalue()


def strip(path: Path, frames: list[int], high: int = 960) -> bytes:
    """Pictures of one file side by side."""
    from PIL import Image

    pictures = [still(path, frame) for frame in frames]
    pictures = [
        picture.resize((picture.width * high // picture.height, high)) for picture in pictures
    ]
    page = Image.new("RGB", (sum(p.width for p in pictures) + 12 * (len(pictures) - 1), high))
    x = 0
    for picture in pictures:
        page.paste(picture, (x, 0))
        x += picture.width + 12
    out = io.BytesIO()
    page.save(out, "JPEG", quality=88)
    return out.getvalue()
