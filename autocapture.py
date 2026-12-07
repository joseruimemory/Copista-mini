"""Copista mini's Auto: when to take a picture, and the small grey picture it and the outline look at. Needs only
NumPy, so it can be tested without a scanner or a screen.

A port of Copista for Mac's FrameSampler and AutoCaptureDetector (in the Copista repository,
CopistaKit/Sources/CopistaKit/Detection/AutoCapture.swift), the detector in its default mode («at every movement»),
with its states and its thresholds. As on the Mac, whether the mat is empty is measured outside it (emptymat.py) and
it is only told the answer, as the Mac's camera tells it in a StillScene.
"""

import math
import time

import numpy as np

# Auto and the outline look at a small grey picture about this wide (Copista for Mac's FrameSampler, targetWidth):
# each sample is the mean green of a whole block of pixels of the full frame, 15 x 15 on a 5104-wide one, which makes
# a picture of 340 x 255. Whole blocks matter: with them the scanner's noise between frames stays under 0.01 % of the
# samples.
SAMPLE_WIDTH = 320


def log(text):
    print(time.strftime("%H:%M:%S ") + text, flush=True)


def sample(rgb, view_scale=1):
    """FrameSampler.sample: the analysis frame of a frame (an RGB array) decoded at 1/view_scale of the full frame.

    The Mac samples the full frame: the rounded mean green of each block of `step` x `step` pixels, `step` being the
    frame's width over SAMPLE_WIDTH, a whole number. Here the frame for the glass is decoded at 1/4 (the full frame
    costs too much to decode ten times a second on an old laptop), so a block of the full frame is `step` / 4 of its
    pixels each way, not a whole number of them (3.75): each sample is the mean over the very same place of the
    picture, every pixel counting for the part of it that lies inside the block. So the samples fall where the Mac's
    fall, one for one. A frame at full size (view_scale 1) is summed as the Mac sums it, to the level."""
    g = rgb[:, :, 1]
    h, w = g.shape
    step = max(1, w * view_scale // max(1, SAMPLE_WIDTH))
    ow, oh = max(1, w * view_scale // step), max(1, h * view_scale // step)
    if step % view_scale == 0:  # whole pixels
        k = step // view_scale
        sums = g[:oh * k, :ow * k].reshape(oh, k, ow, k).sum(axis=(1, 3), dtype=np.uint32)
        return np.minimum(255, (sums + k * k // 2) // (k * k)).astype(np.uint8)
    # A block is p / q pixels of this frame each way (15 / 4): every p pixels make q samples, each pixel counting for
    # the part of it inside each sample's stretch.
    shared = math.gcd(step, view_scale)
    p, q = step // shared, view_scale // shared
    span = p / q
    weights = np.zeros((p, q), np.float32)
    for j in range(q):
        for i in range(p):
            weights[i, j] = max(0.0, min((j + 1) * span, i + 1) - max(j * span, i))

    def over_spans(values, n):
        """The sum of `values` (rows x pixels) over each of the first `n` stretches of `span` pixels of every row."""
        rows, size = values.shape
        groups = -(-n // q)
        padded = np.zeros((rows, groups * p), np.float32)
        padded[:, :min(size, groups * p)] = values[:, :groups * p]
        return (padded.reshape(rows * groups, p) @ weights).reshape(rows, groups * q)[:, :n]

    sums = over_spans(np.ascontiguousarray(over_spans(g, ow).T), oh).T
    return np.minimum(255, np.floor(sums / np.float32(span * span) + np.float32(0.5))).astype(np.uint8)


class AutoCapture:
    """When to take a picture: after something moved (a page was turned) and the scene has been still for a moment.

    In the default mode («at every movement»), a still scene practically unchanged from the last picture is not
    photographed again.
    """

    pixel_threshold = 8  # grey levels a sample must change by, between two frames, to count as moving
    motion_start_fraction = 0.02  # fraction of moving samples that means a page is being turned
    motion_start_frames = 2  # consecutive frames above it needed to arm the capture
    still_fraction = 0.004  # below it a frame counts as still (trembling fingers stay under it)
    still_seconds = 0.8  # how long the scene must stay still before the picture is taken
    duplicate_threshold = 30  # a still scene this close to the last picture is the same page...
    duplicate_fraction = 0.02  # ...under this fraction changed...
    duplicate_shift = 8  # ...allowing a move of up to 8 samples each way
    minimum_interval = 1.0  # seconds between two automatic pictures

    def __init__(self):
        self.reset()

    def reset(self):
        self.previous = None
        self.reference = None
        self.armed = False
        self.motion_run = 0
        self.still_since = None
        self.last_capture = -math.inf

    def arm(self):
        """The next still scene counts as new, even without motion before it: switching Auto on with a book already
        in place photographs it once."""
        self.armed = True
        self.still_since = None

    def observe(self, frame):
        """Auto is off: only keep the frame, so that the motion is measured from it when Auto comes on."""
        self.previous = frame

    @staticmethod
    def _offset(a, b):
        # Swift's rounded(): halves away from zero.
        d = float(a.mean()) - float(b.mean())
        return int(math.copysign(math.floor(abs(d) + 0.5), d))

    @classmethod
    def fraction_changed(cls, a, b, threshold):
        """Fraction of samples that differ by more than `threshold`, after removing the difference between the two
        means (the scanner adjusting its exposure is not motion)."""
        if a.shape != b.shape:
            return 1.0
        diff = np.abs(a.astype(np.int16) - b.astype(np.int16) - cls._offset(a, b))
        return float(np.count_nonzero(diff > threshold)) / diff.size

    @classmethod
    def shift_tolerant_fraction_changed(cls, a, b, threshold, max_shift):
        """The smallest fraction changed over small shifts of one frame against the other, on the overlap: the same
        page nudged a little scores low, a different page does not."""
        if a.shape != b.shape:
            return 1.0
        h, w = a.shape
        offset = cls._offset(a, b)
        ai, bi = a.astype(np.int16), b.astype(np.int16)
        best = 1.0
        for dy in range(-max_shift, max_shift + 1):
            for dx in range(-max_shift, max_shift + 1):
                x0, x1, y0, y1 = max(0, dx), min(w, w + dx), max(0, dy), min(h, h + dy)
                if x1 - x0 <= w // 2 or y1 - y0 <= h // 2:
                    continue
                d = np.abs(ai[y0:y1, x0:x1] - bi[y0 - dy:y1 - dy, x0 - dx:x1 - dx] - offset)
                best = min(best, float(np.count_nonzero(d > threshold)) / d.size)
        return best

    def ingest(self, frame, t, empty_mat=False, empty_mat_now=None):
        """Returns (state, capture): state is 'idle', 'moving', 'settling' or 'waiting' (for the book: the mat is
        empty); capture is True on the frame at which the picture is to be taken.

        `empty_mat`: the mat was empty when last measured (twice a second), for the state. `empty_mat_now`: a function
        that measures it on this very frame, asked only when a still scene is about to be photographed (the last
        measurement may be from before the book was laid down or lifted away); without it, `empty_mat` decides."""
        last = self.previous
        self.previous = frame
        if last is None or last.shape != frame.shape:
            return ("moving" if self.armed else "idle"), False
        moving = self.fraction_changed(frame, last, self.pixel_threshold)
        if moving >= self.motion_start_fraction:
            self.motion_run += 1
            self.still_since = None
            if self.motion_run >= self.motion_start_frames:
                self.armed = True
            return ("moving" if self.armed else "idle"), False
        self.motion_run = 0
        if moving > self.still_fraction:
            self.still_since = None
            return ("moving" if self.armed else "idle"), False
        # A still scene with no book on the mat: Auto stays on, and waits for one.
        rest = "waiting" if empty_mat else "idle"
        if not self.armed:
            return rest, False
        if self.still_since is None:
            self.still_since = t
        if t - self.still_since >= self.still_seconds and t - self.last_capture >= self.minimum_interval:
            self.armed = False
            self.still_since = None
            if empty_mat_now() if empty_mat_now else empty_mat:
                # Nothing to photograph. The book laid down next moves the scene, which arms the capture again.
                log("auto: the empty mat, no picture")
                return "waiting", False
            if self.reference is not None:
                changed = self.shift_tolerant_fraction_changed(frame, self.reference, self.duplicate_threshold,
                                                               self.duplicate_shift)
                if changed < self.duplicate_fraction:
                    # Something moved, but the page is the one already photographed.
                    log(f"auto: same page as the last picture ({changed:.2%} changed), no picture")
                    return "idle", False
            self.last_capture = t
            self.reference = frame
            return "idle", True
        if empty_mat:
            return "waiting", False
        return "settling", False

    def note_captured(self, t):
        """After any picture (by hand too): the current scene is the one not to photograph again."""
        self.reference = self.previous
        self.armed = False
        self.still_since = None
        self.motion_run = 0
        self.last_capture = t
