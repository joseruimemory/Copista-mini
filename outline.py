"""The outline of the paper: where a cover or a loose sheet lies on the mat, held steady on the live picture, and the
page straightened along it. Needs only NumPy and Pillow.

Copista for Mac's own path, step by step, with its thresholds and in its order (in the Copista repository,
CopistaKit/Sources/CopistaKit), and no rule of its own:

- the live outline (FrameHub.ingest, twice a second): the analysis frame (FrameSampler.sample, in autocapture.py); the
  empty mat first (PageLayoutDetector.showsEmptyMat), on which nothing is outlined; then the paper the mat surrounds
  (PageLayoutDetector.detect), whose corners, as fractions of the picture, are drawn (PreviewOverlay); held where it
  is shown while every corner of the new one is within 0.8 % of it (FrameHub.steadied);
- the photograph (CapturePipeline.makePages, the «Single page» mode, the only one here): the empty mat first (a
  picture taken by hand is then kept whole, one taken by Auto gives no page); then the paper's own outline, found on
  the luma reduced to about 640 wide (PixelImage.gray, PageLayoutDetector.detect), the page straightened along its
  corners (FlatRectifier.rectify) and its edges cleaned (BorderTrim); where no paper is found that way and the mat is
  not empty, the Mac asks Apple's Vision for the document's outline (FlatRectifier.detectQuad) and moves its sides
  onto the paper's edge (QuadRefiner.refine); with no outline at all, the photograph is kept whole.

The one step that cannot be ported is Vision's. In its place (`document_quad`): the largest region above the level
that best splits the picture's greys in two (the Mac's own PageLayoutDetector.otsuThreshold), and the smallest box
around it, at any turn, when its sides stand out; otherwise (a dark cover in the lamp's light, which no level tells
from the lit mat) the book the empty-mat test has just found, within its sharp sides. Then QuadRefiner.refine, ported,
as the Mac applies it to Vision's outline. Measured against Vision on the same photographs (see the project's
memory).

Not done here, and done by the Mac: the light of the page is not levelled (PaperLevel: the page keeps the scanner's
tones), an open book is not split at the fold, and its pages are not flattened.
"""

import math
from collections import namedtuple

import numpy as np
from PIL import Image

import emptymat

ANALYSIS_WIDTH = 640  # a photograph is searched on a picture about this wide (PageLayoutDetector.Options)
STEADY_REACH = 0.008  # FrameHub.steadyReach: how far the live outline may wander before it is drawn anew
PAGE_QUALITY = 92  # the JPEG quality of the pages (PipelineSettings.pageFormat)

# What lies on the mat: whether the mat is empty; the paper's four corners (top left, top right, bottom right, bottom
# left), None when there is no outline; its tilt in degrees, clockwise on the picture; and, on a photograph, where the
# corners came from: "paper" (the paper's own outline) or "document" (Vision's stand-in).
Seen = namedtuple("Seen", "empty corners tilt found", defaults=(None,))


# MARK: - The live outline (FrameHub)


def on_frame(frame):
    """What lies on the mat in a live analysis frame (autocapture.sample), as FrameHub.ingest looks at it: the empty
    mat first, then the paper. The corners as fractions of the frame's width and height, as the glass draws them."""
    if emptymat.shows_empty_mat(frame):
        return Seen(True, None, None)
    paper = emptymat.find_paper(frame, emptymat.CUT)
    if paper is None:
        return Seen(False, None, None)
    h, w = frame.shape
    return Seen(False, [(x / w, y / h) for x, y in paper.corners], paper.tilt)


def steadied(fresh, shown):
    """The live outline to show (FrameHub.steadied): the one shown already while every corner of the new one is within
    STEADY_REACH of it, so that it moves when the paper moves and not with the noise of the measurement. `fresh` and
    `shown`: four corners as fractions of the picture, or None."""
    if fresh is None or shown is None:
        return fresh
    near = all(abs(a[0] - b[0]) <= STEADY_REACH and abs(a[1] - b[1]) <= STEADY_REACH for a, b in zip(fresh, shown))
    return shown if near else fresh


# MARK: - The photograph (CapturePipeline, single page)


def grey(rgb, factor=1):
    """PixelImage.gray(downscaledBy:): the luma 77 R + 150 G + 29 B of the pixels, in 256ths, and the rounded mean of
    each block of `factor` x `factor` pixels. As the Mac adds it up: each row of a block is summed and only then
    brought down to grey levels, the fraction dropped, so that the same pixels give the same greys, to the level."""
    f = max(1, factor)
    h, w = rgb.shape[0] // f, rgb.shape[1] // f
    part = rgb[:h * f, :w * f]
    luma = part[..., 0].astype(np.uint16) * 77
    luma += part[..., 1].astype(np.uint16) * 150
    luma += part[..., 2].astype(np.uint16) * 29
    rows = luma.reshape(h, f, w, f).sum(axis=3, dtype=np.uint32) >> 8
    return np.minimum(255, (rows.sum(axis=1, dtype=np.uint32) + f * f // 2) // (f * f)).astype(np.uint8)


def on_photo(rgb):
    """What lies on the mat in a photograph (an RGB array), in the order of CapturePipeline.makePages for a single
    page: the empty mat; the paper's own outline; the document's outline, refined. The corners in pixels of the
    photograph."""
    f = max(1, rgb.shape[1] // ANALYSIS_WIDTH)
    gray = grey(rgb, f)
    if emptymat.shows_empty_mat(gray):
        return Seen(True, None, None)
    paper = emptymat.find_paper(gray, emptymat.CUT)
    if paper is not None:
        return Seen(False, [(x * f, y * f) for x, y in paper.corners], paper.tilt, "paper")
    quad = document_quad(gray)
    if quad is not None:
        quad = [(x * f, y * f) for x, y in quad]
        # FlatRectifier.detectQuad: something that small is not the page.
        width, height = _sides(quad)
        if width > rgb.shape[1] * 0.08 and height > rgb.shape[0] * 0.08:
            return Seen(False, refine(quad, rgb), None, "document")
    return Seen(False, None, None)


def _sides(corners):
    """Quad.width and Quad.height: the mean lengths of the two level sides and of the two upright ones."""
    tl, tr, br, bl = corners
    return (math.dist(tl, tr) + math.dist(bl, br)) / 2, (math.dist(tl, bl) + math.dist(tr, br)) / 2


# MARK: - In Vision's place


def document_quad(gray):
    """The outline of the most prominent document in the picture, in its own pixels (top left, top right, bottom
    right, bottom left), or None: what Copista for Mac asks Apple's Vision for (FlatRectifier.detectQuad, with
    VNDetectDocumentSegmentationRequest) when its own search finds no paper and the mat is not empty.

    Vision is a trained network and there is none here. In its place, with the Mac's own measures:

    1. the mat is everything at or under the level that best splits the picture's greys in two
       (emptymat.otsu_threshold), the document the largest region that mat does not reach from the picture's edges
       (emptymat._regions, as the search for the paper), and its outline the smallest box around it, at any turn. It
       stands when its four sides stand out from the mat (the median step across each, emptymat._side_steps, of
       MINIMUM_EDGE_STEP at least), or when none of them lies inside the picture (a sheet filling it): a cover turned
       by any angle, a booklet;
    2. otherwise no level tells the document from what is around it (a dark cover lying in the lamp's light is darker
       than the lit mat beside it), and the outline is that of the book the empty-mat test has just found
       (emptymat.find_paper with BOOK): its corners, or, when that region is soft and was a book by its sides
       (snappedSides), its box with each sharp side where it is sharp (`_within_its_sides`).

    Like Vision's, the outline is rough (found on the reduced picture), and `refine` moves its sides onto the paper's
    edge."""
    labels, sizes = emptymat._regions(gray, emptymat.otsu_threshold(gray))
    if sizes:
        largest = min(sizes, key=lambda k: (-sizes[k], k))
        box = smallest_box(labels == largest)
        if box is not None:
            sides = [sorted(side) for side in emptymat._side_steps(box, gray)]
            inside = [side for side in sides if side]
            # All four sides, or none of them (a sheet filling the picture): with one side out of the picture, the
            # region is a book joined to something that reaches the picture's edge (the lamp's band).
            if len(inside) in (0, 4) and all(side[len(side) // 2] >= emptymat.MINIMUM_EDGE_STEP for side in inside):
                return box
    book = emptymat.find_paper(gray, emptymat.BOOK)
    if book is None:
        return None
    if book.edge_step >= emptymat.MINIMUM_EDGE_STEP:
        return list(book.corners)
    return _within_its_sides(book.box, gray)


def _within_its_sides(box, gray):
    """The box (x0, y0, x1, y1) of a soft region that is a book by its sides, with each sharp side where it is sharp:
    its four corners, upright. As PageLayoutDetector.snappedSides looks for them (each side moved in or out, up to
    30 % of the box across it, to the first place where the median step across it is MINIMUM_EDGE_STEP and
    MINIMUM_EDGE_RATIO of the level outside), and there, between the two levels compared, on the row or column the
    level rises most to, coming from outside. The Mac only counts those sides, to say that there is a book, and asks
    Vision where it is."""
    h, w = gray.shape
    k = max(2, int(emptymat._rounded(w * 0.01)))
    x0, y0, x1, y1 = box
    g = gray.astype(np.float64)
    found = []
    for at, inward, lo, hi, upright, across in ((y0, 1, x0, x1, False, y1 - y0), (x1, -1, y0, y1, True, x1 - x0),
                                                (y1, -1, x0, x1, False, y1 - y0), (x0, 1, y0, y1, True, x1 - x0)):
        found.append(at)
        reach = max(3, int(0.3 * across))
        n = hi - lo + 1
        a0, a1 = lo + n // 10, hi - n // 10
        if a1 <= a0 or a1 - a0 + 1 <= n // 2:
            continue
        along = g[a0:a1 + 1] if upright else g[:, a0:a1 + 1].T  # points along the side x across it
        size = along.shape[1]
        for place in range(at - reach, at + reach + 1):
            inner, outer = place + inward * k, place - inward * k
            if not (0 <= inner < size and 0 <= outer < size):
                continue
            steps = np.sort(along[:, inner] - along[:, outer])
            outside = np.sort(along[:, outer])
            step, out = steps[steps.size // 2], outside[outside.size // 2]
            if step >= emptymat.MINIMUM_EDGE_STEP and step >= emptymat.MINIMUM_EDGE_RATIO * max(1.0, out):
                across_it = [q for q in range(outer, inner + inward, inward) if 0 <= q < size]
                levels = [float(np.median(along[:, q])) for q in across_it]
                rises = [b - a for a, b in zip(levels, levels[1:])]
                found[-1] = across_it[rises.index(max(rises)) + 1] if rises else place
                break
    top, right, bottom, left = found
    if right - left < 8 or bottom - top < 8:
        left, top, right, bottom = x0, y0, x1, y1
    return [(float(left), float(top)), (float(right), float(top)), (float(right), float(bottom)), (float(left), float(bottom))]


def smallest_box(mask):
    """The smallest rectangle, at any turn, around the pixels of `mask`, on their outer edges: its corners (top left,
    top right, bottom right, bottom left; the top side is the one nearest to level). None for an empty mask."""
    rows = np.nonzero(mask.any(axis=1))[0]
    if rows.size == 0:
        return None
    points = set()
    for y in rows:
        xs = np.nonzero(mask[y])[0]
        a, b, y = int(xs[0]), int(xs[-1]) + 1, int(y)
        points.update(((a, y), (b, y), (a, y + 1), (b, y + 1)))
    points = sorted(points)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    # The convex hull (Andrew's monotone chain), then the box along each of its sides.
    lower, upper = [], []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = np.array(lower[:-1] + upper[:-1], float)
    best = None
    for i in range(len(hull)):
        edge = hull[(i + 1) % len(hull)] - hull[i]
        if not edge.any():
            continue
        a = math.atan2(edge[1], edge[0])
        while a > math.pi / 4:  # the same box, read at a turn between -45 and 45 degrees
            a -= math.pi / 2
        while a <= -math.pi / 4:
            a += math.pi / 2
        c, s = math.cos(a), math.sin(a)
        u = hull[:, 0] * c + hull[:, 1] * s
        v = -hull[:, 0] * s + hull[:, 1] * c
        area = (u.max() - u.min()) * (v.max() - v.min())
        if best is None or area < best[0]:
            best = (area, c, s, float(u.min()), float(u.max()), float(v.min()), float(v.max()))
    if best is None:
        return None
    _, c, s, u0, u1, v0, v1 = best
    return [(u * c - v * s, u * s + v * c) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]


def refine(quad, rgb, search_fraction=0.02):
    """QuadRefiner.refine: the sides of an outline moved onto the real edge of the paper, on the photograph itself
    (`rgb`, at full size).

    Each side is searched along its normal, at 48 points spread along it, up to 2 % of the picture's longer side
    either way by half pixels, for the strongest step from dark (outside) to bright (inside), two pixels apart, of 30
    grey levels at least; a line is fitted through the steps found (total least squares, twice, dropping the points
    more than 2 px from the first line) and moved 1.5 px inwards; the corners are the crossings of the four lines. A
    side with fewer than 16 clear steps keeps its line, and a refinement that moves a corner by more than one and a
    half times the reach is not trusted."""
    h, w = rgb.shape[:2]
    corners = [np.array(p, float) for p in quad]
    centre = sum(corners) / 4
    reach = max(6.0, max(w, h) * search_fraction)
    as_it_was = [(float(p[0]), float(p[1])) for p in corners]

    def luma(x, y):
        p = rgb[y, x].astype(np.int64)
        return ((77 * p[..., 0] + 150 * p[..., 1] + 29 * p[..., 2]) >> 8).astype(np.float64)

    def sample(x, y):
        """Between four pixels of the photograph's luma; -1 outside it."""
        x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
        ok = (x0 >= 0) & (y0 >= 0) & (x0 + 1 < w) & (y0 + 1 < h)
        xs, ys = np.where(ok, x0, 0), np.where(ok, y0, 0)
        fx, fy = x - x0, y - y0
        a, b, c, d = luma(xs, ys), luma(xs + 1, ys), luma(xs, ys + 1), luma(xs + 1, ys + 1)
        return np.where(ok, (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy, -1.0)

    def normalized(v):
        return v / max(1e-9, math.hypot(v[0], v[1]))

    def fit(points):
        mean = points.mean(axis=0)
        d = points - mean
        sxx, syy, sxy = float((d[:, 0] ** 2).sum()), float((d[:, 1] ** 2).sum()), float((d[:, 0] * d[:, 1]).sum())
        angle = 0.5 * math.atan2(2 * sxy, sxx - syy)
        return mean, np.array([math.cos(angle), math.sin(angle)])

    def fit_edge(a, b):
        direction = normalized(b - a)
        normal = np.array([-direction[1], direction[0]])
        if float(np.dot((a + b) / 2 - centre, normal)) < 0:  # the normal points outwards, away from the centre
            normal = -normal
        samples = 48
        t = 0.06 + 0.88 * np.arange(samples) / (samples - 1)
        at = a[None, :] + (b - a)[None, :] * t[:, None]
        s = -reach + 0.5 * np.arange(int(math.floor(2 * reach / 0.5)) + 1)
        inside = sample(at[:, 0:1] + normal[0] * (s[None, :] - 1), at[:, 1:2] + normal[1] * (s[None, :] - 1))
        outside = sample(at[:, 0:1] + normal[0] * (s[None, :] + 1), at[:, 1:2] + normal[1] * (s[None, :] + 1))
        step = np.where((inside >= 0) & (outside >= 0), inside - outside, -np.inf)
        best = np.argmax(step, axis=1)  # the first of the greatest, as the Mac's loop keeps it
        clear = step[np.arange(samples), best] >= 30
        found = at[clear] + normal[None, :] * s[best[clear], None]
        if len(found) < samples // 3:
            return None
        point, line = fit(found)
        off = np.abs((found[:, 0] - point[0]) * line[1] - (found[:, 1] - point[1]) * line[0])
        kept = found[off <= 2]
        if len(kept) >= samples // 3:
            point, line = fit(kept)
        if float(np.dot(line, direction)) < 0:  # the direction of the side as it was
            line = -line
        return point - normal * 1.5, line

    lines = []
    for k in range(4):
        a, b = corners[k], corners[(k + 1) % 4]
        lines.append(fit_edge(a, b) or (a, normalized(b - a)))
    refined = []
    for k in range(4):  # corner k is where the side ending at it meets the side starting at it
        (p1, d1), (p2, d2) = lines[(k + 3) % 4], lines[k]
        d = d1[0] * d2[1] - d1[1] * d2[0]
        if not abs(d) > 1e-6:
            return as_it_was
        t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / d
        refined.append(p1 + d1 * t)
    if any(math.hypot(old[0] - new[0], old[1] - new[1]) > reach * 1.5 for old, new in zip(corners, refined)):
        return as_it_was
    return [(float(p[0]), float(p[1])) for p in refined]


# MARK: - Straightening


def size_along(corners):
    """The width and the height of the page cut along `corners`: the mean lengths of its opposite sides."""
    tl, tr, br, bl = corners
    width = (math.dist(tl, tr) + math.dist(bl, br)) / 2
    height = (math.dist(tl, bl) + math.dist(tr, br)) / 2
    return max(1, int(emptymat._rounded(width))), max(1, int(emptymat._rounded(height)))


def straighten(photo, corners):
    """The page of `photo` (a Pillow image) inside `corners`, straightened: the four corners become those of an upright
    rectangle whose sides are the mean lengths of the outline's sides (FlatRectifier.rectify). An outline that is
    already an upright box on whole pixels is cut out as it is, without resampling. Otherwise each pixel of the page
    is taken between four of the photograph's (bilinear), as Core Image's perspective correction takes it on the Mac:
    with a sharper resampling (bicubic) the cleaning of the edges, which counts dark pixels line by line, stopped
    elsewhere than the Mac's (up to 16 px on 14 tilted pages; bilinear, the Mac's size to the pixel on 13)."""
    tl, tr, br, bl = corners
    upright = (tl[1] == tr[1] and bl[1] == br[1] and tl[0] == bl[0] and tr[0] == br[0]
               and tl[0] < tr[0] and tl[1] < bl[1])
    if upright and all(float(v).is_integer() for point in corners for v in point):
        return photo.crop((int(tl[0]), int(tl[1]), int(br[0]), int(br[1])))
    w, h = size_along(corners)
    # For each pixel (u, v) of the page, where it is on the photograph: x = (a u + b v + c) / (g u + h v + 1),
    # y = (d u + e v + f) / (g u + h v + 1), from the four corners.
    rows, values = [], []
    for (u, v), (x, y) in zip(((0, 0), (w, 0), (w, h), (0, h)), corners):
        rows.append([u, v, 1, 0, 0, 0, -u * x, -v * x])
        rows.append([0, 0, 0, u, v, 1, -u * y, -v * y])
        values += [x, y]
    try:
        coefficients = np.linalg.solve(np.array(rows, float), np.array(values, float))
    except np.linalg.LinAlgError:  # corners on one line: nothing to straighten
        return photo.copy()
    return photo.transform((w, h), Image.Transform.PERSPECTIVE, tuple(coefficients), Image.Resampling.BILINEAR)


# MARK: - Cleaning the edges (BorderTrim)


def _lower_median(values):
    """BorderTrim's median of a line: the level at which half of it is reached."""
    return float(np.sort(values, axis=None)[(values.size - 1) // 2])


def _keep_box(rgb, max_fraction=0.03):
    """BorderTrim.keepRect: the box (left, top, right, bottom) without the lines of mat at the edges. A line at an edge
    is mat when at least 60 % of it is darker than 40 % of the page's median (and than 90), or when its median is less
    than half that of the line four pixels further in; lines are taken off each edge up to the first that is not, plus
    one, never more than `max_fraction` of the size. A dark page is left alone."""
    h, w = rgb.shape[:2]
    if w < 16 or h < 16:
        return 0, 0, w, h
    c = rgb.astype(np.uint16)
    luma = ((c[..., 2] + 2 * c[..., 1] + c[..., 0]) >> 2).astype(np.uint8)
    samples = np.sort(luma[h // 4:3 * h // 4:max(1, h // 128), w // 4:3 * w // 4:max(1, w // 128)], axis=None)
    median = float(samples[samples.size // 2])
    if not median > 70:
        return 0, 0, w, h
    threshold = int(min(90, max(1, 0.4 * median)))

    def is_mat(line, inner):
        if np.count_nonzero(line < threshold) * 5 >= line.size * 3:
            return True
        m = _lower_median(line)
        return m < 90 and m < 0.5 * _lower_median(inner)

    def row_is_mat(y):
        return is_mat(luma[y], luma[min(h - 1, y + 4) if y < h // 2 else max(0, y - 4)])

    def column_is_mat(x):
        return is_mat(luma[:, x], luma[:, min(w - 1, x + 4) if x < w // 2 else max(0, x - 4)])

    def run(limit, mat, index):
        n = 0
        while n < limit and mat(index(n)):
            n += 1
        return min(limit, n + 1) if n > 0 else 0

    max_rows, max_columns = int(h * max_fraction), int(w * max_fraction)
    top = run(max_rows, row_is_mat, lambda n: n)
    bottom = run(max_rows, row_is_mat, lambda n: h - 1 - n)
    left = run(max_columns, column_is_mat, lambda n: n)
    right = run(max_columns, column_is_mat, lambda n: w - 1 - n)
    return left, top, w - right, h - bottom


def _clean_box(rgb, max_fraction=0.02):
    """BorderTrim.cleanRect for a single page: the box without any edge line in which more than 0.5 % of the pixels
    are mat-dark (under 90 and under 40 % of the page's median), never more than `max_fraction` of the size on each
    side. A page that is dark itself (median under 110) is left alone."""
    gray = grey(rgb)
    h, w = gray.shape
    samples = np.sort(gray[::max(1, h // 64), ::max(1, w // 64)], axis=None)
    median = int(samples[samples.size // 2])
    if median < 110:
        return 0, 0, w, h
    dark = gray < min(90, median * 4 // 10)
    dirty_rows = np.count_nonzero(dark, axis=1) / w > 0.005
    dirty_columns = np.count_nonzero(dark, axis=0) / h > 0.005

    def run(limit, dirty, index):
        k = 0
        while k < limit and dirty[index(k)]:
            k += 1
        return 0 if k == 0 else min(limit, k + 1)

    max_rows, max_columns = int(h * max_fraction), int(w * max_fraction)
    top = run(max_rows, dirty_rows, lambda k: k)
    bottom = run(max_rows, dirty_rows, lambda k: h - 1 - k)
    left = run(max_columns, dirty_columns, lambda k: k)
    right = run(max_columns, dirty_columns, lambda k: w - 1 - k)
    return left, top, w - right, h - bottom


def trim(page):
    """BorderTrim.trim: the page (a Pillow image) without the slivers of mat at its edges, in two passes: the lines
    that are mostly mat, then, more closely, any line with mat in it."""
    for box_of in (_keep_box, _clean_box):
        box = box_of(np.asarray(page))
        if box != (0, 0, page.width, page.height):
            page = page.crop(box)
    return page


# MARK: - The page


def quality(rgb):
    """Quality.sharpness and Quality.glare of a page (an RGB array): the variance of the Laplacian of its luma, at
    half size when it is 800 pixels wide or more, and the fraction of its pixels burnt out (every channel at 250 or
    more)."""
    g = grey(rgb, 2 if rgb.shape[1] >= 800 else 1).astype(np.int32)
    sharpness = 0.0
    if g.shape[0] >= 3 and g.shape[1] >= 3:
        laplacian = (g[1:-1, :-2] + g[1:-1, 2:] + g[:-2, 1:-1] + g[2:, 1:-1] - 4 * g[1:-1, 1:-1]).astype(np.float64)
        sharpness = float((laplacian * laplacian).mean() - laplacian.mean() ** 2)
    glare = float(np.count_nonzero((rgb >= 250).all(axis=2))) / (rgb.shape[0] * rgb.shape[1])
    return sharpness, glare


def page_of(photo, by_auto=False):
    """The page of a photograph (a Pillow RGB image) and what was seen in it (`Seen`, the corners in pixels of the
    photograph), as CapturePipeline.makePages makes a single page: straightened along the outline and its edges
    cleaned. With no outline the page is the photograph whole (the capture then says «page-not-found»), but for the
    empty mat photographed by Auto (`by_auto`), which gives no page: None."""
    seen = on_photo(np.asarray(photo))
    if seen.corners is None:
        return (None if seen.empty and by_auto else photo), seen
    return trim(straighten(photo, seen.corners)), seen
