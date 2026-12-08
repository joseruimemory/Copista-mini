"""Offline test of Copista mini's outline, straightened pages and books. Needs NumPy and Pillow only: no scanner, no
screen.

Copista mini follows Copista for Mac's own path, step by step, and what it must give is what the Mac gives:

1. The outline, on the test pictures of Copista for Mac's own tests (ImagingTests.swift, TiltTests.swift), built here
   pixel for pixel, against the corners Copista for Mac itself cuts each one along (test_outline_mac.json, written on
   a Mac by this file with --mac, from the same pictures as PNG). Where the Mac asked Apple's Vision, the truth of
   the picture is the reference, and what Vision gave is said.
2. What those tests of the Mac assert about the truth of each picture: the tilt, the corners, the live analysis frame.
3. The live outline: the analysis frame sampled where the Mac samples it, held within the Mac's reach (0.8 %), and
   following the paper when it moves.
4. The straightened page: its size against the Mac's page, a known perspective undone, the edges cleaned
   (BorderTrimTests), an outline's sides moved onto the paper's edge (QuadRefiner).
5. The book on disk: the folders and `book.json` as Copista for Mac keeps them, the photograph untouched, nothing
   overwritten, a book written by the Mac changed without losing anything.

With a folder, what it holds is compared too:

- the answers of Copista for Mac's own code on the very grey pictures it analysed (mac-*.json, with their
  mac-*-vivo.pgm and mac-*-foto.pgm, as the benches `mac-ensaio` and `ensaio` write them, in the folder or under it):
  the same pixels must give the same answer, to a hundredth of a pixel;
- real photographs and their answers (answers.json: for each file, the corners Copista for Mac cuts it along, and the
  corners measured by hand when there are any); and, if it has a folder `burst` of consecutive frames of a still
  cover, the live outline is followed through them.

Usage: python3 test_outline.py [folder]                Exit status 0 when every case comes out as expected.
       python3 test_outline.py --mac COPISTA-CLI [folder]   On a Mac: asks Copista for Mac again and writes its answers.

The tolerances were written before anything was measured (5 Dec 2026; those of the same pixels and of the frame's
samples, 6 Dec 2026). The measure is the worst of the four corners, in pixels of the photograph, as in Copista for
Mac's own test bench.
"""

import hashlib
import io
import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import outline  # noqa: E402
from autocapture import sample  # noqa: E402
from book import Book, BookError, slug  # noqa: E402
from emptymat import CUT, find_paper, shows_empty_mat  # noqa: E402
from pages import make_page  # noqa: E402

MAC_ANSWERS = HERE / "test_outline_mac.json"

# Same pixels in both programs (the test pictures, as PNG): one pixel of the analysis picture, which is the reduction
# factor of the photograph (2 px on a 1600-wide picture, 7 px on a 5104-wide one). The outline is found on the reduced
# picture, so its pixel is the smallest step the method has; with the same pixels in and the same rules, only the last
# bit of the arithmetic (sines, halves rounded) can differ, and that is worth one such pixel at most. More than that is
# a difference in logic.
SAME_PIXELS = 1
# Real photographs (JPEG): two pixels of the analysis picture (14 px at 5104, 0.27 % of the width). Each program
# decodes the JPEG with its own decoder (ImageIO on the Mac, libjpeg-turbo under Pillow), so the greys differ by a
# level or two and a pixel on the paper's edge can fall on either side of the level (one analysis pixel); and the tilt,
# kept to a tenth of a degree, can differ by one step, which moves a corner of a cover 2000 px tall by 3.5 px, or by
# 7 px when the step crosses the 0.2 degrees between the upright box and the outline as it lies (one more).
# For scale: the Mac's test bench accepts 20 to 30 px from the answer measured by hand on these covers, and its live
# view takes 0.8 % (40 px) for noise.
REAL_PHOTOGRAPHS = 2
# Where the Mac asks Apple's Vision (it finds no paper its own way) there is no answer of its own logic to port: the
# truth of the picture is the reference, within what the Mac's own tests allow a cover's corners, 8 px on a 1600-wide
# picture (0.5 % of the width).
FROM_THE_TRUTH = 8 / 1600
# The page against the Mac's page, in width and in height: the Mac straightens with Core Image and this with Pillow,
# so the size of a tilted page can be rounded the other way (1 px) and the cleaning of each edge can stop a line
# sooner or later (1 px at each end); an upright page is cut out without resampling, and only the rounding is left.
PAGE_SIZE = 3
PAGE_SIZE_UPRIGHT = 1
# The grey pictures Copista for Mac itself analysed (written by the bench mac-ensaio, 6 Dec 2026): the same pixels and
# the same logic can only differ in the last bit of the arithmetic. In pixels of the analysis picture.
THE_MACS_PIXELS = 0.01

results = []


def check(ok, text):
    results.append(bool(ok))
    print(f"{'OK ' if ok else 'FAIL'} {text}")
    return ok


def worst(a, b):
    """The worst of the four corners: the largest distance between a corner of `a` and the same corner of `b`."""
    return max(math.dist(p, q) for p, q in zip(a, b))


# MARK: - The Mac's test pictures (TestImages.swift)


def grey(width, height, value):
    return np.full((height, width), value, np.float64)


def fill(img, x, y, w, h, value):
    """TestImages.fill: the rectangle's whole pixels, cut at the picture's edges."""
    x0, x1 = max(0, int(x)), min(img.shape[1], int(x + w))
    y0, y1 = max(0, int(y)), min(img.shape[0], int(y + h))
    if x0 < x1 and y0 < y1:
        img[y0:y1, x0:x1] = value
    return img


def turned(img, degrees):
    """The picture turned by `degrees`, clockwise as it is seen, about its centre, the corners left black (as
    PixelImage.rotated(byDegrees:) turns it; here each pixel is read back from the upright picture, between its four
    neighbours)."""
    if degrees == 0:
        return img
    h, w = img.shape
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    y, x = np.mgrid[0:h, 0:w]
    dx, dy = x + 0.5 - w / 2, y + 0.5 - h / 2
    u, v = w / 2 + dx * c + dy * s - 0.5, h / 2 - dx * s + dy * c - 0.5
    padded = np.pad(img, 1)
    inside = (u > -1) & (u < w) & (v > -1) & (v < h)
    u, v = np.clip(u, -1, w - 1e-9) + 1, np.clip(v, -1, h - 1e-9) + 1
    x0, y0 = np.floor(u).astype(int), np.floor(v).astype(int)
    fx, fy = u - x0, v - y0
    out = ((padded[y0, x0] * (1 - fx) + padded[y0, x0 + 1] * fx) * (1 - fy)
           + (padded[y0 + 1, x0] * (1 - fx) + padded[y0 + 1, x0 + 1] * fx) * fy)
    return np.where(inside, out, 0.0)


def turned_points(points, degrees, centre):
    """CGPoint.turned(byDegrees:about:): where the points go when the picture is turned."""
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    cx, cy = centre
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in points]


def box_corners(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def open_book(paper, gutter, width=1600, height=1200):
    """TestImages.openBook: bright paper on a black mat, a dark fold, lines of «text», a narrow ruler above it."""
    x, y, w, h = paper
    img = fill(grey(width, height, 20), x, y, w, h, 225)
    fill(img, x + w / 2 - w * 0.25, y - 60, w * 0.5, 60, 200)
    line = int(y) + 40
    while line < int(y + h) - 40:
        fill(img, x + 40, line, gutter - x - 80, 6, 60)
        fill(img, gutter + 40, line, x + w - gutter - 80, 6, 60)
        line += 18
    return fill(img, gutter - 4, int(y), 8, int(h), 110)


COVER = (560, 90, 480, 680)  # testRulerAgainstACoverIsNotPaper


def cover_with_ruler(ruler):
    img = fill(grey(1600, 1200, 20), *ruler, 200)
    fill(img, *COVER, 225)
    return fill(img, COVER[0] + 60, COVER[1] + 120, COVER[2] - 120, COVER[3] - 240, 70)  # a dark drawing on the cover


def lifted_mat():
    """TestImages.liftedMat: the lamp's soft band on the mat, lifted to grey by the exposure, two glass weights."""
    x, y = np.arange(1600)[None, :], np.arange(1200)[:, None]
    u, v = (x - 800) / (1600 / 6), (y - 600) / 1200
    img = np.floor(73 + 77 * np.exp(-u * u) * (1 - 0.3 * v * v))
    for cx in (1600 * 0.05, 1600 * 0.95):
        cy, r = 1200 * 0.48, 1600 * 0.06
        d = np.hypot(x - cx, y - cy)
        img[(d <= r) & ((d > r * 0.75) | (d < r * 0.15))] = 235
        img[(d <= r) & (d <= r * 0.75) & (d >= r * 0.15)] = 60
    return img


def book_under_two_glasses(left, right, radius):
    """GlassWeightTests.bookUnderTwoGlasses: an open book on the black mat, and a glass weight standing on each page
    edge at the heights given (a bright rim; inside it, the mat beside the book, a little lighter, and the page)."""
    x0, y0, w, h = GLASSES_PAPER
    img = fill(grey(1600, 1200, 20), x0, y0, w, h, 225)
    fold = x0 + w // 2
    y = y0 + 40
    while y < y0 + h - 40:
        fill(img, x0 + 40, y, fold - 80 - x0, 6, 60)
        fill(img, fold + 40, y, x0 + w - 80 - fold, 6, 60)
        y += 18
    fill(img, fold - 4, y0, 8, h, 110)
    r = radius * 1600
    x, yy = np.arange(1600)[None, :], np.arange(1200)[:, None]
    for cx, cy in ((x0 - 0.4 * r, left), (x0 + w + 0.4 * r, right)):
        d = np.hypot(x - cx, yy - cy)
        rim = (d <= r) & ((d > 0.75 * r) | (d < 0.15 * r))
        hollow = (d <= r) & ~rim & (img == 20)
        img[rim] = 235
        img[hollow] = 60
    return img


def hand_alone():
    """An arm from the bottom edge, slanting to a palm (skin colour, as the Mac's luma sees it)."""
    img = grey(1600, 1200, 15)
    y, x = np.mgrid[500:1200, 600:1000]
    t = np.clip((y - 600) / 600, 0, 1)
    cx, r = 760 + 120 * (1 - t), 60 + 30 * (1 - t)
    skin = (29 * 206 + 150 * 152 + 77 * 120) >> 8
    img[500:1200, 600:1000][(np.abs(x - cx) < r) | (np.hypot(x - 880, y - 600) < 95)] = skin
    return img


LAID = ((800, 600), (480, 740))  # TiltTests: where the cover lies (its centre) and its size
FAR_FROM_STRAIGHT = (17.0, 20.0, -25.0, 30.0, 40.0, -44.0)  # testACoverTurnedFarFromStraightIsFound
BESIDE_THE_LAMP = (0.0, 2.0, 3.7, -5.0, 10.0, -15.0, 20.0, -30.0)  # testTheLampsLightIsNoPartOfATiltedCover
# testTheDarkerHalfOfACoverIsNotTheLampsLight: the level of the cover's lower half, how far over the mat the lamp's
# band rises, and the cover's tilt.
GLASSES_PAPER = (400, 480, 780, 580)  # GlassWeightTests.testTheBookBesideTwoGlassesIsNotARuler: the open book
# (the left glass's centre, the right one's, the radius as a fraction of the width): the first four lost the top or the
# bottom as a ruler in version 0.0.2; the last two were found whole, and stay so.
BESIDE_TWO_GLASSES = ((760, 840, 0.08), (840, 760, 0.07), (720, 760, 0.08), (760, 920, 0.08), (770, 770, 0.08), (800, 800, 0.1))
# The same, turned a little (degrees, left, right, radius): found along the book's sides, with and without the glasses.
BESIDE_TWO_GLASSES_TURNED = ((0.3, 760, 840, 0.08), (-0.4, 840, 760, 0.07), (0.7, 720, 760, 0.08), (1.2, 760, 920, 0.08),
                             (0.5, 770, 770, 0.08))
DARKER_HALF = ((75, 60.0, 0.0), (75, 60.0, 5.0), (75, 60.0, 20.0), (62, 35.0, 20.0))


def lay_cover(img, degrees, value=170, lower_half=None):
    """TiltTests.layCover: a cover lying on the picture, turned by `degrees` about its centre: every pixel whose centre
    falls inside it. With `lower_half`, its lower half at that level (a cover printed darker below)."""
    (cx, cy), (w, h) = LAID
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    y, x = np.mgrid[0:img.shape[0], 0:img.shape[1]]
    dx, dy = x + 0.5 - cx, y + 0.5 - cy
    down = -dx * s + dy * c
    inside = (np.abs(dx * c + dy * s) <= w / 2) & (np.abs(down) <= h / 2)
    img[inside] = value
    if lower_half is not None:
        img[inside & (down > 0)] = lower_half
    return img


def laid_corners(degrees):
    (cx, cy), (w, h) = LAID
    return turned_points(box_corners(cx - w / 2, cy - h / 2, w, h), degrees, (cx, cy))


def mat_under_the_lamp(middle, width=1600, height=1200, light=35.0):
    """TiltTests.matUnderTheLamp: the mat with a lamp's light on it, a soft band from the top of the picture down,
    fading, lighter where the cover's top lies than the level the mat is first cut at (the mat at 20, the band to 55;
    with a cover at 170, that level is 42). `light`: how far over the mat the band rises."""
    x, y = np.arange(width)[None, :], np.arange(height)[:, None]
    u = (x - middle) / 330
    return np.floor(20 + light * np.exp(-u * u) * (1 - 0.6 * y / height))


def pictures():
    """The pictures, in order: name -> (the picture as a 2-D uint8 array, the true corners of the paper or None)."""
    out = {}

    def add(name, img, truth=None):
        out[name] = (np.rint(img).astype(np.uint8), truth)

    # testRulerAgainstACoverIsNotPaper: a cover with a ruler laid against its top and a dark drawing on it.
    for ruler_name, ruler in (("wider", (440, 0, 720, 90)), ("narrower", (600, 0, 400, 90))):
        for degrees in (0.0, 1.2, -3.0):
            add(f"cover, {ruler_name} ruler, turned {degrees:g}", turned(cover_with_ruler(ruler), degrees),
                turned_points(box_corners(*COVER), degrees, (800, 600)))
    # TiltTests: an open book lying tilted (in the mini, one page: the whole paper).
    paper = (250, 200, 1100, 800)
    for degrees in (0.0, 3.0, -3.0, -2.5, 10.0, -14.0):
        add(f"open book, turned {degrees:g}", turned(open_book(paper, 800), degrees),
            turned_points(box_corners(*paper), degrees, (800, 600)))
    # testFindsPaperAndGutterAndIgnoresRuler.
    add("open book with a ruler above it", open_book((300, 200, 1000, 800), 820), box_corners(300, 200, 1000, 800))
    # testDarkDrawingDoesNotCutTheCoverShort: a cover whose lower half is a dark drawing.
    dark = fill(grey(1000, 800, 20), 300, 60, 420, 680, 190)
    fill(fill(dark, 300, 380, 420, 360, 70), 380, 450, 200, 150, 25)
    add("cover with a dark drawing", dark, box_corners(300, 60, 420, 680))
    # testEmptyMatGivesNoPage, testTheLampsLightOnTheLiftedMatIsNotPaper,
    # testDarkCoversAndBookletsAreBooksAndAHandIsNot.
    mat = fill(fill(fill(grey(1600, 1200, 14), 400, 200, 800, 800, 24), 600, 400, 400, 400, 32), 0, 500, 60, 110, 130)
    add("the mat, the lamp's light and a pocket knife", mat)
    add("a small book on it", fill(mat.copy(), 700, 520, 260, 180, 220), box_corners(700, 520, 260, 180))
    add("a sheet filling the picture", grey(1600, 1200, 210))
    add("the lifted mat: the lamp's band and two glass weights", lifted_mat())
    lit = lifted_mat()
    lit[260:920, 560:1040] = np.minimum(255, np.floor(lit[260:920, 560:1040] * 1.35))
    add("a black cover in the lamp's light", lit, box_corners(560, 260, 480, 660))
    add("a black cover at a book's exposure", fill(grey(1600, 1200, 15), 560, 260, 480, 660, 37),
        box_corners(560, 260, 480, 660))
    add("a booklet of 5 x 7 cm", fill(grey(1600, 1200, 15), 700, 480, 170, 230, 215), box_corners(700, 480, 170, 230))
    add("a hand alone", hand_alone())
    # TiltTests, testACoverTurnedFarFromStraightIsFound and testTheLampsLightIsNoPartOfATiltedCover: a cover turned far
    # from straight (no row of its upright box is covered to three quarters), and a tilted cover beside the lamp's
    # light (which joins its region at the level the mat is first cut at).
    for degrees in FAR_FROM_STRAIGHT:
        add(f"cover far from straight, turned {degrees:g}", lay_cover(grey(1600, 1200, 20), degrees), laid_corners(degrees))
    for degrees in BESIDE_THE_LAMP:
        add(f"cover beside the lamp's light, turned {degrees:g}",
            lay_cover(mat_under_the_lamp(LAID[0][0] - 60), degrees), laid_corners(degrees))
    # testTheDarkerHalfOfACoverIsNotTheLampsLight: a cover whose lower half is darker, beside the lamp's light; the
    # level at which the light is gone is above that half too, and the cover must stay whole.
    for lower_half, light, degrees in DARKER_HALF:
        add(f"cover with a darker half ({lower_half}) beside a lamp ({light:g}), turned {degrees:g}",
            lay_cover(mat_under_the_lamp(LAID[0][0] - 60, light=light), degrees, lower_half=lower_half), laid_corners(degrees))
    # GlassWeightTests.testTheBookBesideTwoGlassesIsNotARuler: two glasses standing on the page edges of an open book
    # are not a ruler's ends.
    for left, right, radius in BESIDE_TWO_GLASSES:
        add(f"open book beside two glasses at {left} and {right}, radius {radius:g}",
            book_under_two_glasses(left, right, radius), box_corners(*GLASSES_PAPER))
    for degrees, left, right, radius in BESIDE_TWO_GLASSES_TURNED:
        add(f"open book beside two glasses at {left} and {right}, radius {radius:g}, turned {degrees:g}",
            turned(book_under_two_glasses(left, right, radius), degrees),
            turned_points(box_corners(*GLASSES_PAPER), degrees, (800, 600)))
    return out


def rgb_of(img):
    return np.repeat(img[:, :, None], 3, axis=2)


def digest(img):
    return hashlib.sha256(img.tobytes()).hexdigest()[:16]


# MARK: - Asking Copista for Mac (on a Mac, with its copista-cli)


def quad_points(q):
    return [list(q[k]) for k in ("topLeft", "topRight", "bottomRight", "bottomLeft")] if q else None


def ask_the_mac(cli, files, work):
    """What Copista for Mac makes of each picture file as a single page: the corners it is cut along, its page, and
    whether its own search for the paper found one (otherwise the corners are Vision's)."""
    book = work / "mac-book"
    run = subprocess.run([cli, "process", *map(str, files), "--book", str(book), "--mode", "single", "--no-light"],
                         capture_output=True, text=True)
    if run.returncode != 0:
        sys.exit(f"copista-cli process failed: {run.stderr}")
    captures = json.loads((book / "book.json").read_text())["captures"]
    answers = []
    for file, capture in zip(files, captures):
        found = subprocess.run([cli, "layout", str(file)], capture_output=True, text=True)
        page = capture["pages"][0] if capture["pages"] else None
        notes = capture.get("notes", [])
        answers.append({
            "corners": quad_points(capture.get("quad")),
            "engine": capture["engine"],
            "notes": notes,
            # Its own outline when its search found the paper and the picture was not the empty mat.
            "own_outline": found.returncode == 0 and "page-not-found" not in notes and capture.get("quad") is not None,
            "page": [page["width"], page["height"]] if page else None,
            "sharpness": page.get("sharpness") if page else None,
            "glare": page.get("glare") if page else None,
        })
    return answers


def write_mac_answers(cli):
    work = Path(tempfile.mkdtemp(prefix="copista-mini-test-"))
    try:
        files, shas = [], {}
        for i, (name, (img, _)) in enumerate(pictures().items()):
            file = work / f"{i:02d}.png"
            Image.fromarray(rgb_of(img)).save(file)
            files.append(file)
            shas[name] = digest(img)
        answers = ask_the_mac(cli, files, work)
        # And the other way round: a book written here, read by Copista for Mac.
        ours = Book(work / "library", "Read by the Mac", "Copista mini test")
        data = jpeg_of(pictures()["cover, wider ruler, turned 1.2"][0])
        capture, _ = ours.add_original(data)
        make_page(ours, capture, data)
        roles = subprocess.run([cli, "roles", str(ours.folder)], capture_output=True, text=True)
        reads = roles.returncode == 0 and capture in roles.stdout
        print(f"Copista for Mac reads a book written here: {'yes' if reads else 'NO'}  ({roles.stdout.strip()!r})")
        version = subprocess.run(["shasum", "-a", "256", cli], capture_output=True, text=True).stdout.split()[0][:16]
        MAC_ANSWERS.write_text(json.dumps({
            "note": ("What Copista for Mac (copista-cli process --mode single --no-light) makes of the pictures of "
                     "test_outline.py, each given to it as a PNG. Written by test_outline.py --mac."),
            "copista_cli_sha256": version, "written": time.strftime("%Y-%m-%d"), "reads_our_book": reads,
            "pictures": {name: dict(answer, sha256=shas[name]) for name, answer in zip(shas, answers)},
        }, indent=1) + "\n")
        print(f"written: {MAC_ANSWERS}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def jpeg_of(img, quality=95):
    buffer = io.BytesIO()
    Image.fromarray(rgb_of(img) if img.ndim == 2 else img).save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


# MARK: - 1. Against Copista for Mac


def against_the_mac():
    print("1. the outline, against the corners Copista for Mac cuts each of its test pictures along")
    if not MAC_ANSWERS.exists():
        check(False, f"{MAC_ANSWERS.name} is missing")
        return
    mac = json.loads(MAC_ANSWERS.read_text())["pictures"]
    for name, (img, truth) in pictures().items():
        answer = mac.get(name)
        if answer is None:
            check(False, f"{name}: no answer of the Mac")
            continue
        same = "" if answer["sha256"] == digest(img) else "  [the picture built here is not the one the Mac was given]"
        seen = outline.on_photo(rgb_of(img))
        factor = max(1, img.shape[1] // outline.ANALYSIS_WIDTH)
        if "page-not-found" in answer["notes"]:
            here = "none" if seen.corners is None else "an outline"
            check(seen.corners is None, f"{name}: no page on the Mac; here {here}{same}")
        elif answer["own_outline"]:
            if seen.corners is None:
                check(False, f"{name}: no outline here, one on the Mac{same}")
                continue
            d = worst(seen.corners, answer["corners"])
            check(d <= SAME_PIXELS * factor,
                  f"{name}: {d:.2f} px from the Mac's corners (tolerance {SAME_PIXELS * factor} px){same}")
        else:
            # The Mac's own search found no paper, and it asked Vision: the truth of the picture is the reference.
            limit = FROM_THE_TRUTH * img.shape[1]
            vision = f"{worst(answer['corners'], truth):.1f} px" if answer["corners"] and truth else "no corners"
            if truth is None:
                # A sheet filling the picture: Vision gives the Mac an outline of nearly all of it, and so does its
                # stand-in here, the picture's own frame.
                h, w = img.shape
                frame = [(0.0, 0.0), (float(w), 0.0), (float(w), float(h)), (0.0, float(h))]
                vision = f"{worst(answer['corners'], frame):.0f} px from the picture's frame" if answer["corners"] else "none"
                d = worst(seen.corners, frame) if seen.corners else None
                check(d is not None and d <= limit, f"{name}: the outline is the picture's frame, "
                      f"{'none' if d is None else f'{d:.1f} px from it'} (tolerance {limit:.0f} px; the Mac, by Vision: "
                      f"{vision}){same}")
            elif seen.corners is None:
                check(False, f"{name}: no outline here (the Mac, by Vision: {vision} from the truth){same}")
            else:
                d = worst(seen.corners, truth)
                check(d <= limit, f"{name}: {d:.1f} px from the truth (tolerance {limit:.0f} px; "
                      f"the Mac, by Vision: {vision}){same}")


# MARK: - 2. What the Mac's tests assert


def like_the_macs_tests():
    print("2. what Copista for Mac's tests assert of these pictures")
    made = pictures()
    for name, (img, truth) in made.items():
        if not name.startswith(("cover,", "open book, turned")):
            continue
        degrees = float(name.rsplit(" ", 1)[1])
        seen = outline.on_photo(rgb_of(img))
        if seen.corners is None:
            check(False, f"{name}: no outline")
            continue
        # testRulerAgainstACoverIsNotPaper (0.3 degrees, 8 px), testTiltIsMeasuredFromThePaper (0.3 degrees),
        # testOutlineFollowsTheTilt (6 px on the photograph).
        limit = 8 if name.startswith("cover,") else 6
        tilt = seen.tilt or 0.0
        if abs(degrees) <= 3:
            d = worst(seen.corners, truth)
            check(abs(tilt - degrees) <= 0.3 and d < limit,
                  f"{name}: tilt {tilt:+.1f}, corners {d:.1f} px from the truth (0.3 degrees, {limit} px)")
        else:
            check(abs(tilt - degrees) <= 0.3, f"{name}: tilt {tilt:+.1f} (0.3 degrees)")
    # testACoverTurnedFarFromStraightIsFound, testTheLampsLightIsNoPartOfATiltedCover: a book on the mat, its tilt
    # (0.3 degrees), its corners (8 px), the live outline (12.5 px), and a page the cover's size (12 px).
    for name, (img, truth) in made.items():
        if not name.startswith(("cover far from straight", "cover beside the lamp's light")):
            continue
        degrees = float(name.rsplit(" ", 1)[1])
        page, seen = outline.page_of(Image.fromarray(rgb_of(img)))
        frame = ((img.astype(np.int64).reshape(240, 5, 320, 5).sum(axis=(1, 3)) + 12) // 25).astype(np.uint8)
        live = outline.on_frame(frame)
        if seen.corners is None or live.corners is None:
            check(False, f"{name}: {'the empty mat' if seen.empty or live.empty else 'no outline'}")
            continue
        d = worst(seen.corners, truth)
        dl = worst([(x * img.shape[1], y * img.shape[0]) for x, y in live.corners], truth)
        size = max(abs(page.width - LAID[1][0]), abs(page.height - LAID[1][1]))
        check(abs((seen.tilt or 0.0) - degrees) <= 0.3 and d <= 8 and dl <= 12.5 and size <= 12 and seen.found == "paper",
              f"{name}: tilt {seen.tilt or 0.0:+.1f}, corners {d:.1f} px from the truth, live {dl:.1f} px, page "
              f"{page.width} x {page.height} (0.3 degrees, 8 px, 12.5 px, 12 px of 480 x 740)")
    # testTheDarkerHalfOfACoverIsNotTheLampsLight: the cover is not cut in half (its height is 740 px).
    for name, (img, truth) in made.items():
        if not name.startswith("cover with a darker half"):
            continue
        seen = outline.on_photo(rgb_of(img))
        frame = ((img.astype(np.int64).reshape(240, 5, 320, 5).sum(axis=(1, 3)) + 12) // 25).astype(np.uint8)
        live = outline.on_frame(frame)
        if seen.corners is None or live.corners is None:
            check(False, f"{name}: {'the empty mat' if seen.empty or live.empty else 'no outline'}")
            continue
        tall = outline._sides(seen.corners)[1]
        live_tall = outline._sides([(x * img.shape[1], y * img.shape[0]) for x, y in live.corners])[1]
        check(tall > 0.9 * LAID[1][1] and live_tall > 0.9 * LAID[1][1],
              f"{name}: {tall:.0f} px tall on the photograph, {live_tall:.0f} live (more than {0.9 * LAID[1][1]:.0f}: not its "
              "lighter half alone)")
    # testTheBookBesideTwoGlassesIsNotARuler: the book's box, each side within 12 px (none of it taken for a ruler).
    for name, (img, truth) in made.items():
        if not name.startswith("open book beside two glasses"):
            continue
        seen = outline.on_photo(rgb_of(img))
        if seen.corners is None:
            check(False, f"{name}: no outline")
            continue
        if ", turned " in name:
            d = worst(seen.corners, truth)
            check(d < 12, f"{name}: the book's corners, {d:.1f} px from the truth (12 px)")
            continue
        xs, ys = [p[0] for p in seen.corners], [p[1] for p in seen.corners]
        x0, y0, w, h = GLASSES_PAPER
        d = max(abs(min(xs) - x0), abs(min(ys) - y0), abs(max(xs) - x0 - w), abs(max(ys) - y0 - h))
        check(d <= 12, f"{name}: the book's box, its sides {d:.1f} px from the truth (12 px)")
    # The live analysis frame, as FrameHub finds the outline (about 320 wide): within 2.5 of its pixels.
    for degrees in (3.0, -3.0):
        img, truth = made[f"open book, turned {degrees:g}"]
        frame = ((img.astype(np.int64).reshape(240, 5, 320, 5).sum(axis=(1, 3)) + 12) // 25).astype(np.uint8)
        seen = outline.on_frame(frame)
        if seen.corners is None:
            check(False, f"live frame, open book turned {degrees:g}: no outline")
            continue
        d = worst([(x * img.shape[1], y * img.shape[0]) for x, y in seen.corners], truth)
        check(d <= 2.5 * 5, f"live frame, open book turned {degrees:g}: {d:.1f} px from the truth (12.5 px)")


# MARK: - 3. The live outline, steady


def app_frame(scene, rng):
    """A frame as the app samples it (autocapture.sample of the frame decoded at 1/4), with sensor noise."""
    noisy = np.clip(scene + rng.normal(0, 1.5, scene.shape), 0, 255).astype(np.uint8)
    return sample(rgb_of(noisy), 4)


def steady(frames):
    """The outline shown frame after frame, as the app shows it: (how many times it was drawn anew after the first,
    the widest wander of a corner of the outline found on each frame, in pixels of the photograph, frames with none)."""
    shown, redrawn, found, none = None, 0, [], 0
    for frame in frames:
        seen = outline.on_frame(frame)
        if seen.corners is None:
            none += 1
        else:
            found.append(seen.corners)
        now = outline.steadied(seen.corners, shown)
        if shown is not None and now is not shown:
            redrawn += 1
        shown = now
    wander = 0.0
    if found:
        a = np.array(found)  # frames x corners x (x, y)
        wander = float(np.hypot(*(a.max(axis=0) - a.min(axis=0)).T).max()) * 5104
    return redrawn, wander, none


def live_outline():
    print("3. the live outline: steady over the noise, and following the paper")
    rng = np.random.default_rng(1)
    # A cover lying at 1.2 degrees in the lamp's light: the mat beside it is lit to the very level the mat is cut at
    # (36), so that with the noise of each frame the paper's edge is found a little elsewhere (as on the cover of
    # 30 Nov 2026 whose outline trembled on the Mac). The test is only a test if the outline found does wander.
    def scene(dx=0):
        img = grey(1276, 957, 16)
        fill(img, 380, 0, 520, 957, 36.4)  # the lamp's band down the mat
        cover = fill(grey(1276, 957, 0), 400 + dx, 180, 470, 640, 1)
        return np.where(turned(cover, 1.2) > 0.5, 150.0, img)

    still = scene()
    redrawn, wander, none = steady([app_frame(still, rng) for _ in range(60)])
    check(redrawn == 0 and none == 0 and wander > 0, f"60 frames of a still cover: drawn anew {redrawn} times, "
          f"while the outline found on each frame wanders {wander:.0f} px ({none} frames without one)")
    shown = outline.on_frame(app_frame(still, rng)).corners
    moved = outline.on_frame(app_frame(scene(dx=26), rng)).corners  # 26 px of 1276: 2 % of the width
    follows = shown is not None and moved is not None and outline.steadied(moved, shown) is moved
    check(follows, "the cover moved by 2 % of the width: the outline follows at once")
    check(outline.steadied(None, shown) is None, "the cover taken away: no outline")
    # FrameHub.steadyReach: 0.8 % of the picture, each way.
    box = [(0.3, 0.2), (0.6, 0.2), (0.6, 0.8), (0.3, 0.8)]
    near = [(x + 0.007, y - 0.007) for x, y in box]
    far = [(x + 0.009, y) for x, y in box[:1]] + box[1:]
    check(outline.STEADY_REACH == 0.008 and outline.steadied(near, box) is box and outline.steadied(far, box) is far,
          "an outline within 0.8 % of the one shown leaves it where it is; one corner further than that is followed")
    # FrameSampler.sample: a frame at full size is summed as the Mac sums it (the rounded mean green of whole blocks,
    # 5 x 5 on a 1600-wide picture); and the frame the app decodes at 1/4 gives the same samples, in the same places.
    picture = rng.integers(0, 256, (1200, 1600, 3), dtype=np.uint8)
    blocks = ((picture[:, :, 1].astype(np.int64).reshape(240, 5, 320, 5).sum(axis=(1, 3)) + 12) // 25).astype(np.uint8)
    check(np.array_equal(sample(picture, 1), blocks), "a frame at full size is sampled as the Mac's FrameSampler samples "
          "it: 320 x 240 from 1600 x 1200, to the level")
    full = np.zeros((3828, 5104, 3), np.uint8)
    full[:, :, 1] = np.clip(still.repeat(4, axis=0).repeat(4, axis=1), 0, 255)  # each pixel of the 1/4 frame, four times
    quarter = np.zeros((957, 1276, 3), np.uint8)
    quarter[:, :, 1] = np.clip(still, 0, 255)
    a, b = sample(full, 1).astype(int), sample(quarter, 4).astype(int)
    check(a.shape == b.shape == (255, 340) and int(np.abs(a - b).max()) <= 1,
          f"the frame decoded at 1/4 is sampled where the Mac samples the full one: 340 x 255 samples of 15 x 15 pixels, "
          f"{int(np.abs(a - b).max())} level(s) apart at most")


# MARK: - 4. The page


def chessboard(width, height, square):
    y, x = np.mgrid[0:height, 0:width]
    return np.where(((x // square) + (y // square)) % 2 == 0, 230, 40).astype(np.uint8)


def the_page():
    print("4. the page: straightened, its edges cleaned")
    made = pictures()
    mac = json.loads(MAC_ANSWERS.read_text())["pictures"] if MAC_ANSWERS.exists() else {}
    for name, (img, _) in made.items():
        answer = mac.get(name)
        if not answer or not answer["own_outline"]:
            continue
        page, seen = outline.page_of(Image.fromarray(rgb_of(img)))
        upright = seen.tilt is None or abs(seen.tilt) < 0.2
        limit = PAGE_SIZE_UPRIGHT if upright else PAGE_SIZE
        dw, dh = page.width - answer["page"][0], page.height - answer["page"][1]
        check(abs(dw) <= limit and abs(dh) <= limit,
              f"{name}: page {page.width} x {page.height}, the Mac's {answer['page'][0]} x {answer['page'][1]} "
              f"({limit} px)")
    # A cover turned by 1.2 degrees comes out upright: the left edge of its drawing is in the same column at the
    # drawing's top and at its bottom.
    page, _ = outline.page_of(Image.fromarray(rgb_of(made["cover, wider ruler, turned 1.2"][0])))
    g = np.asarray(page.convert("L")).astype(int)
    edges = [int(np.argmax(g[y, :g.shape[1] // 2] < 150)) for y in (g.shape[0] // 4, 3 * g.shape[0] // 4)]
    check(abs(edges[0] - edges[1]) <= 1, f"a cover turned 1.2 degrees comes out upright: its drawing's edge at columns "
          f"{edges[0]} and {edges[1]}")
    # A known perspective is undone: a chessboard seen in perspective, straightened along its four corners.
    board = chessboard(600, 800, 50)
    corners = [(230.0, 140.0), (790.0, 95.0), (845.0, 905.0), (180.0, 860.0)]
    rows, values = [], []
    for (u, v), (x, y) in zip(corners, ((0, 0), (600, 0), (600, 800), (0, 800))):
        rows += [[u, v, 1, 0, 0, 0, -u * x, -v * x], [0, 0, 0, u, v, 1, -u * y, -v * y]]
        values += [x, y]
    seen_from_above = Image.fromarray(board).transform(
        (1000, 1000), Image.Transform.PERSPECTIVE,
        tuple(np.linalg.solve(np.array(rows, float), np.array(values, float))), Image.Resampling.BICUBIC)
    flat = outline.straighten(seen_from_above.convert("RGB"), corners)
    back = np.asarray(flat.convert("L").resize((600, 800))).astype(int)
    # Away from the squares' edges, where the two resamplings blur: the middle of each square.
    y, x = np.mgrid[25:800:50, 25:600:50]
    difference = float(np.abs(back[y, x] - board[y, x].astype(int)).max())
    check(difference <= 6, f"a chessboard seen in perspective comes back: its squares differ by {difference:.0f} "
          f"levels at most, page {flat.width} x {flat.height}")
    # BorderTrimTests.
    page = fill(fill(grey(600, 800, 200), 0, 792, 600, 8, 15), 587, 0, 13, 800, 15)
    check(outline._keep_box(rgb_of(page.astype(np.uint8))) == (0, 0, 586, 791),
          "dark slivers on the edges are removed, with one line more")
    page = fill(grey(300, 400, 210), 0, 100, 100, 200, 30)
    check(outline._keep_box(rgb_of(page.astype(np.uint8))) == (0, 0, 300, 400), "a clean page is left alone")
    page = fill(fill(grey(400, 500, 150), 0, 0, 220, 1, 40), 220, 0, 180, 1, 100)
    check(outline._keep_box(rgb_of(page.astype(np.uint8)))[1] == 2, "a thin shadow line is removed")
    page = fill(grey(200, 200, 200), 0, 0, 60, 200, 10)
    check(outline._keep_box(rgb_of(page.astype(np.uint8)))[0] == 6, "never more than the limit is cut")
    page = fill(grey(200, 300, 40), 0, 0, 5, 300, 5)
    check(outline._keep_box(rgb_of(page.astype(np.uint8))) == (0, 0, 200, 300), "a dark page is left alone")
    crease = grey(600, 800, 200)
    for y in range(0, 800, 40):
        fill(crease, 0, y, 2, 3, 30)
    check(outline._clean_box(rgb_of(crease.astype(np.uint8)), 0.05)[0] == 3, "specks along an edge are cleaned off")
    # QuadRefinerTests: a bright sheet turned by about 2 degrees on a dark mat, and an outline 9 px too big.
    truth = [(210.0, 100.0), (700.0, 117.0), (683.0, 610.0), (193.0, 593.0)]
    y, x = np.mgrid[0:700, 0:900] + 0.5
    inside = np.ones((700, 900), bool)
    for k in range(4):
        (ax, ay), (bx, by) = truth[k], truth[(k + 1) % 4]
        inside &= (bx - ax) * (y - ay) - (by - ay) * (x - ax) >= 0
    sheet = rgb_of(np.where(inside, 205, 18).astype(np.uint8))
    loose = [(202.0, 91.0), (709.0, 108.0), (692.0, 619.0), (184.0, 602.0)]
    d = worst(outline.refine(loose, sheet), truth)
    check(d < 3.5, f"a loose outline is moved onto the paper's edge and 1.5 px inwards: {d:.1f} px from the true corners "
          "(3.5 px)")
    plain = rgb_of(grey(400, 300, 120).astype(np.uint8))
    box = [(50.0, 40.0), (350.0, 40.0), (350.0, 260.0), (50.0, 260.0)]
    check(outline.refine(box, plain) == box, "an outline is kept as it is where there is no edge")
    # In Vision's place: the smallest box around the document, at any turn, then its sides moved onto the edge.
    for degrees in (0.0, 12.0, -33.0, 45.0):
        corners = turned_points(box_corners(330, 180, 240, 340), degrees, (450, 350))
        yy, xx = np.mgrid[0:700, 0:900] + 0.5
        inside = np.ones((700, 900), bool)
        for k in range(4):
            (ax, ay), (bx, by) = corners[k], corners[(k + 1) % 4]
            inside &= (bx - ax) * (yy - ay) - (by - ay) * (xx - ax) >= 0
        document = np.where(inside, 205, 18).astype(np.uint8)
        quad = outline.document_quad(document)
        rough = worst(quad, corners) if quad else None
        fine = worst(outline.refine(quad, rgb_of(document)), corners) if quad else None
        # Refined: on the step, which is a pixel wide, then 1.5 px inwards, on both sides of a corner (2.5 px each way).
        check(quad is not None and rough < 3 and fine < 4, f"a sheet turned {degrees:g} degrees with no paper found the "
              f"Mac's way: the document's outline {rough:.1f} px from its corners, {fine:.1f} px once refined (4 px)")


# MARK: - 5. The book


MAC_BOOK = """{
  "application" : "Copista 0.2.3",
  "captures" : [
    {
      "date" : "2026-12-03T04:01:38Z",
      "engine" : "vision",
      "id" : "c0001",
      "layout" : {
        "paper" : [
          [
            1832.1955719092507,
            559.7021316995883
          ],
          [
            1473.6089521357667,
            2037.632388347643
          ]
        ]
      },
      "mode" : "single",
      "original" : "originals/c0001.jpg",
      "originalHeight" : 3828,
      "originalWidth" : 5104,
      "pages" : [
        {
          "file" : "pages/c0001.jpg",
          "glare" : 0,
          "height" : 1981,
          "id" : "c0001",
          "printedCandidates" : [
            12
          ],
          "sharpness" : 5565.500124928588,
          "side" : "single",
          "width" : 1441
        }
      ],
      "quad" : {
        "bottomLeft" : [
          1842.8245784870323,
          2597.3345200472313
        ],
        "bottomRight" : [
          3305.8045240450174,
          2589.6743049618644
        ],
        "topLeft" : [
          1832.1955719092507,
          567.3623467849553
        ],
        "topRight" : [
          3295.1755174672357,
          559.7021316995883
        ]
      },
      "role" : "frontCover",
      "roleSetByHand" : true
    }
  ],
  "created" : "2026-12-03T03:54:11Z",
  "dpi" : 412.5,
  "formatVersion" : 1,
  "id" : "0B0B0B0B-1111-4222-8333-444444444444",
  "modified" : "2026-12-04T19:01:44Z",
  "nextCaptureNumber" : 3,
  "title" : "A Book Made on the Mac"
}"""


def the_book():
    print("5. the book on disk")
    made = pictures()
    cover = jpeg_of(made["cover, wider ruler, turned 1.2"][0])
    mat = jpeg_of(made["the mat, the lamp's light and a pocket knife"][0])
    work = Path(tempfile.mkdtemp(prefix="copista-mini-test-"))
    try:
        titles = ("A Horta Familiar", "Sobre as Relações…", "  Cartilhas do Lavrador 87-88 ", "…")
        names = [slug(title) for title in titles]
        check(names == ["a-horta-familiar", "sobre-as-relacoes", "cartilhas-do-lavrador-87-88", "book"],
              "the folder is named as Copista for Mac names it")
        book = Book(work, "Capas à Solta", "Copista mini test")
        check(book.photographs() == 0 and not book.folder.exists(), "nothing on disk before the first photograph")
        capture, path = book.add_original(cover)
        record = make_page(book, capture, cover)
        folder = work / "capas-a-solta"
        manifest = json.loads((folder / "book.json").read_text())
        page = Image.open(folder / "pages" / "c0001.jpg")
        check(capture == "c0001" and path == folder / "originals" / "c0001.jpg" and path.read_bytes() == cover,
              "the photograph is in originals/c0001.jpg, byte for byte")
        check(sorted(p.name for p in folder.iterdir()) == ["book.json", "originals", "pages"]
              and page.size == (record["pages"][0]["width"], record["pages"][0]["height"]) and page.width < 520,
              f"its page is in pages/c0001.jpg, {page.width} x {page.height}")
        check(manifest["title"] == "Capas à Solta" and manifest["formatVersion"] == 1
              and manifest["nextCaptureNumber"] == 2 and manifest["captures"] == [record]
              and record["mode"] == "single" and record["role"] == "page" and record["engine"] == "vision"
              and record["original"] == "originals/c0001.jpg" and record["pages"][0]["file"] == "pages/c0001.jpg"
              and (record["originalWidth"], record["originalHeight"]) == (1600, 1200)
              and set(record["quad"]) == {"topLeft", "topRight", "bottomRight", "bottomLeft"}
              and len(record["layout"]["paper"]) == 2 and len(manifest["id"]) == 36
              and time.strptime(record["date"], "%Y-%m-%dT%H:%M:%SZ") is not None,
              "book.json says where the paper was found and where the page is, in Copista for Mac's words")
        # The empty mat, photographed by hand: kept whole, and said so.
        capture, _ = book.add_original(mat)
        record = make_page(book, capture, mat)
        check(capture == "c0002" and record["engine"] == "none" and record["notes"] == ["page-not-found"]
              and "quad" not in record and (folder / "pages" / "c0002.jpg").read_bytes() == mat,
              "the empty mat photographed by hand: the page is the photograph whole, with the note that no book was found")
        # The same by Auto: no page (CapturePipeline.nothingOnTheMat). The photograph stays in originals/.
        auto_book = Book(work / "auto", "Auto", "Copista mini test")
        capture, path = auto_book.add_original(mat)
        record = make_page(auto_book, capture, mat, by_auto=True)
        check(record["pages"] == [] and record["notes"] == ["page-not-found"] and record["engine"] == "none"
              and path.read_bytes() == mat and not (auto_book.folder / "pages" / "c0001.jpg").exists(),
              "the empty mat photographed by Auto: no page, the note that no book was found, the photograph kept")
        capture, _ = auto_book.add_original(cover)
        record = make_page(auto_book, capture, cover, by_auto=True)
        check(len(record["pages"]) == 1 and "quad" in record, "a cover photographed by Auto: its page, as by hand")
        # A file left where the next photograph would go is never overwritten.
        (folder / "originals" / "c0003.jpg").write_bytes(b"left here by hand")
        capture, _ = book.add_original(cover)
        check(capture == "c0004" and (folder / "originals" / "c0003.jpg").read_bytes() == b"left here by hand"
              and book.photographs() == 4, "a file in the way is not overwritten: the photograph takes the next number")
        make_page(book, capture, cover)
        # A photograph that cannot be read still belongs to the book, without a page.
        capture, _ = book.add_original(b"not a picture")
        record = make_page(book, capture, b"not a picture")
        check(record["pages"] == [] and record["notes"] == ["page-not-found"]
              and [c["id"] for c in json.loads((folder / "book.json").read_text())["captures"]]
              == ["c0001", "c0002", "c0004", "c0005"],
              "a photograph that cannot be read is in the book, without a page")
        # A book made on the Mac: a photograph added here loses nothing of what the Mac wrote.
        mac_folder = work / "a-book-made-on-the-mac"
        (mac_folder / "originals").mkdir(parents=True)
        (mac_folder / "book.json").write_text(MAC_BOOK)
        mac_book = Book(work, "A Book made on the Mac", "Copista mini test")
        capture, _ = mac_book.add_original(cover)
        make_page(mac_book, capture, cover)
        before, after = json.loads(MAC_BOOK), json.loads((mac_folder / "book.json").read_text())
        check(capture == "c0003" and after["captures"][0] == before["captures"][0] and len(after["captures"]) == 2
              and after["nextCaptureNumber"] == 4 and after["modified"] != before["modified"]
              and {k: v for k, v in after.items() if k not in ("captures", "modified", "nextCaptureNumber")}
              == {k: v for k, v in before.items() if k not in ("captures", "modified", "nextCaptureNumber")},
              "a book made on the Mac: the photograph is added as c0003, and everything the Mac wrote is kept")
        # A book of a newer Copista, and a book.json that cannot be read, are left as they are.
        for title, text in (("Newer", MAC_BOOK.replace('"formatVersion" : 1', '"formatVersion" : 2')),
                            ("Damaged", MAC_BOOK[:300])):
            (work / slug(title)).mkdir()
            (work / slug(title) / "book.json").write_text(text)
            try:
                Book(work, title, "Copista mini test").add_original(cover)
                refused = False
            except BookError:
                refused = True
            check(refused and (work / slug(title) / "book.json").read_text() == text
                  and not list((work / slug(title) / "originals").glob("*.jpg")),
                  f"a book.json that is {title.lower()} is left as it is, and nothing is added")
    finally:
        shutil.rmtree(work, ignore_errors=True)


# MARK: - Real photographs


def real_photographs(folder):
    """answers.json: a list of {"file", "mac": corners or null, "own_outline": whether they are the Mac's own search's,
    "hand": corners measured by hand or null, "tolerance": for those, "hard": a known hard case, "what"}."""
    print(f"real photographs from {folder}")
    answers = json.loads((folder / "answers.json").read_text())
    hard = []
    for answer in answers:
        file = folder / answer["file"]
        if not file.exists():
            print(f"     {answer['file']}: not here")
            continue
        photo = Image.open(file).convert("RGB")
        seen = outline.on_photo(np.asarray(photo))
        factor = max(1, photo.width // outline.ANALYSIS_WIDTH)
        name = answer["file"] + (f" ({answer['what']})" if answer.get("what") else "")
        mac, hand = answer.get("mac"), answer.get("hand")
        said = []
        ok = True
        if mac is None or "page-not-found" in answer.get("notes", []):
            said.append(f"no page on the Mac; here {'none' if seen.corners is None else 'an outline'}")
            ok = seen.corners is None
        elif seen.corners is None:
            said.append("no outline here")
            ok = False
        else:
            d = worst(seen.corners, mac)
            if answer["own_outline"]:
                limit = REAL_PHOTOGRAPHS * factor
                said.append(f"{d:.1f} px from the Mac's corners (tolerance {limit} px)")
                ok = d <= limit
            else:
                said.append(f"{d:.0f} px from the corners Vision gave the Mac")
            if hand:
                d, m = worst(seen.corners, hand), worst(mac, hand)
                said.append(f"{d:.0f} px from the corners measured by hand, the Mac {m:.0f} (tolerance "
                            f"{answer['tolerance']:.0f} px)")
                if not answer["own_outline"]:
                    ok = d <= answer["tolerance"]
        if answer.get("hard"):
            hard.append(f"     {'as the bench expects' if ok else 'not within tolerance'}: {name}: {'; '.join(said)}")
        else:
            check(ok, f"{name}: {'; '.join(said)}")
    if hard:
        print("  cases Copista for Mac's test bench marks as hard, not counted:")
        print("\n".join(hard))
    # Consecutive frames of a still cover (burst/0001.jpg...), as the app sees them: decoded at 1/4 and sampled.
    burst = sorted((folder / "burst").glob("*.jpg")) if (folder / "burst").is_dir() else []
    if burst:
        frames = []
        for file in burst:
            im = Image.open(file)
            im.draft("RGB", (im.width // 4, im.height // 4))
            frames.append(sample(np.asarray(im.convert("RGB")), 4))
        redrawn, wander, none = steady(frames)
        check(redrawn == 0 and none == 0, f"{len(frames)} consecutive real frames of a still cover: the outline drawn "
              f"anew {redrawn} times, while the one found on each frame wanders {wander:.0f} px")


def read_pgm(path):
    data = path.read_bytes()
    parts = data.split(b"\n", 3)
    w, h = (int(v) for v in parts[1].split())
    return np.frombuffer(parts[3], np.uint8).reshape(h, w)


def the_macs_pixels(folder):
    """The answers of Copista for Mac's own code on the grey pictures it analysed, written by the bench mac-ensaio:
    for each mac-NAME.json, mac-NAME-vivo.pgm (the analysis frame FrameHub looked at) and mac-NAME-foto.pgm (the
    reduced luma the photograph was searched on). The same pixels must give the same answer."""
    answers = sorted(p for p in folder.rglob("mac-*.json") if (p.parent / (p.stem + "-vivo.pgm")).exists())
    if not answers:
        return
    print(f"the same pixels as Copista for Mac: {len(answers)} pictures from {folder}")
    for path in answers:
        mac = json.loads(path.read_text())
        name = f"{path.parent.name}/{path.stem[4:]}"
        # The live outline, as FrameHub.ingest finds it and LiveStatus.layout keeps it.
        frame = read_pgm(path.parent / (path.stem + "-vivo.pgm"))
        seen = outline.on_frame(frame)
        drawn = mac["live"]["drawn"]
        same = seen.empty == mac["live"]["emptyMat"] and (seen.corners is None) == (drawn is None)
        said = "the empty mat in both" if seen.empty and same else "no outline in both"
        if same and seen.corners is not None:
            h, w = frame.shape
            d = worst([(x * w, y * h) for x, y in seen.corners], [(x * w, y * h) for x, y in drawn["corners"]])
            same = d <= THE_MACS_PIXELS and seen.tilt == drawn["tilt"]
            said = f"{d:.4f} px from the Mac's, tilt {seen.tilt} and {drawn['tilt']}"
        check(same, f"{name}, live: {said if same or seen.corners is not None else 'not as the Mac'}")
        # The photograph: the empty mat, then the paper's own outline (PageLayoutDetector.detect).
        gray = read_pgm(path.parent / (path.stem + "-foto.pgm"))
        capture = mac["capture"]
        empty = shows_empty_mat(gray)
        paper = None if empty else find_paper(gray, CUT)
        theirs = None if capture["emptyMat"] else capture["detect"]
        same = empty == capture["emptyMat"] and (paper is None) == (theirs is None)
        said = "the empty mat in both" if empty and same else "no paper in both"
        if same and paper is not None:
            f = capture["factor"]
            d = worst(paper.corners, [(x / f, y / f) for x, y in theirs["corners"]])
            same = d <= THE_MACS_PIXELS and paper.tilt == theirs["tilt"]
            said = f"{d:.4f} px from the Mac's, tilt {paper.tilt} and {theirs['tilt']}"
        check(same, f"{name}, photograph: {said if same or paper is not None else 'not as the Mac'}")


def write_real_answers(cli, folder):
    """On a Mac: asks Copista for Mac for each photograph of the folder's answers.json, and writes its corners there."""
    path = folder / "answers.json"
    answers = json.loads(path.read_text())
    work = Path(tempfile.mkdtemp(prefix="copista-mini-test-"))
    try:
        for answer, mac in zip(answers, ask_the_mac(cli, [folder / a["file"] for a in answers], work)):
            answer.update(mac=mac["corners"], own_outline=mac["own_outline"], notes=mac["notes"], page=mac["page"])
        path.write_text(json.dumps(answers, indent=1, ensure_ascii=False) + "\n")
        print(f"written: {path}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    cli = None
    if args[:1] == ["--mac"]:
        cli, args = args[1], args[2:]
    folder = Path(args[0]) if args else None
    if cli:
        write_mac_answers(cli)
        if folder:
            write_real_answers(cli, folder)
    against_the_mac()
    like_the_macs_tests()
    live_outline()
    the_page()
    the_book()
    if folder:
        the_macs_pixels(folder)
        if (folder / "answers.json").exists():
            real_photographs(folder)
    print(f"{sum(results)} of {len(results)} as expected")
    sys.exit(0 if all(results) else 1)
