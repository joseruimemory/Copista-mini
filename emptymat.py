"""Whether the scanner's mat is empty: Copista for Mac's test, ported. Needs only NumPy.

A port of PageLayoutDetector.showsEmptyMat(inGray:) (in the Copista repository,
CopistaKit/Sources/CopistaKit/Detection/PageLayoutDetector.swift), with its options, and of the parts of the search for
the paper that it reaches: findPaper with the level raised past soft regions, the largest region the mat does not
reach, its box with a ruler, the lamp's light and things standing out beyond its sides taken off, its tilt and its
outline, and how sharply its edge stands out. As on the Mac, it is asked of the live analysis frame
(autocapture.sample), twice a second and on the frame about to be photographed, outside Auto's detector, which is only
told the answer.

Nothing on the mat stands out with a sharp, box-shaped outline: the lamp's light on the mat has no edge, and round
things (glass weights holding the pages) have none along the sides of a box, so neither is a book; a black cover in the
lamp's light, a dark cover at a book's exposure, a booklet of 5 x 7 cm are. A picture whose edges are lighter than
mid-grey (a sheet filling it) is not the empty mat.
"""

import math

import numpy as np

# PageLayoutDetector.Options, as showsEmptyMat sets them for its search.
EMPTY_MAT_EDGE = 128.0  # the edges of the picture are the mat when their level is at most this
EMPTY_MAT_CONTRAST = 12.0  # anything this much lighter than the mat, with a sharp outline...
EMPTY_MAT_AREA = 0.01  # ...and covering this much of the picture, is a book
COVERAGE = 0.75  # fraction of a row or column of the box that must be paper
MINIMUM_EDGE_STEP = 12.0  # the paper's edge stands out from the mat by at least this, in grey levels
MINIMUM_EDGE_RATIO = 0.12  # ...and by this fraction of the level outside it, for a side moved to where it is sharpest
SNAP_AREA = 0.05  # the smallest box whose sides are moved to where they are sharpest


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
    if _mat_and_bright(gray)[0] > EMPTY_MAT_EDGE:
        return False
    return _find_paper(gray) is None


def _mat_and_bright(gray, lightest=0.05):
    """The level of the mat, the median of a band 3 % wide along the four edges, and the level that the lightest
    part of the picture reaches."""
    h, w = gray.shape
    band = max(1, min(w, h) * 3 // 100)
    edge = np.ones((h, w), bool)
    edge[band:h - band, band:w - band] = False
    border = np.sort(gray[edge])
    everything = np.sort(gray, axis=None)
    index = min(everything.size - 1, int(everything.size * (1 - lightest) + 1e-6))
    return float(border[border.size // 2]), float(everything[index])


def _find_paper(gray):
    """findPaper, as showsEmptyMat asks it: from 18 levels over the mat, a region whose edge is soft is light on the
    mat, and the level is raised past it until the region left is too small. None: no paper."""
    h, w = gray.shape
    mat, bright = _mat_and_bright(gray, lightest=EMPTY_MAT_AREA / 2)
    if bright - mat < EMPTY_MAT_CONTRAST:
        return None
    level = min(250, mat + 18)
    rise = max(8, 0.1 * (bright - mat))
    while level < bright:
        found = _paper(gray, int(level))
        if found is None:
            return None
        box, edge_step = found
        if edge_step >= MINIMUM_EDGE_STEP:
            return found
        x0, y0, x1, y1 = box
        if (x1 - x0) * (y1 - y0) >= SNAP_AREA * (w * h) and edge_step > 0 and _snapped_sides(box, gray) >= 3:
            return found
        level += rise
    return None


# MARK: - Regions


def _components(mask):
    """The 4-connected regions of `mask`: each pixel's region (0 outside it), numbered in the order of their first
    pixel, row by row, and each region's size."""
    h, w = mask.shape
    padded = np.zeros((h, w + 2), np.int8)
    padded[:, 1:-1] = mask
    d = np.diff(padded, axis=1)
    ys, xs = np.nonzero(d == 1)
    _, xe = np.nonzero(d == -1)  # one past each run, in the same order
    n = len(ys)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    row_start = np.searchsorted(ys, np.arange(h + 1))
    for y in range(1, h):
        a, a_end = row_start[y - 1], row_start[y]
        for i in range(row_start[y], row_start[y + 1]):
            s, e = xs[i], xe[i]
            while a < a_end and xe[a] <= s:
                a += 1
            j = a
            while j < a_end and xs[j] < e:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[max(ri, rj)] = min(ri, rj)
                j += 1
    labels = np.zeros((h, w), np.int32)
    number = {}
    sizes = {}
    for i in range(n):
        r = find(i)
        if r not in number:
            number[r] = len(number) + 1
        k = number[r]
        labels[ys[i], xs[i]:xe[i]] = k
        sizes[k] = sizes.get(k, 0) + int(xe[i] - xs[i])
    return labels, sizes


def _regions(gray, level):
    """Everything the mat cannot reach from the edges of the picture (over what is at or below `level`), in regions."""
    dark = gray <= level
    dark_labels, _ = _components(dark)
    edges = np.concatenate([dark_labels[0], dark_labels[-1], dark_labels[:, 0], dark_labels[:, -1]])
    touching = np.unique(edges[edges > 0])
    reached = np.isin(dark_labels, touching) & dark
    return _components(~reached)


def _paper(gray, level):
    """The paper the mat surrounds at `level`: the largest region, as the question whether there is a book asks it.
    Returns (box, edge_step) or None."""
    h, w = gray.shape
    labels, sizes = _regions(gray, level)
    candidates = sorted(((k, s) for k, s in sizes.items() if s / (w * h) > EMPTY_MAT_AREA),
                        key=lambda c: (-c[1], c[0]))
    if not candidates:
        return None
    return _paper_of(labels == candidates[0][0], gray)


def _paper_of(own, gray):
    """The paper of one region (`own`, a mask): its box, tilt and outline, and how sharply its edge stands out."""
    h, w = gray.shape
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
    soft_top, soft_bottom = _soft_ends(part(first, paper_rows), part(last, paper_rows), paper_rows[0], gray)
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

    while y0 < y1 and row_cover(y0) < COVERAGE:
        y0 += 1
    while y1 > y0 and row_cover(y1) < COVERAGE:
        y1 -= 1
    while x0 < x1 and column_cover(x0) < COVERAGE:
        x0 += 1
    while x1 > x0 and column_cover(x1) < COVERAGE:
        x1 -= 1
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None

    # The tilt, from the two sides of the book, in the middle of the paper's rows.
    left, right = [], []
    skip = (y1 - y0) // 10
    for y in range(y0 + skip, max(y0 + skip, y1 - skip) + 1):
        xs = np.nonzero(own[y])[0]
        if not xs.size:
            continue
        f, l = int(xs[0]), int(xs[-1])
        k = y - paper_rows[0]
        if out is None or out.follows_left(k, f):
            left.append((f, y))
        if out is None or out.follows_right(k, l):
            right.append((l, y))
    tilt = _side_angle(left, right)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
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
    return (x0, y0, x1, y1), _edge_step(corners, gray)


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
    """How many sides of `box` stand out sharply once each is moved in or out, up to 30 % of the box across it, to
    where its step is highest."""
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
        t = np.arange(a0, a1 + 1)
        for d in range(-reach, reach + 1):
            p = at + d
            if upright:
                ix, iy, ox, oy = np.full_like(t, p + inward * k), t, np.full_like(t, p - inward * k), t
            else:
                ix, iy, ox, oy = t, np.full_like(t, p + inward * k), t, np.full_like(t, p - inward * k)
            ok = (ix >= 0) & (iy >= 0) & (ix < w) & (iy < h) & (ox >= 0) & (oy >= 0) & (ox < w) & (oy < h)
            if np.count_nonzero(ok) <= n // 2:
                continue
            outside = g[oy[ok], ox[ok]]
            steps = np.sort(g[iy[ok], ix[ok]] - outside)
            outside = np.sort(outside)
            step, out = steps[steps.size // 2], outside[outside.size // 2]
            if step >= MINIMUM_EDGE_STEP and step >= MINIMUM_EDGE_RATIO * max(1.0, out):
                sharp += 1
                break
    return sharp


# MARK: - What is not paper


def _soft_ends(first, last, y0, gray):
    """How many rows at the top and at the bottom of a region are the lamp's light on the mat, not paper."""
    n = len(first)
    if n < 20 or len(last) != n:
        return 0, 0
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
    if sides is None or sides < 3 * MINIMUM_EDGE_STEP or paper is None or mat is None:
        return 0, 0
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
    return (top, bottom) if top + bottom <= n // 2 else (0, 0)


def _ruler_bands(first, last):
    """How many rows at the top and at the bottom of a region are a ruler laid against the paper."""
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

    left, right = line(first), line(last)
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
    best = (0, 0, 0.0)
    lines = []
    for step in range(-90, 91):
        t = math.tan(step * 0.5 * math.pi / 180)
        places = np.sort(v - t * r)
        # For each b, the first a with places[b] - places[a] <= band (the window sliding along them), found by
        # bisection and then settled on that very test.
        a = np.minimum(np.searchsorted(places, places - band, side="left"), index)
        while True:
            late = (a > 0) & (places - places[np.maximum(a - 1, 0)] <= band)
            early = places - places[a] > band
            if not (late.any() or early.any()):
                break
            a = a - late + early
        counts = index - a + 1
        centres = (places[a] + places) / 2
        top = int(counts.max())
        if top > best[0] or (top == best[0] and abs(step) < abs(best[1])):
            b = int(np.argmax(counts == top))
            best = (top, step, float(centres[b]))
        if inward != 0:
            eligible = np.nonzero(counts * 4 >= m)[0]
            if eligible.size:
                b = int(eligible[np.argmax(inward * centres[eligible])])  # the first of the innermost
                lines.append((int(counts[b]), step, float(centres[b])))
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
