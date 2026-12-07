"""From a photograph to a page of the book: after Copista for Mac's CapturePipeline.add, for a single page. Needs NumPy
and Pillow, and no screen.

The photograph is in the book already, untouched (book.Book.add_original). Here its page is made (outline.page_of:
straightened along the paper's outline, its edges cleaned) and written beside it, and the capture is added to
`book.json`. When no book is found in the picture, as on the Mac (CapturePipeline.nothingOnTheMat): a picture taken by
hand is kept whole as its page, the empty mat photographed by Auto gives no page, and either way the capture says so
(«page-not-found») and the station says it on the glass.
"""

import io
import queue
import sys
import threading
import time

import numpy as np
from PIL import Image

import outline
from autocapture import log
from book import capture_record, now


def page_from(data, by_auto=False):
    """The page of a photograph, from its JPEG bytes: (the page's JPEG bytes, its width, its height, the corners it
    was straightened along, its sharpness, its glare, the photograph's width, its height). Without corners, no book
    was found in the picture: the page is then the photograph whole, its own bytes, or, for the empty mat photographed
    by Auto (`by_auto`), there is no page and the first three are None."""
    photo = Image.open(io.BytesIO(data))
    width, height = photo.size
    photo = photo.convert("RGB")
    page, seen = outline.page_of(photo, by_auto)
    if page is None:
        return None, None, None, None, None, None, width, height
    if seen.corners is None:
        encoded = data
    else:
        buffer = io.BytesIO()
        page.save(buffer, "JPEG", quality=outline.PAGE_QUALITY)
        encoded = buffer.getvalue()
    sharpness, glare = outline.quality(np.asarray(page))
    return encoded, page.width, page.height, seen.corners, sharpness, glare, width, height


def make_page(book, capture, data, date=None, by_auto=False):
    """Makes and stores the page of `capture`, whose photograph is the JPEG `data`, and adds the capture to the book.
    Returns its record. `by_auto`: the picture was taken by Auto (the empty mat then gives no page). A photograph
    whose page cannot be made or written is added without one, and stays in `originals/` as it was taken; if it was
    the disk that failed, the error is raised once the book knows the capture."""
    date = date or now()
    made = corners = sharpness = glare = failure = None
    width = height = 0
    try:
        encoded, page_width, page_height, corners, sharpness, glare, width, height = page_from(data, by_auto)
    except Exception as e:  # a photograph that cannot be read or straightened still belongs to the book
        print(f"page of {capture} not made: {e!r}", file=sys.stderr, flush=True)
    else:
        try:
            if encoded is not None:
                made = (book.write_page(capture, encoded), page_width, page_height)
        except OSError as e:
            failure, corners, sharpness, glare = e, None, None, None
    record = capture_record(capture, date, width, height, made, corners, sharpness, glare)
    book.add_capture(record)
    if failure:
        raise failure
    return record


class PageMaker:
    """Makes the pages one at a time on a thread of its own, so that the live picture goes on while a page is made
    (about a second on an old laptop)."""

    def __init__(self, on_error=None, on_done=None):
        self.on_error = on_error  # (capture id, OSError), called on the pages' thread
        self.on_done = on_done  # (capture id, its record), called on the pages' thread
        self.jobs = queue.Queue()
        self.thread = threading.Thread(target=self._run, name="pages", daemon=True)
        self.thread.start()

    def add(self, book, capture, data, by_auto=False):
        """Asks for the page of a photograph just stored in `book` as `capture` (`by_auto`: taken by Auto)."""
        self.jobs.put((book, capture, data, now(), by_auto))

    def _run(self):
        while True:
            job = self.jobs.get()
            if job is None:
                return
            try:
                started = time.monotonic()
                record = make_page(*job)
                made = record["pages"][0] if record["pages"] else None
                log(f"page: {job[0].folder / made['file']} {made['width']} x {made['height']}"
                    f"{'' if 'quad' in record else ', no book found, kept whole'} ({time.monotonic() - started:.2f} s)"
                    if made else f"page: none for {job[1]}, no book found")
                if self.on_done:
                    self.on_done(job[1], record)
            except OSError as e:
                print(f"page of {job[1]} not saved: {e}", file=sys.stderr, flush=True)
                if self.on_error:
                    self.on_error(job[1], e)

    def finish(self):
        """Waits until every page asked for is made and in its book: called when the station closes."""
        if self.thread.is_alive():
            self.jobs.put(None)
            self.thread.join()
