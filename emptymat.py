"""The search for the paper on the scanner's mat, and whether the mat is empty: Copista for Mac's, ported line by line.
Needs only NumPy.

A port of PageLayoutDetector.findPaper and showsEmptyMat(inGray:) (in the Copista repository,
CopistaKit/Sources/CopistaKit/Detection/PageLayoutDetector.swift), with their options and nothing of its own: the
largest region the mat does not reach, its box with a ruler, the lamp's light and things standing out beyond its sides
taken off, its tilt and its outline as it lies, and how sharply its edge stands out. Given the same grey picture, it
gives the Mac's answer, to the pixel (checked on the pictures the Mac itself analysed). Asked in two ways, as on the
Mac:

- for the cut (CUT, the Mac's own options): the first region found, or the paper found above the lamp's light when
  that light is joined to it (clearOfTheLamp), whose corners a cover is straightened along and the live outline is
  drawn along (outline.py);
- whether there is a book on the mat at all (BOOK, the options showsEmptyMat sets): more sensitive, and a region whose
  edge is soft is the lamp's light, so the level is raised past it. shows_empty_mat() is asked of the live analysis
  frame, twice a second and on the frame about to be photographed, outside Auto's detector, which is only told the
  answer, and of every photograph before it is cut.

Nothing on the empty mat stands out with a sharp, box-shaped outline: the lamp's light on the mat has no edge, and
round things (glass weights holding the pages) have none along the sides of a box, so neither is a book; a black cover
in the lamp's light, a dark cover at a book's exposure, a booklet of 5 x 7 cm are. A picture whose edges are lighter
than mid-grey (a sheet filling it) is not the empty mat.
"""

import math
from collections import namedtuple

import numpy as np

# PageLayoutDetector.Options.
EMPTY_MAT_EDGE = 128.0  # the edges of the picture are the mat when their level is at most this
EMPTY_MAT_CONTRAST = 12.0  # anything this much lighter than the mat, with a sharp outline...
EMPTY_MAT_AREA = 0.01  # ...and covering this much of the picture, is a book
COVERAGE = 0.75  # fraction of a row or column of the box that must be paper
MINIMUM_EDGE_STEP = 12.0  # the paper's edge stands out from the mat by at least this, in grey levels
MINIMUM_EDGE_RATIO = 0.12  # ...and by this fraction of the level outside it, for a side moved to where it is sharpest
SNAP_AREA = 0.05  # the smallest box whose sides are moved to where they are sharpest
STRAIGHT_TILT = 1.5  # under this tilt, in degrees, a paper lies straight, and rows take the lamp's light off its ends
TURNED_TILT = 10.0  # a paper turned by this much or more, whose upright box loses half, is measured along its sides

# How the paper is searched for. minimum_contrast: between the mat and the lightest part of the picture, for anything
# to be looked for; minimum_area: the smallest paper, as a fraction of the picture; lightest_fraction: the part of the
# picture the paper's level is measured on; level_share: the search starts at the mat plus this share of the way to
# that level (at least 18 levels over the mat); raise_level: a region whose outline is soft is light on the mat, and
# the level is raised past it.
Search = namedtuple("Search", "minimum_contrast minimum_area lightest_fraction level_share raise_level")
CUT = Search(40.0, 0.03, 0.05, 0.15, False)  # Options(): where the paper is cut
BOOK = Search(EMPTY_MAT_CONTRAST, EMPTY_MAT_AREA, EMPTY_MAT_AREA / 2, 0.0, True)  # as showsEmptyMat sets them

# The paper found: its upright box (x0, y0, x1, y1, the last row and column included), how sharply its edge stands out,
# its tilt in degrees (clockwise on the picture; None when it could not be measured), and its four corners as it lies
# (top left, top right, bottom right, bottom left): the box's when it lies straight (under 0.2 degrees). And, for the
# cut: whether the lamp's light on the mat is joined to it (Paper.lampLight: rows of it at its ends, taken off or too
# many to take off, or sides too soft to tell), the region it was found in, as the mat left it, before anything was
# taken off it (Paper.region: a mask), what was kept of it (Paper.inside: a mask), and the first and the last of its
# rows that were kept (Paper.rows: without a ruler's, and without those _soft_ends took off for the lamp's light).
Paper = namedtuple("Paper", "box edge_step tilt corners lamp_light region inside rows", defaults=(False, None, None, None))


def otsu_threshold(gray):
    """PageLayoutDetector.otsuThreshold: the grey level that best separates the picture's histogram in two classes."""
    histogram = np.bincount(gray.ravel(), minlength=256)
    total = float(gray.size)
    sum_all = 0.0
    for i in range(256):
        sum_all += float(i) * float(histogram[i])
    sum_back = weight_back = 0.0
    best_variance, best = -1.0, 0
    for t in range(256):
        weight_back += float(histogram[t])
        if weight_back == 0:
            continue
        weight_fore = total - weight_back
        if weight_fore == 0:
            break
        sum_back += float(t) * float(histogram[t])
        mean_back, mean_fore = sum_back / weight_back, (sum_all - sum_back) / weight_fore
        between = weight_back * weight_fore * (mean_back - mean_fore) * (mean_back - mean_fore)
        if between > best_variance:
            best_variance, best = between, t
    return best


def _rounded(x):
    """Swift's rounded(): halves away from zero."""
    return math.copysign(math.floor(abs(x) + 0.5), x)


def _swift_max(items, increasing):
    """Swift's max(by:): the first of the greatest."""
    best = None
    for e in items:
        if best is None or increasing(best, e):
            best = e
    return best


def shows_empty_mat(gray):
    """True when nothing on the mat stands out as a book (`gray`: a 2-D uint8 array, the analysis frame)."""
    h, w = gray.shape
    if w < 16 or h < 16:
        return False
    if mat_level(gray) > EMPTY_MAT_EDGE:
        return False
    return find_paper(gray, BOOK) is None


def mat_level(gray):
    """The level of the mat: the median of a band 3 % wide along the four edges of the picture."""
    h, w = gray.shape
    band = max(1, min(w, h) * 3 // 100)
    edge = np.ones((h, w), bool)
    edge[band:h - band, band:w - band] = False
    border = np.sort(gray[edge])
    return float(border[border.size // 2])


def _mat_and_bright(gray, lightest=0.05):
    """The level of the mat and the level that the lightest part of the picture reaches."""
    everything = np.sort(gray, axis=None)
    index = min(everything.size - 1, int(everything.size * (1 - lightest) + 1e-6))
    return mat_level(gray), float(everything[index])


def find_paper(gray, search):
    """findPaper: the paper on `gray` (a 2-D uint8 array), as a Paper, or None.

    For the cut (CUT), the region found at the first level, or the paper found above the lamp's light
    (_clear_of_the_lamp). For the question whether there is a book (BOOK), from 18 levels over the mat, a region whose
    edge is soft is light on the mat, and the level is raised past it until the region left is too small."""
    h, w = gray.shape
    if w < 16 or h < 16:
        return None
    mat, bright = _mat_and_bright(gray, lightest=search.lightest_fraction)
    if bright - mat < search.minimum_contrast:
        return None
    level = min(250, mat + max(18, search.level_share * (bright - mat)))
    rise = max(8, 0.1 * (bright - mat))
    if not search.raise_level:
        if not level < bright:
            return None
        return _clear_of_the_lamp(_paper(gray, int(level), search), gray, level, rise, (mat + bright) / 2, search)
    while level < bright:
        found = _paper(gray, int(level), search)
        if found is None:
            return None
        if found.edge_step >= MINIMUM_EDGE_STEP:
            return found
        x0, y0, x1, y1 = found.box
        if (x1 - x0) * (y1 - y0) >= SNAP_AREA * (w * h) and found.edge_step > 0 and _snapped_sides(found.box, gray) >= 3:
            return found
        level += rise
    return None


def _clear_of_the_lamp(first, gray, level, rise, ceiling, search):
    """clearOfTheLamp. For the cut: `first`, the paper found at the first level, or the paper found above the lamp's
    light.

    The first level is the mat's, measured at the edges of the picture, plus a share of the way to the paper: low, so
    that a dark cover is paper. A lamp beside the scanner lights a band of the mat to about that very level, so the
    band joins the paper's region, and how much of it does changes with a single grey level. Whole rows take it off a
    paper lying straight (_soft_ends) and not a tilted one, whose outline kept a wedge of lit mat and whose tilt the
    band bent; and when the band runs along both ends of the paper's rows, or is more than half the rows, they take
    off nothing. Above the band, the region is the paper alone: when the lamp's light was found on the first region,
    or no paper could be made of it, the level is raised by `rise` at a time until a paper is found with sharp sides
    and no such light, under `ceiling`. That paper is the answer when it lies tilted (STRAIGHT_TILT), or when the first
    one is not the same paper (a corner more than 3 pixels from its own, in x or in y); a paper
    lying straight that the higher level confirms stays as the first level found it. What is found above must be part
    of the first region, must not have taken the light back (_takes_the_light_back), and what the higher level took
    off must be light, not paper (_only_light)."""
    if first is not None and not first.lamp_light:
        return first
    level += rise
    clear = None
    while clear is None and level < ceiling:
        found = _paper(gray, int(level), search)
        if found is None:
            break
        if found.lamp_light or (first is not None and _takes_the_light_back(found, first, gray, ceiling)):
            level += rise
        else:
            clear = found
    if clear is None:
        return first
    if first is None:
        return clear
    # Part of the first region: its middle lies in it.
    x0, y0, x1, y1 = clear.box
    if not first.region[(y0 + y1) // 2, (x0 + x1) // 2]:
        return first
    straight = max(abs(first.tilt or 0.0), abs(clear.tilt or 0.0)) < STRAIGHT_TILT
    same = all(abs(a[0] - b[0]) <= 3 and abs(a[1] - b[1]) <= 3 for a, b in zip(first.corners, clear.corners))
    if straight and same:
        return first
    return clear if _only_light(clear, first, gray) else first


def _takes_the_light_back(found, first, gray, dim):
    """takesTheLightBack: whether `found`, a paper found at a higher level, still has rows of the lamp's light that
    _soft_ends took off `first`. At a higher level the band's rows can be sharp enough at their ends to stay (above a
    dark cover, whose own sides stand out by little, _soft_ends calls soft only what steps by less than
    MINIMUM_EDGE_STEP, and nearer its middle the band steps by more): the band was back in the outline, to the top of
    the picture. The rows the first paper lost that are its own (the tip of a tilted paper's corner goes with the
    band's rows) are paper from end to end at the higher level; the band's are nearer the mat than the paper (`dim`:
    half way between them, as in _soft_ends). Three such rows: the light is still there."""
    top, bottom = first.rows
    rows = 0
    for y in range(found.rows[0], found.rows[1] + 1):
        if top <= y <= bottom:
            continue
        xs = np.nonzero(found.inside[y])[0]
        if xs.size and int(gray[y, xs[0]:xs[-1] + 1].sum(dtype=np.int64)) / (int(xs[-1]) - int(xs[0]) + 1) < dim:
            rows += 1
    return rows >= 3


def _only_light(clear, first, gray):
    """onlyLight(beyond:of:in:options:): whether what the region of `first` has beyond the paper `clear`, found in it at
    a higher level, is the lamp's light on the mat and not paper: beyond no side of `clear` is there a straight edge
    parallel to it. The lamp's light fades into the mat; a paper's edge is a step, however dark the paper (the darker
    half of a cover, a page of a book split at its fold), and it runs parallel to the side of what is left of it. Out
    from each side of `clear` along its normal, pixel by pixel while at least half the side's points are still in the
    region of `first` (as the mat left it): from 5 pixels out, the median over those points of the level there minus
    the level 5 pixels further out. A median of MINIMUM_EDGE_STEP at any distance is an edge of the paper beyond that
    side. (The median along the side, because the mat has a grain.)"""
    h, w = gray.shape
    own = first.region
    g = gray.astype(np.int32)
    p = clear.corners
    cx, cy = sum(q[0] for q in p) / 4, sum(q[1] for q in p) / 4

    def pixel(x, y):
        """The pixel each point falls on (halves away from zero, as Swift rounds), and whether it is in the picture."""
        ix = (np.sign(x) * np.floor(np.abs(x) + 0.5)).astype(np.int64)
        iy = (np.sign(y) * np.floor(np.abs(y) + 0.5)).astype(np.int64)
        return ix, iy, (ix >= 0) & (iy >= 0) & (ix < w) & (iy < h)

    for i in range(4):
        a, b = p[i], p[(i + 1) % 4]
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length < 4:
            continue
        nx, ny = -(b[1] - a[1]) / length, (b[0] - a[0]) / length  # the normal, pointing away from the paper's centre
        if nx * ((a[0] + b[0]) / 2 - cx) + ny * ((a[1] + b[1]) / 2 - cy) < 0:
            nx, ny = -nx, -ny
        n = int(length)
        t = np.arange(n // 10, max(n // 10 + 1, n - n // 10)) / n
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        going = np.ones(x.shape, bool)
        d = 1.0
        while True:
            ix, iy, ok = pixel(x + nx * d, y + ny * d)
            here = going & ok
            here[here] = own[iy[here], ix[here]]
            going = here
            if 2 * np.count_nonzero(going) < x.size:
                break
            if d >= 5:
                ox, oy, further = pixel(x + nx * (d + 5), y + ny * (d + 5))
                measured = going & further
                if 2 * np.count_nonzero(measured) >= x.size:
                    steps = np.sort(g[iy[measured], ix[measured]] - g[oy[measured], ox[measured]])
                    if steps[steps.size // 2] >= MINIMUM_EDGE_STEP:
                        return False
            d += 1
    return True


# MARK: - Regions


def _components(mask):
    """The 4-connected regions of `mask`: each pixel's region (0 outside it), numbered in the order of their first
    pixel, row by row, and each region's size.

    By runs: each row's stretches of the mask, joined to the stretches they touch in the row above; a region is the
    runs joined, named after its first one. (Copista for Mac fills each region from its first pixel; the regions, their
    order and their sizes are the same.)"""
    h, w = mask.shape
    padded = np.zeros((h, w + 2), np.int8)
    padded[:, 1:-1] = mask
    d = np.diff(padded, axis=1)
    ys, xs = np.nonzero(d == 1)
    _, xe = np.nonzero(d == -1)  # one past each run, in the same order
    n = len(ys)
    if n == 0:
        return np.zeros((h, w), np.int32), {}
    # Each run and the runs of the row above that it touches: those that end after it begins and begin before it ends,
    # one after the other.
    stride = w + 2
    begins, ends = ys * stride + xs, ys * stride + xe
    above = (ys - 1) * stride
    lo = np.searchsorted(ends, above + xs, side="right")
    hi = np.searchsorted(begins, above + xe, side="left")
    touching = np.maximum(hi - lo, 0)
    run = np.repeat(np.arange(n), touching)
    other = np.repeat(lo, touching) + (np.arange(touching.sum()) - np.repeat(np.cumsum(touching) - touching, touching))
    # Each run is named after a run it is joined to, further up, and in the end after the first run of its region:
    # where two runs that are joined have different names, the later name is given the earlier one, and the names
    # are followed up to their first, until no two joined runs differ.
    name = np.arange(n)
    while True:
        a, b = name[run], name[other]
        differ = a != b
        if not differ.any():
            break
        np.minimum.at(name, np.maximum(a[differ], b[differ]), np.minimum(a[differ], b[differ]))
        while True:
            further = name[name]
            if np.array_equal(further, name):
                break
            name = further
    roots, number = np.unique(name, return_inverse=True)  # in the order of each region's first run
    number = number + 1
    marks = np.zeros((h, w + 1), np.int32)
    marks[ys, xs] = number  # a run's start and the end of the one before it are never the same pixel
    marks[ys, xe] = -number
    labels = np.cumsum(marks, axis=1, dtype=np.int32)[:, :w]
    sizes = np.bincount(number, weights=xe - xs)
    return labels, {k: int(sizes[k]) for k in range(1, len(roots) + 1)}


def _regions(gray, level):
    """Everything the mat cannot reach from the edges of the picture (over what is at or below `level`), in regions."""
    dark = gray <= level
    dark_labels, _ = _components(dark)
    edges = np.concatenate([dark_labels[0], dark_labels[-1], dark_labels[:, 0], dark_labels[:, -1]])
    touching = np.unique(edges[edges > 0])
    reached = np.isin(dark_labels, touching) & dark
    return _components(~reached)


def _paper(gray, level, search):
    """The paper the mat surrounds at `level`: the largest region the mat does not reach. For the cut, when that
    region's edge is soft and a smaller one's is sharp, the smaller one (a booklet lying beside the lamp's light, which
    is larger and soft); when no region is sharp, the largest. The question whether there is a book looks at the
    largest only. Returns a Paper or None."""
    h, w = gray.shape
    labels, sizes = _regions(gray, level)
    candidates = sorted(((k, s) for k, s in sizes.items() if s / (w * h) > search.minimum_area),
                        key=lambda c: (-c[1], c[0]))
    if not candidates:
        return None
    first = _paper_of(labels == candidates[0][0], gray)
    if first is None or search.raise_level or first.edge_step >= MINIMUM_EDGE_STEP:
        return first
    for k, _ in candidates[1:]:
        sharp = _paper_of(labels == k, gray)
        if sharp is not None and sharp.edge_step >= MINIMUM_EDGE_STEP:
            return sharp
    return first


def _paper_of(own, gray):
    """The paper of one region (`own`, a mask), as a Paper: its box, how sharply its edge stands out, its tilt and its
    corners as it lies. None when what is left of it is too small."""
    h, w = gray.shape
    region = own
    own = own.copy()
    rows_any = np.nonzero(own.any(axis=1))[0]
    cols_any = np.nonzero(own.any(axis=0))[0]
    wx0, wx1, wy0, wy1 = int(cols_any[0]), int(cols_any[-1]), int(rows_any[0]), int(rows_any[-1])
    x0, x1, y0, y1 = wx0, wx1, wy0, wy1
    paper_rows = (wy0, wy1)
    first, last = [], []
    for y in range(wy0, wy1 + 1):
        xs = np.nonzero(own[y, wx0:wx1 + 1])[0]
        first.append(int(xs[0]) + wx0 if xs.size else -1)
        last.append(int(xs[-1]) + wx0 if xs.size else -1)

    def part(values, rows):
        return values[rows[0] - wy0:rows[1] - wy0 + 1]

    ruler_top, ruler_bottom = _ruler_bands(first, last)
    if ruler_top > 0 or ruler_bottom > 0:
        rows = (wy0 + ruler_top, wy1 - ruler_bottom)
        x0, x1 = min(part(first, rows)), max(part(last, rows))
        y0, y1 = rows
        paper_rows = rows
    soft_top, soft_bottom, lamp_light = _soft_ends(part(first, paper_rows), part(last, paper_rows), paper_rows[0], gray)
    if soft_top > 0 or soft_bottom > 0:
        rows = (paper_rows[0] + soft_top, paper_rows[1] - soft_bottom)
        for y in range(paper_rows[0], paper_rows[1] + 1):
            if not rows[0] <= y <= rows[1]:
                own[y, wx0:wx1 + 1] = False
        kept_first = [x for x in part(first, rows) if x >= 0]
        kept_last = part(last, rows)
        x0 = min(kept_first) if kept_first else x0
        x1 = max(kept_last) if kept_last else x1
        y0, y1 = rows
        paper_rows = rows
    out = _standing_out(part(first, paper_rows), part(last, paper_rows))
    uncut = own.copy() if out is not None else None
    if out is not None:
        x0, x1, y0, y1 = w, -1, h, -1
        xs = np.arange(wx0, wx1 + 1)
        for y in range(paper_rows[0], paper_rows[1] + 1):
            k = y - paper_rows[0]
            a, b = int(out.left.at(k) - out.reach), int(out.right.at(k) + out.reach)
            row = own[y, wx0:wx1 + 1]
            row[(xs < a) | (xs > b)] = False
            if row.any():
                kept = xs[row]
                x0, x1, y0, y1 = min(x0, int(kept[0])), max(x1, int(kept[-1])), min(y0, y), max(y1, y)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None

    def row_cover(y):
        return np.count_nonzero(own[y, x0:x1 + 1]) / (x1 - x0 + 1)

    def column_cover(x):
        return np.count_nonzero(own[y0:y1 + 1, x]) / (y1 - y0 + 1)

    untrimmed = (x0, x1, y0, y1)
    while y0 < y1 and row_cover(y0) < COVERAGE:
        y0 += 1
    while y1 > y0 and row_cover(y1) < COVERAGE:
        y1 -= 1
    while x0 < x1 and column_cover(x0) < COVERAGE:
        x0 += 1
    while x1 > x0 and column_cover(x1) < COVERAGE:
        x1 -= 1
    # A paper turned far from straight covers no row of its upright box to three quarters: its box lost every row, or
    # kept a strip (no paper, and so «the empty mat» for a cover lying at 20 degrees, or a strip taken for an open
    # book). When more than half the box goes that way and the sides say the paper is turned, it is measured along its
    # own sides instead: the box as it was, the tilt of the sides, and below the outline along them.
    turned = None
    if 2 * (x1 - x0) < untrimmed[1] - untrimmed[0] or 2 * (y1 - y0) < untrimmed[3] - untrimmed[2]:
        along = _tilt_along_the_sides(part(first, paper_rows), part(last, paper_rows))
        if along is not None and abs(along) >= TURNED_TILT:
            turned = along
            x0, x1, y0, y1 = untrimmed
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None

    # The tilt, from the two sides of the book, in the middle of the paper's rows.
    left, right = [], []
    skip = (y1 - y0) // 10
    for y in range(y0 + skip, max(y0 + skip, y1 - skip) + 1) if turned is None else ():
        xs = np.nonzero(own[y])[0]
        if not xs.size:
            continue
        f, l = int(xs[0]), int(xs[-1])
        k = y - paper_rows[0]
        if out is None or out.follows_left(k, f):
            left.append((f, y))
        if out is None or out.follows_right(k, l):
            right.append((l, y))
    tilt = turned if turned is not None else _side_angle(left, right)
    corners = [(float(x0), float(y0)), (float(x1), float(y0)), (float(x1), float(y1)), (float(x0), float(y1))]
    if tilt is not None and abs(tilt) >= 0.2:
        centre = (x0 + (x1 - x0) / 2, y0 + (y1 - y0) / 2)

        def box(mask):
            sub = mask[wy0:wy1 + 1, wx0:wx1 + 1]
            py, px = np.nonzero(sub)
            return _turned_box(px + wx0, py + wy0, tilt, centre)

        outline = box(own)
        if uncut is not None and outline is not None:
            whole = box(uncut)
            if whole is not None and _area(whole) < _area(outline):
                outline = whole
        if outline is not None:
            corners = outline
        if turned is not None:
            # Its box: the upright one around the outline, inside the picture.
            if outline is None:
                return None
            xs, ys = [c[0] for c in outline], [c[1] for c in outline]
            x0, x1 = max(0, int(math.floor(min(xs)))), min(w - 1, int(math.ceil(max(xs))))
            y0, y1 = max(0, int(math.floor(min(ys)))), min(h - 1, int(math.ceil(max(ys))))
            corners = outline
    return Paper((x0, y0, x1, y1), _edge_step(corners, gray), tilt, corners, lamp_light, region, own, paper_rows)


def _area(q):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, q[1:] + q[:1]))) / 2


# MARK: - Edges


def _side_steps(corners, gray):
    """Along each side but a tenth at each end, the level 1 % of the picture's width inside the side minus the level
    as far outside it."""
    h, w = gray.shape
    k = max(2.0, _rounded(w * 0.01))
    cx = sum(p[0] for p in corners) / 4
    cy = sum(p[1] for p in corners) / 4
    sides = []
    for i in range(4):
        steps = []
        sides.append(steps)
        a, b = corners[i], corners[(i + 1) % 4]
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length < 4:
            continue
        nx, ny = -(b[1] - a[1]) / length, (b[0] - a[0]) / length
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if nx * (mx - cx) + ny * (my - cy) < 0:
            nx, ny = -nx, -ny
        n = int(length)
        for j in range(n // 10, max(n // 10 + 1, n - n // 10)):
            t = j / n
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            ix, iy = int(_rounded(x - nx * k)), int(_rounded(y - ny * k))
            ox, oy = int(_rounded(x + nx * k)), int(_rounded(y + ny * k))
            if not (0 <= ix < w and 0 <= iy < h and 0 <= ox < w and 0 <= oy < h):
                continue
            steps.append(float(gray[iy, ix]) - float(gray[oy, ox]))
    return sides


def _edge_step(corners, gray):
    """How sharply the paper outlined by `corners` stands out: the median of the steps along its four sides."""
    steps = sorted(s for side in _side_steps(corners, gray) for s in side)
    return steps[len(steps) // 2] if steps else 0.0


def _snapped_sides(box, gray):
    """snappedSides: how many sides of `box` (top, right, bottom, left) stand out sharply once each is moved in or out,
    up to 30 % of the box across it, to where its step is highest: the median, along the side but a tenth at each end,
    of the level 1 % of the picture's width inside minus the level as far outside, at least MINIMUM_EDGE_STEP and
    MINIMUM_EDGE_RATIO of the level outside. A side with too few points inside the picture does not count."""
    h, w = gray.shape
    k = max(2, int(_rounded(w * 0.01)))
    x0, y0, x1, y1 = box
    if x1 - x0 < 8 or y1 - y0 < 8:
        return 0
    g = gray.astype(np.float64)
    sharp = 0
    for at, inward, lo, hi, upright, across in ((y0, 1, x0, x1, False, y1 - y0), (x1, -1, y0, y1, True, x1 - x0),
                                                (y1, -1, x0, x1, False, y1 - y0), (x0, 1, y0, y1, True, x1 - x0)):
        reach = max(3, int(0.3 * across))
        n = hi - lo + 1
        a0, a1 = lo + n // 10, hi - n // 10
        if a1 <= a0:
            continue
        # Along the side, every place it may be moved to at once: a point is inside the picture or not with its
        # place alone (the side runs inside the picture), so a place has all its points or none.
        if a1 - a0 + 1 <= n // 2:
            continue
        places = at + np.arange(-reach, reach + 1)
        inner, outer = places + inward * k, places - inward * k
        size = w if upright else h
        places_ok = (inner >= 0) & (inner < size) & (outer >= 0) & (outer < size)
        if not places_ok.any():
            continue
        inner, outer = inner[places_ok], outer[places_ok]
        along = g[a0:a1 + 1] if upright else g[:, a0:a1 + 1].T  # points along the side x across it
        outside = along[:, outer]
        steps = np.sort(along[:, inner] - outside, axis=0)
        outside = np.sort(outside, axis=0)
        step, out = steps[steps.shape[0] // 2], outside[outside.shape[0] // 2]
        if np.any((step >= MINIMUM_EDGE_STEP) & (step >= MINIMUM_EDGE_RATIO * np.maximum(1.0, out))):
            sharp += 1
    return sharp


# MARK: - What is not paper


def _soft_ends(first, last, y0, gray):
    """How many rows at the top and at the bottom of a region are the lamp's light on the mat, not paper; and whether
    the lamp's light is on the region, as far as rows can tell: rows of it at its ends, whether they were taken off
    or were more than half the rows, or sides too soft to be a paper's."""
    n = len(first)
    if n < 20 or len(last) != n:
        return 0, 0, False
    h, w = gray.shape
    k = max(2, int(_rounded(w * 0.01)))
    outside = [math.nan] * n
    level = [math.nan] * n

    def step(i):
        a, b, y = first[i], last[i], y0 + i
        if not (a >= 0 and b >= a and 0 <= y < h):
            return None
        level[i] = int(gray[y, a:b + 1].sum(dtype=np.int64)) / (b - a + 1)
        middle = (a + b) // 2
        sharpest = None
        if a - k >= 0:
            sharpest = float(gray[y, min(a + k, middle)]) - float(gray[y, a - k])
            outside[i] = float(gray[y, a - k])
        if b + k < w:
            s = float(gray[y, max(b - k, middle)]) - float(gray[y, b + k])
            sharpest = max(-math.inf if sharpest is None else sharpest, s)
            outside[i] = float(gray[y, b + k]) if math.isnan(outside[i]) else min(outside[i], float(gray[y, b + k]))
        return sharpest

    steps = [step(i) for i in range(n)]
    rows = range(n // 4, n - n // 4)

    def median(values):
        v = sorted(x for x in values if not math.isnan(x))
        return v[len(v) // 2] if v else None

    sides = median([math.nan if steps[i] is None else steps[i] for i in rows])
    paper = median([level[i] for i in rows])
    mat = median([outside[i] for i in rows])
    if sides is None:
        return 0, 0, False
    if sides < 3 * MINIMUM_EDGE_STEP or paper is None or mat is None:
        return 0, 0, True
    limit, dim = max(MINIMUM_EDGE_STEP, 0.25 * sides), (mat + paper) / 2

    def soft(i):
        return steps[i] is not None and steps[i] < limit and level[i] < dim

    least = max(3, n // 50)

    def run(order):
        j = 0
        while j < len(order):
            if not soft(order[j]) and (j + 1 == len(order) or not soft(order[j + 1])):
                break
            if steps[order[j]] is None:
                break
            j += 1
        return j if j >= least else 0

    top, bottom = run(list(range(n))), run(list(range(n - 1, -1, -1)))
    return (top, bottom, top > 0 or bottom > 0) if top + bottom <= n // 2 else (0, 0, True)


def _ruler_bands(first, last):
    """How many rows at the top and at the bottom of a region are a ruler laid against the paper (the Mac's
    rulerBands). The paper's sides are the least squares over the middle half of the rows. When a band is found that
    way and something stands out beyond the sides (glass weights on the page edges, `_standing_out`), the bands are
    found again on the straight lines most rows follow, which the glasses do not pull out, and the smaller is kept: a
    book's own rows are given back, and nothing is taken that was not (c0032 of «Cultura do Tomateiro», an
    open book under two glasses, lost its top 42 rows as a ruler)."""
    n = len(first)
    if n < 20 or len(last) != n:
        return 0, 0

    def line(values):
        rows = range(n // 4, n - n // 4)
        m = float(len(rows))
        my = float(sum(rows)) / m
        mx = 0.0
        for i in rows:
            mx += float(values[i])
        mx /= m
        num = den = 0.0
        for i in rows:
            num += (i - my) * (values[i] - mx)
            den += (i - my) * (i - my)
        slope = num / den if den > 0 else 0.0
        return lambda r: mx + slope * (r - my)

    def bands(left, right):
        width = right(n // 2) - left(n // 2)
        if not width > 8:
            return 0, 0
        tolerance = max(2.0, 0.02 * width)

        def band(rows):
            def off(i):
                return abs(first[i] - left(i)) > 2 * tolerance and abs(last[i] - right(i)) > 2 * tolerance

            run = max(3, n // 50)
            count = along = 0
            for k, i in enumerate(rows):
                along = 0 if off(i) else along + 1
                if along == run:
                    count = k + 1 - run
                    break
            if count < max(2, n // 50) or count > n // 5:
                return 0
            in_band = rows[:count]
            if sum(1 for i in in_band if off(i)) * 5 < count * 4:
                return 0

            def straight(values, side):
                offsets = sorted(values[i] - side(i) for i in in_band)
                cut = len(offsets) // 10
                return offsets[len(offsets) - 1 - cut] - offsets[cut] <= tolerance

            return count if straight(first, left) or straight(last, right) else 0

        return band(list(range(n))), band(list(range(n - 1, -1, -1)))

    top, bottom = bands(line(first), line(last))
    if top == 0 and bottom == 0:
        return 0, 0
    # _standing_out takes a negative start for a row with no pixel, and a turned region's ends (_turned_box, which
    # gives no empty row) are centred on the paper, negative on its left: they are shifted to start at 0 first.
    shift = min(0, min(first))
    out = _standing_out([x - shift for x in first], [x - shift for x in last])
    if out is None:
        return top, bottom
    along_top, along_bottom = bands(lambda r: out.left.at(r) + shift, lambda r: out.right.at(r) + shift)
    return min(top, along_top), min(bottom, along_bottom)


class _SideLine:
    def __init__(self, x, slope, mid):
        self.x, self.slope, self.mid = x, slope, mid

    def at(self, k):
        return self.x + self.slope * (k - self.mid)


class _StandingOut:
    def __init__(self, left, right, reach, near):
        self.left, self.right, self.reach, self.near = left, right, reach, near

    def follows_left(self, k, x):
        return abs(x - self.left.at(k)) <= self.near

    def follows_right(self, k, x):
        return abs(x - self.right.at(k)) <= self.near


def _standing_out(first, last):
    """Whether something (a glass weight, a hand) lies against the paper's sides; None when nothing does."""
    n = len(first)
    if n < 20 or len(last) != n:
        return None
    middle = [i for i in range(n // 10, n - n // 10) if first[i] >= 0]
    if len(middle) < 10:
        return None
    widths = sorted(last[i] - first[i] for i in middle)
    width = float(widths[len(widths) // 2])
    if not width > 16:
        return None
    rows = [i for i in middle if last[i] - first[i] >= 0.5 * width]
    if len(rows) < 10:
        return None
    band = max(2.0, 0.005 * width)
    reach = max(3.0, 0.03 * width)
    left = _dominant_line(first, rows, band, band, 1, reach, 0.5 * width)
    right = _dominant_line(last, rows, band, band, -1, reach, 0.5 * width)
    if left is None or right is None:
        return None
    on_the_left = sum(1 for k in range(n) if first[k] >= 0 and first[k] < left.at(k) - reach)
    on_the_right = sum(1 for k in range(n) if first[k] >= 0 and last[k] > right.at(k) + reach)
    least = max(2, n // 50)
    if on_the_left < least and on_the_right < least:
        return None
    return _StandingOut(left, right, reach, band)


_STEPS = range(-90, 91)  # the slopes tried: up to 45 degrees either way, by half degrees
_SLOPES = np.array([math.tan(step * 0.5 * math.pi / 180) for step in _STEPS])


def _dominant_line(values, rows, band, near, inward, apart, within):
    """The straight line that most of `values` follow over `rows`: the slope (up to 45 degrees either way, by half
    degrees) and the place with the most rows within `band`, then fitted by least squares on the rows `near` it."""
    if len(rows) < 10:
        return None
    mid = float(rows[len(rows) // 2])
    v = np.array([float(values[k]) for k in rows])
    r = np.array([float(k) for k in rows]) - mid
    m = len(rows)
    index = np.arange(m)
    # Every slope at once, a row of `places` for each: the same sums as one slope at a time.
    places = np.sort(v[None, :] - _SLOPES[:, None] * r[None, :], axis=1)
    # For each b, the first a with places[b] - places[a] <= band (the window sliding along them), found by bisection
    # and then settled on that very test.
    first = np.empty(places.shape, np.int64)
    for i in range(len(_STEPS)):
        first[i] = np.searchsorted(places[i], places[i] - band, side="left")
    first = np.minimum(first, index[None, :])
    while True:
        late = (first > 0) & (places - np.take_along_axis(places, np.maximum(first - 1, 0), axis=1) <= band)
        early = places - np.take_along_axis(places, first, axis=1) > band
        if not (late.any() or early.any()):
            break
        first = first - late + early
    counts = index[None, :] - first + 1
    centres = (np.take_along_axis(places, first, axis=1) + places) / 2
    tops = counts.max(axis=1)
    at_top = np.argmax(counts == tops[:, None], axis=1)
    best = (0, 0, 0.0)
    lines = []
    if inward != 0:
        eligible = counts * 4 >= m
        innermost = np.argmax(np.where(eligible, inward * centres, -np.inf), axis=1)  # the first of the innermost
        any_eligible = eligible.any(axis=1)
    for i, step in enumerate(_STEPS):
        top = int(tops[i])
        if top > best[0] or (top == best[0] and abs(step) < abs(best[1])):
            best = (top, step, float(centres[i, at_top[i]]))
        if inward != 0 and any_eligible[i]:
            lines.append((int(counts[i, innermost[i]]), step, float(centres[i, innermost[i]])))
    inside = [ln for ln in lines if apart < inward * (ln[2] - best[2]) <= within]
    if inward != 0 and inside:
        best = _swift_max(inside, lambda p, q: inward * p[2] < inward * q[2]
                          or (inward * p[2] == inward * q[2] and p[0] < q[0]))
    if best[0] <= 0:
        return None
    t = math.tan(best[1] * 0.5 * math.pi / 180)
    following = [k for k in rows if abs(values[k] - (best[2] + t * (k - mid))) <= near]
    if len(following) < 5:
        return _SideLine(best[2], t, mid)
    mm = float(len(following))
    mk = mx = 0.0
    for k in following:
        mk += float(k)
    mk /= mm
    for k in following:
        mx += float(values[k])
    mx /= mm
    num = den = 0.0
    for k in following:
        num += (k - mk) * (values[k] - mx)
        den += (k - mk) * (k - mk)
    slope = num / den if den > 0 else t
    return _SideLine(mx + slope * (mid - mk), slope, mid)


# MARK: - Tilt


def _side_angle(*sides):
    """The tilt of a book from its two sides, in degrees, clockwise on the picture; None past 45 degrees."""
    slopes = []
    for side in sides:
        if len(side) < 8:
            continue
        n = float(len(side))
        my = mx = 0.0
        for x, y in side:
            my += y
        my /= n
        for x, y in side:
            mx += x
        mx /= n
        num = den = 0.0
        for x, y in side:
            num += (y - my) * (x - mx)
            den += (y - my) * (y - my)
        if den > 0:
            slopes.append(num / den)
    if not slopes:
        return None
    total = 0.0
    for s in slopes:
        total += s
    degrees = -math.atan(total / len(slopes)) * 180 / math.pi
    if abs(degrees) > 45:
        return None
    return _rounded(degrees * 10) / 10


def _tilt_along_the_sides(first, last):
    """tiltAlongTheSides: the tilt of a paper turned far from straight, in degrees, clockwise on the picture, from where
    each row of its region begins and ends: that of the straight line most rows' ends follow (_dominant_line, over the
    rows _standing_out measures the sides on), on the side that more rows follow. The least squares of _side_angle
    take every row for a side, and on a paper turned by 20 degrees a fifth of the rows end on its top or its bottom
    edge; and the lamp's light running down one side gives that side a line of its own, which fewer rows follow."""
    n = len(first)
    if n < 20 or len(last) != n:
        return None
    middle = [i for i in range(n // 10, n - n // 10) if first[i] >= 0]
    if len(middle) < 10:
        return None
    widths = sorted(last[i] - first[i] for i in middle)
    width = float(widths[len(widths) // 2])
    if not width > 16:
        return None
    rows = [i for i in middle if last[i] - first[i] >= 0.5 * width]
    band = max(2.0, 0.005 * width)
    left = _dominant_line(first, rows, band, band, 0, math.inf, math.inf)
    right = _dominant_line(last, rows, band, band, 0, math.inf, math.inf)
    if left is None or right is None:
        return None

    def following(values, line):
        return sum(1 for k in rows if abs(values[k] - line.at(k)) <= band)

    side = left if following(first, left) > following(last, right) else right
    degrees = -math.atan(side.slope) * 180 / math.pi
    if abs(degrees) > 45:
        return None
    return _rounded(degrees * 10) / 10


def _turned_box(px, py, degrees, centre, coverage=COVERAGE):
    """The box of a tilted region along its own sides, its corners in the picture's coordinates; None if too small."""
    if px.size == 0:
        return None
    a = degrees * math.pi / 180
    c, s = math.cos(a), math.sin(a)
    dx, dy = px.astype(np.float64) - centre[0], py.astype(np.float64) - centre[1]

    def rounded(x):
        return (np.sign(x) * np.floor(np.abs(x) + 0.5)).astype(np.int64)

    u, v = rounded(dx * c + dy * s), rounded(-dx * s + dy * c)
    u0, u1, v0, v1 = int(u.min()), int(u.max()), int(v.min()), int(v.max())
    rows = np.bincount(v - v0, minlength=v1 - v0 + 1)
    starts = np.full(rows.size, np.iinfo(np.int64).max)
    ends = np.full(rows.size, np.iinfo(np.int64).min)
    np.minimum.at(starts, v - v0, u)
    np.maximum.at(ends, v - v0, u)
    full_row = float(np.sort(rows)[rows.size // 2])
    if (rows == 0).any():
        ruler = (0, 0)
    else:
        ruler = _ruler_bands([int(x) for x in starts], [int(x) for x in ends])
    top, bottom = ruler[0], rows.size - 1 - ruler[1]
    while top < bottom and rows[top] < coverage * full_row:
        top += 1
    while bottom > top and rows[bottom] < coverage * full_row:
        bottom -= 1
    keep = (v - v0 >= top) & (v - v0 <= bottom)
    columns = np.bincount(u[keep] - u0, minlength=u1 - u0 + 1)
    full_column = float(np.sort(columns)[columns.size // 2])
    first, last = 0, columns.size - 1
    while first < last and columns[first] < coverage * full_column:
        first += 1
    while last > first and columns[last] < coverage * full_column:
        last -= 1
    if last - first < 8 or bottom - top < 8:
        return None

    def back(uu, vv):
        fu, fv = float(uu + u0), float(vv + v0)
        return centre[0] + fu * c - fv * s, centre[1] + fu * s + fv * c

    return [back(first, top), back(last, top), back(last, bottom), back(first, bottom)]
