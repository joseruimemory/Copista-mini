"""A book on disk, kept as Copista for Mac keeps it, so that a book goes from one to the other: a folder with
`book.json`, the untouched photographs in `originals/` and the pages made from them in `pages/`. Standard library only.

After Book and BookManifest (in the Copista repository, CopistaKit/Sources/CopistaKit/Storage): the folder is named
after the title (lower case, no accents, words joined by hyphens), the captures are numbered c0001, c0002... and a
number is never used twice, and `book.json` says, for each capture, its photograph, where the paper was found and its
pages.
A photograph is never overwritten. Every change is made on `book.json` as it is on disk at that moment, under the lock
Copista for Mac takes (an exclusive flock on the book's folder), and written whole to a new file that then takes its
place.
"""

import contextlib
import fcntl
import json
import os
import re
import threading
import time
import unicodedata
import uuid
from pathlib import Path

MANIFEST, ORIGINALS, PAGES = "book.json", "originals", "pages"
FORMAT_VERSION = 1  # BookManifest.currentFormatVersion
LOCK_WAIT = 10.0  # seconds a change waits for another program holding the book's lock

_changes = threading.Lock()  # one change at a time in this process


class BookError(OSError):
    """The book cannot be read or changed; `strerror` says why, for the user."""

    def __init__(self, why):
        super().__init__(0, why)


def slug(title):
    """Book.slug: a folder-safe name. Lower case, no accents, words joined by hyphens, at most 80 characters."""
    folded = "".join(c for c in unicodedata.normalize("NFD", title) if not unicodedata.combining(c)).lower()
    out = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:80]
    return out or "book"


def now():
    """The time as `book.json` keeps it (ISO 8601, to the second, UTC)."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Book:
    """The book called `title` in the library `base`. Nothing is created on disk before the first photograph."""

    def __init__(self, base, title, application):
        self.title = title.strip()
        self.folder = Path(base) / slug(self.title)
        self.application = application  # name and version of the program, written into a new book.json

    def photographs(self):
        """How many photographs the book has: the files of `originals/` named as captures."""
        folder = self.folder / ORIGINALS
        if not folder.is_dir():
            return 0
        return sum(1 for p in folder.iterdir() if re.fullmatch(r"c\d{4,}\.jpg", p.name))

    # MARK: Changing the book

    @contextlib.contextmanager
    def _locked(self):
        """Holds the lock every program writing this book takes: an exclusive flock on its folder, tried again every
        10 ms. A filesystem that does not lock folders goes on with this process's lock only."""
        with _changes:
            fd = os.open(self.folder, os.O_RDONLY)
            try:
                deadline = time.monotonic() + LOCK_WAIT
                while True:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise BookError("the book is being changed by another program") from None
                        time.sleep(0.01)
                    except OSError:
                        break  # no locks here
                yield
            finally:
                os.close(fd)  # closing it lets the lock go

    def _read(self):
        path = self.folder / MANIFEST
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            stamp = now()
            return {"application": self.application, "captures": [], "created": stamp,
                    "formatVersion": FORMAT_VERSION, "id": str(uuid.uuid4()).upper(), "modified": stamp,
                    "nextCaptureNumber": 1, "title": self.title}
        try:
            manifest = json.loads(text)
            version, captures, number = manifest["formatVersion"], manifest["captures"], manifest["nextCaptureNumber"]
        except (ValueError, KeyError, TypeError):
            # Never written over: it may be a book whose file was damaged, to be mended by hand.
            raise BookError(f"{MANIFEST} cannot be read") from None
        if not (isinstance(version, int) and isinstance(captures, list) and isinstance(number, int)):
            raise BookError(f"{MANIFEST} cannot be read")
        if version > FORMAT_VERSION:
            raise BookError("the book was written by a newer Copista")
        return manifest

    def _commit(self, change):
        """Changes `book.json` as it is on disk now (a new one if there is none) and writes it in one step."""
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._locked():
            manifest = self._read()
            for sub in (ORIGINALS, PAGES):
                (self.folder / sub).mkdir(exist_ok=True)
            result = change(manifest)
            manifest["modified"] = now()
            # As Copista for Mac writes it: sorted keys, two spaces, slashes as they are.
            text = json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False, separators=(",", " : "))
            write_whole(self.folder / MANIFEST, text.encode("utf-8"))
            return result

    def add_original(self, data):
        """Stores a photograph, its JPEG bytes untouched, as the book's next capture. Returns (capture id, path)."""
        def reserve(manifest):
            used = {capture.get("id") for capture in manifest["captures"]}
            number = manifest["nextCaptureNumber"]
            while f"c{number:04d}" in used:
                number += 1
            manifest["nextCaptureNumber"] = number + 1
            return f"c{number:04d}"

        while True:
            capture = self._commit(reserve)
            path = self.folder / ORIGINALS / f"{capture}.jpg"
            try:
                f = open(path, "xb")  # "x" fails if the name is taken: nothing is overwritten (on any filesystem)
            except FileExistsError:
                continue  # a file left there by hand: the next number
            try:
                with f:
                    f.write(data)
            except OSError:
                path.unlink(missing_ok=True)  # a half-written photograph is not a photograph
                raise
            return capture, path

    def write_page(self, capture, data):
        """Writes the page of a capture (JPEG bytes). Returns its path relative to the book's folder."""
        relative = f"{PAGES}/{capture}.jpg"
        write_whole(self.folder / relative, data)
        return relative

    def add_capture(self, record):
        """Adds a capture's record (see `capture_record`) at the end of the book."""
        self._commit(lambda manifest: manifest["captures"].append(record))


def write_whole(path, data):
    """Writes a file so that it is either the old one or the new one, never half of it: to a temporary file beside it,
    which then takes its place."""
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(temporary, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def capture_record(capture, date, width, height, page=None, corners=None, sharpness=None, glare=None):
    """A CaptureRecord of a single page, as Copista for Mac writes it. `capture`: its id; `width`, `height`: the
    photograph's; `page`: (relative path, width, height) of the page made from it.

    With `corners` (top left, top right, bottom right, bottom left, in pixels of the photograph), the page was
    straightened along them: the engine is "vision", the word Copista for Mac writes for a straightened single page
    whichever way its corners were found, and reads back as «straightened». Without them no book was found in the
    picture, and the page is the photograph whole (engine "none", the note "page-not-found")."""
    record = {"date": date, "engine": "vision" if corners else "none", "id": capture, "mode": "single",
              "original": f"{ORIGINALS}/{capture}.jpg", "originalHeight": int(height), "originalWidth": int(width),
              "pages": [], "role": "page"}
    if corners:
        xs, ys = [float(p[0]) for p in corners], [float(p[1]) for p in corners]
        record["layout"] = {"paper": [[min(xs), min(ys)], [max(xs) - min(xs), max(ys) - min(ys)]]}
        record["quad"] = {name: [float(p[0]), float(p[1])]
                          for name, p in zip(("topLeft", "topRight", "bottomRight", "bottomLeft"), corners)}
    else:
        record["notes"] = ["page-not-found"]
    if page:
        file, page_width, page_height = page
        entry = {"file": file, "height": int(page_height), "id": capture, "side": "single", "width": int(page_width)}
        if sharpness is not None:
            entry["sharpness"] = float(sharpness)
        if glare is not None:
            entry["glare"] = float(glare)
        record["pages"].append(entry)
    return record
