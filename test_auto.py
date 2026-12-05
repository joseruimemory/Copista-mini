"""Offline test of Copista mini's Auto, with synthetic pages, hands, covers, light changes and the empty mat. Needs
NumPy and Pillow only.

Runs the app's own AutoCapture, shows_empty_mat() and sample() at 10 frames a second of simulated time, on frames as the
app sees them (decoded at 1/4: 1276 x 957), the mat measured as the app measures it (twice a second, and on the frame
about to be photographed). Then the empty-mat test alone, on the test pictures of Copista for Mac's own test of it
(ImagingTests.swift), with the answers it expects. The scene under the pages is a synthetic book on a dark mat with
synthetic sensor noise; with a folder of three consecutive real frames from a scanner (0001.jpg to 0003.jpg, a book in
place, nothing moving), the scene and the noise are the real ones.

Usage: python3 test_auto.py [folder]    Exit status 0 when every case comes out as expected.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from autocapture import AutoCapture, sample  # noqa: E402
from emptymat import shows_empty_mat  # noqa: E402

VIEW_SCALE = 4  # as in copista_mini.py
W, H = 5104 // VIEW_SCALE, 3828 // VIEW_SCALE


def real_frames(folder):
    frames = []
    for name in ("0001.jpg", "0002.jpg", "0003.jpg"):
        im = Image.open(folder / name)
        im.draft("RGB", (im.width // VIEW_SCALE, im.height // VIEW_SCALE))
        frames.append(np.asarray(im.convert("RGB").resize((W, H))).astype(np.int16))
    return frames


def page(seed, box=(330, 120, 1010, 900)):
    """A page of text: paper, lines of words of varying length."""
    rng = np.random.default_rng(seed)
    x0, y0, x1, y1 = box
    im = Image.new("RGB", (x1 - x0, y1 - y0), (236, 232, 222))
    d = ImageDraw.Draw(im)
    y = 40
    while y < y1 - y0 - 40:
        x = 40
        while x < x1 - x0 - 80:
            w = int(rng.integers(15, 70))
            d.rectangle((x, y, x + w, y + 9), fill=(40, 38, 35))
            x += w + 10
        y += int(rng.integers(20, 26))
    return np.asarray(im).astype(np.int16), box


def on_mat(base, sheet, dx=0, dy=0):
    out = base.copy()
    img, (x0, y0, x1, y1) = sheet
    out[y0 + dy:y1 + dy, x0 + dx:x1 + dx] = img
    return out


def synthetic_frames():
    """A book open on a black mat (both pages printed, under half the picture), in three frames of sensor noise."""
    rng = np.random.default_rng(0)
    scene = np.full((H, W, 3), 14, np.int16)
    for seed, box in ((10, (260, 150, 640, 860)), (11, (640, 150, 1020, 860))):
        scene = on_mat(scene, page(seed, box))
    return [np.clip(scene + rng.normal(0, 1.5, scene.shape).round().astype(np.int16), 0, 255) for _ in range(3)]


real = real_frames(Path(sys.argv[1])) if len(sys.argv) > 1 else synthetic_frames()
print("scene:", f"real frames from {sys.argv[1]}" if len(sys.argv) > 1 else "synthetic")


def hand(base, k, n):
    """A dark hand crossing the picture: frame k of n."""
    out = base.copy()
    cx = int(W * (k + 0.5) / n)
    out[200:800, max(0, cx - 150):cx + 150] = (60, 45, 40)
    return out


def noisy(img, i):
    """Sensor noise: the difference between frame i % 3 of the scene and the mean of the three."""
    mean = sum(real) // 3
    return np.clip(img + (real[i % 3] - mean), 0, 255).astype(np.uint8)


A = sum(real) // 3
B = on_mat(A, page(1))
C = on_mat(A, page(2))
# A closed book with a plain cover (one colour, nothing printed) filling 66 % of the picture (1040 x 780 of 1276 x 957):
# so uniform that a check for the empty mat by the contrast of the picture alone would take it for one.
COVER = A.copy()
COVER[90:870, 120:1160] = (128, 42, 36)
EMPTY = np.full_like(A, 14)  # the black mat with nothing on it

det = AutoCapture()
t, i = 0.0, 0
mat = {"empty": False, "time": -math.inf}  # as Station.empty_mat and empty_mat_time


def run(name, frames, expect, last_state=None):
    """Feeds the frames to Auto as the app does; true when it takes `expect` pictures (and ends in `last_state`)."""
    global t, i
    got = 0
    states = []
    for f in frames:
        frame = sample(noisy(f, i), VIEW_SCALE)
        fresh = None
        if t - mat["time"] >= 0.5:
            mat["time"] = t
            fresh = mat["empty"] = shows_empty_mat(frame)
        state, capture = det.ingest(frame, t, empty_mat=mat["empty"],
                                    empty_mat_now=lambda: fresh if fresh is not None else shows_empty_mat(frame))
        if not states or states[-1] != state:
            states.append(state)
        got += capture
        t += 0.1
        i += 1
    good = got == expect and (last_state is None or states[-1] == last_state)
    print(f"{'OK ' if good else 'FAIL'} {name}: {got} picture(s), expected {expect}; states {' > '.join(states)}")
    return good


# The noise between frames of a still scene, as the detector sees it.
fr = [sample(r.astype(np.uint8), VIEW_SCALE) for r in real]
print("noise between frames:",
      ", ".join(f"{AutoCapture.fraction_changed(fr[a], fr[b], 8):.4%}" for a, b in ((0, 1), (1, 2), (0, 2))),
      f"(still below {AutoCapture.still_fraction:.1%})")

results = []
det.arm()  # Auto switched on with something in place
results.append(run("1. Auto on, book in place, still 2 s", [A] * 20, 1))
results.append(run("2. nothing moves for 5 s", [A] * 50, 0))
results.append(run("3. a page is laid (hand 1 s), then still 2 s", [hand(A, k, 10) for k in range(10)] + [B] * 20, 1))
results.append(run("4. the page stays 5 s", [B] * 50, 0))
results.append(run("5. a hand passes over it, page untouched", [hand(B, k, 10) for k in range(10)] + [B] * 20, 0))
results.append(run("6. the light changes by +12 levels at once", [np.clip(B + 12, 0, 255)] * 30, 0))
results.append(run("7. a hand turns to a new page, still only 0.5 s, then moves again",
                   [hand(B, k, 10) for k in range(10)] + [C] * 5 + [hand(C, k, 10) for k in range(10)] + [C] * 20, 1))
results.append(run("8. a single damaged frame (one frame differs)", [C] * 5 + [B] + [C] * 20, 0))
results.append(run("9. the book is taken away: the empty mat, no picture",
                   [hand(C, k, 10) for k in range(10)] + [EMPTY] * 20, 0, "waiting"))
results.append(run("10. a plain cover filling 66% of the picture is laid: photographed",
                   [hand(EMPTY, k, 10) for k in range(10)] + [COVER] * 20, 1, "idle"))
results.append(run("11. the cover is taken away: the empty mat, no picture",
                   [hand(COVER, k, 10) for k in range(10)] + [EMPTY] * 20, 0, "waiting"))
results.append(run("12. the open book is laid again", [hand(EMPTY, k, 10) for k in range(10)] + [B] * 20, 1, "idle"))
results.append(run("13a. the same page nudged 1 sample (16 px): same page, skipped",
                   [hand(B, k, 10) for k in range(10)] + [on_mat(A, page(1), 4, 4)] * 20, 0))
results.append(run("13b. the same page nudged 3 samples (48 px): photographed again, as in Copista for Mac",
                   [hand(B, k, 10) for k in range(10)] + [on_mat(A, page(1), 12, 12)] * 20, 1))
for n in (4, 12):
    f = AutoCapture.shift_tolerant_fraction_changed(sample(on_mat(A, page(1), n, n).astype(np.uint8), VIEW_SCALE),
                                                    sample(B.astype(np.uint8), VIEW_SCALE), 30, 8)
    print(f"    nudge {n // 4} sample(s): {f:.2%} changed (taken as the same page below 2%)")
det.note_captured(t)
results.append(run("14. the same page moved 12 samples (192 px)",
                   [hand(B, k, 10) for k in range(10)] + [on_mat(A, page(1), 48, 48)] * 20, 1))

# The empty-mat test alone, on Copista for Mac's own test pictures (ImagingTests.swift: testEmptyMatGivesNoPage,
# testTheLampsLightOnTheLiftedMatIsNotPaper, testDarkCoversAndBookletsAreBooksAndAHandIsNot), 1600 x 1200 grey, asked
# as the Mac asks a photograph: reduced to 800 x 600 (and the lifted mat also as a live frame, 320 wide).


def grey(value):
    return np.full((1200, 1600), value, np.int64)


def fill(img, x, y, w, h, value):
    img[y:y + h, x:x + w] = value
    return img


def halved(img):
    """PixelImage.gray(downscaledBy: 2): the rounded mean of 2 x 2 pixels."""
    return ((img.reshape(600, 2, 800, 2).sum(axis=(1, 3)) + 2) // 4).astype(np.uint8)


def live(img):
    """FrameSampler.sample(targetWidth: 320) of a 1600-wide picture: the rounded mean of 5 x 5 pixels."""
    return ((img.reshape(240, 5, 320, 5).sum(axis=(1, 3)) + 12) // 25).astype(np.uint8)


def lifted_mat():
    """TestImages.liftedMat(): the lamp's soft band on the mat, lifted to grey by the exposure, two glass weights."""
    x, y = np.arange(1600)[None, :], np.arange(1200)[:, None]
    u, v = (x - 800) / (1600 / 6), (y - 600) / 1200
    img = (73 + 77 * np.exp(-u * u) * (1 - 0.3 * v * v)).astype(np.int64)
    for cx in (1600 * 0.05, 1600 * 0.95):
        cy, r = 1200 * 0.48, 1600 * 0.06
        d = np.hypot(x - cx, y - cy)
        img[(d <= r) & ((d > r * 0.75) | (d < r * 0.15))] = 235
        img[(d <= r) & (d <= r * 0.75) & (d >= r * 0.15)] = 60
    return img


def hand_alone():
    """An arm from the bottom edge, slanting to a palm (skin colour, as the Mac's luma sees it)."""
    img = grey(15)
    y, x = np.mgrid[500:1200, 600:1000]
    tt = np.clip((y - 600) / 600, 0, 1)
    cx, r = 760 + 120 * (1 - tt), 60 + 30 * (1 - tt)
    skin = (29 * 206 + 150 * 152 + 77 * 120) >> 8
    img[500:1200, 600:1000][(np.abs(x - cx) < r) | (np.hypot(x - 880, y - 600) < 95)] = skin
    return img


mat_with_lamp = fill(fill(fill(grey(14), 400, 200, 800, 800, 24), 600, 400, 400, 400, 32), 0, 500, 60, 110, 130)
lit = lifted_mat()
lit[260:920, 560:1040] = np.minimum(255, (lit[260:920, 560:1040] * 1.35).astype(np.int64))
print("the empty-mat test on Copista for Mac's test pictures:")
for name, picture, empty in (
        ("the mat, the lamp's light and a pocket knife", halved(mat_with_lamp), True),
        ("a small book on it", halved(fill(mat_with_lamp.copy(), 700, 520, 260, 180, 220)), False),
        ("a sheet filling the picture", halved(grey(210)), False),
        ("the lifted mat: the lamp's band and two glass weights", halved(lifted_mat()), True),
        ("the same, as a live frame", live(lifted_mat()), True),
        ("a black cover in the lamp's light", halved(lit), False),
        ("a black cover at a book's exposure", halved(fill(grey(15), 560, 260, 480, 660, 37)), False),
        ("a booklet of 5 x 7 cm", halved(fill(grey(15), 700, 480, 170, 230, 215)), False),
        ("a hand alone", halved(hand_alone()), True)):
    got = shows_empty_mat(picture)
    results.append(got == empty)
    print(f"{'OK ' if got == empty else 'FAIL'} {name}: {'empty' if got else 'a book'}, "
          f"as on the Mac: {'empty' if empty else 'a book'}")
print(f"{sum(results)} of {len(results)} as expected")
sys.exit(0 if all(results) else 1)
