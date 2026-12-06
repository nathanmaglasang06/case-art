"""Print output: true-size A4 PDFs with crop/fold marks, PNGs, a printer test page, preflight."""
from pathlib import Path

from PyQt6.QtCore import QMarginsF, QPointF, QRectF
from PyQt6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

from .model import ImageLayer, TextLayer, render_piece

A4 = (210.0, 297.0)
MARK_OFF = 0.5       # gap between the bleed edge and a crop mark
MARK_LEN = 5.0
GAP = 2 * (MARK_OFF + MARK_LEN) + 1      # between bleed boxes, so marks never overlap art
MARGIN = MARK_OFF + MARK_LEN + 5         # page edge to bleed box
MIN_DPI = 200


GLUE = 7.0           # glue tab added where a piece is split across sheets


class Slice:
    """Part of a piece (trim x0..x1) that goes on one sheet. Most pieces are one slice;
    pieces wider than A4 are cut at a fold, with a glue tab on the left part."""

    def __init__(self, piece, x0, x1, bleed):
        t = piece.template
        self.piece, self.x0, self.x1 = piece, x0, x1
        self.first, self.last = x0 <= 0.01, x1 >= t.width - 0.01
        left = x0 - (bleed if self.first else 0)
        right = x1 + (bleed if self.last else GLUE)
        self.box = QRectF(left, -bleed, right - left, t.height + 2 * bleed)

    def size(self):
        return self.box.width(), self.box.height()


def split(project, piece):
    """Slices of a piece, cutting at folds so each part fits on landscape A4."""
    t, b = piece.template, project.bleed
    avail = A4[1] - 2 * MARGIN
    cuts = t.folds + [t.width]
    out, x0 = [], 0.0
    while x0 < t.width - 0.01:
        fits = [c for c in cuts if c > x0 + 0.01 and Slice(piece, x0, c, b).box.width() <= avail]
        if not fits or t.height + 2 * b > A4[1] - 2 * MARGIN:
            raise ValueError(f"{t.name} has a panel too big for A4")
        x1 = max(fits)
        out.append(Slice(piece, x0, x1, b))
        x0 = x1
    return out


def _pack(sizes, page_w, page_h):
    """Shelf-pack boxes onto a page, centred. Returns [(x, y)] or None if they don't fit."""
    avail_w, avail_h = page_w - 2 * MARGIN, page_h - 2 * MARGIN
    rows, cur, cur_w = [], [], 0.0
    for i, (w, h) in enumerate(sizes):
        if w > avail_w or h > avail_h:
            return None
        need = w if not cur else cur_w + GAP + w
        if need > avail_w:
            rows.append(cur)
            cur, need = [], w
        cur.append(i)
        cur_w = need
    rows.append(cur)
    heights = [max(sizes[i][1] for i in row) for row in rows]
    total_h = sum(heights) + GAP * (len(rows) - 1)
    if total_h > avail_h:
        return None
    out, y = [None] * len(sizes), (page_h - total_h) / 2
    for row, rh in zip(rows, heights):
        x = (page_w - (sum(sizes[i][0] for i in row) + GAP * (len(row) - 1))) / 2
        for i in row:
            out[i] = (x, y)
            x += sizes[i][0] + GAP
        y += rh + GAP
    return out


def _fit_page(slices, orientations=(False, True)):
    for landscape in orientations:
        pw, ph = (A4[1], A4[0]) if landscape else A4
        pos = _pack([s.size() for s in slices], pw, ph)
        if pos:
            # (slice, where the piece's trim origin goes on the page)
            return landscape, [(s, x - s.box.left(), y - s.box.top()) for s, (x, y) in zip(slices, pos)]
    return None


def layout(project, pieces, orientations=(False, True)):
    """Group pieces onto as few A4 pages as possible, keeping their order.
    Returns [(landscape, [(slice, origin_x, origin_y)])]."""
    pages, cur = [], []
    for sl in (s for piece in pieces for s in split(project, piece)):
        if _fit_page(cur + [sl], orientations):
            cur.append(sl)
            continue
        if not _fit_page([sl], orientations):
            return None                          # doesn't fit in these orientations at all
        if cur:
            pages.append(_fit_page(cur, orientations))
        cur = [sl]
    if cur:
        pages.append(_fit_page(cur, orientations))
    return pages


def draw_marks(p, sl):
    """Crop marks at the slice's cut lines, fold marks at its folds, and the glue tab."""
    t, box = sl.piece.template, sl.box
    pen = QPen(QColor("black"), 0.12)
    p.setPen(pen)
    left_cut = sl.x0
    right_cut = sl.x1 if sl.last else sl.x1 + GLUE
    for cx, edge, sx in ((left_cut, box.left(), -1), (right_cut, box.right(), 1)):
        for cy, sy in ((0, -1), (t.height, 1)):
            p.drawLine(QPointF(edge + sx * MARK_OFF, cy), QPointF(edge + sx * (MARK_OFF + MARK_LEN), cy))
            y0 = box.top() if sy < 0 else box.bottom()
            p.drawLine(QPointF(cx, y0 + sy * MARK_OFF), QPointF(cx, y0 + sy * (MARK_OFF + MARK_LEN)))
    pen.setDashPattern([4, 3])       # in pen widths
    p.setPen(pen)
    for fx in t.folds:
        if sl.x0 + 0.01 < fx <= sl.x1 + 0.01:
            p.drawLine(QPointF(fx, box.top() - MARK_OFF), QPointF(fx, box.top() - MARK_OFF - MARK_LEN))
            p.drawLine(QPointF(fx, box.bottom() + MARK_OFF),
                       QPointF(fx, box.bottom() + MARK_OFF + MARK_LEN))
    if not sl.last:
        # The tab is hidden under the next part once glued, so it can be labelled.
        tab = QRectF(sl.x1, 0, GLUE, t.height)
        p.fillRect(tab, QColor(255, 255, 255, 170))
        p.setPen(pen)
        p.drawLine(tab.topLeft(), tab.bottomLeft())
        p.save()
        p.translate(tab.center().x() + 1, tab.center().y() + 22)
        p.rotate(-90)
        _small_text(p, 0, 0, "GLUE NEXT PART HERE", 2.6, "#333333")
        p.restore()


def _small_text(p, x, y, text, size_mm=2.2, color="#555555"):
    p.save()
    p.translate(x, y)
    p.scale(size_mm / 100, size_mm / 100)
    f = QFont("Sans Serif")
    f.setPixelSize(100)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QPointF(0, 0), text)
    p.restore()


def _writer(path, title):
    w = QPdfWriter(str(path))
    w.setResolution(1200)
    w.setTitle(title)
    w.setCreator("Case Art")
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4),
                                QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0)))
    return w


def _set_orientation(w, landscape):
    w.setPageOrientation(QPageLayout.Orientation.Landscape if landscape
                         else QPageLayout.Orientation.Portrait)


def _mm(p, w):
    p.resetTransform()
    k = w.resolution() / 25.4
    p.scale(k, k)


def export_pdf(project, path, pieces=None, marks=True):
    pieces = pieces or project.pieces
    pages = layout(project, pieces)
    w = _writer(path, Path(path).stem)
    _set_orientation(w, pages[0][0])
    p = QPainter(w)
    try:
        for n, (landscape, items) in enumerate(pages):
            if n:
                _set_orientation(w, landscape)
                w.newPage()
            _mm(p, w)
            for sl, x, y in items:
                p.save()
                p.translate(x, y)
                render_piece(p, project, sl.piece, clip=sl.box)
                if marks:
                    draw_marks(p, sl)
                p.restore()
            pw = A4[1] if landscape else A4[0]
            ph = A4[0] if landscape else A4[1]
            _small_text(p, MARGIN - 4, ph - 4,
                        f"Print at 100% / actual size (no 'fit to page').  Page {n + 1}/{len(pages)}")
    finally:
        p.end()
    return len(pages)


# ---------------------------------------------------------------- two-sided

def pair_pieces(pieces):
    """[(front, back or None)]: each piece with the "-inside" piece printed on its back.
    A back is only paired if it is the same size as its front."""
    by_id = {p.template.id: p for p in pieces}
    backs = {}
    for p in pieces:
        b = by_id.get(p.template.id + "-inside")
        if (b is not None and b is not p and abs(b.template.width - p.template.width) < 0.01
                and abs(b.template.height - p.template.height) < 0.01):
            backs[id(p)] = b
    used = {id(b) for b in backs.values()}
    return [(p, backs.get(id(p))) for p in pieces if id(p) not in used]


def duplex_layout(project, pieces):
    """Front pages laid out as usual, all in one orientation so a single duplex setting works
    for the whole file. Returns (landscape, pages, backs) where backs maps a front piece's id
    to its back piece."""
    pairs = pair_pieces(pieces)
    fronts = [f for f, _ in pairs]
    backs = {id(f): b for f, b in pairs if b is not None}
    pages = layout(project, fronts, (False,))
    landscape = pages is None
    if landscape:
        pages = layout(project, fronts, (True,))
    return landscape, pages, backs


def _back_items(project, items, backs, page_w):
    """Where each back slice goes so it lands behind its front after flipping the sheet
    left to right: mirror the front's box across the page and draw the back unmirrored."""
    out = []
    for sl, x, y in items:
        back = backs.get(id(sl.piece))
        if back is None:
            continue
        W, box = sl.piece.template.width, sl.box
        # The front shows trim x from box.left() to box.right(); the back is the mirror range.
        clip = QRectF(W - box.right(), box.top(), box.width(), box.height())
        out.append((back, page_w - x - W, y, clip))
    return out


def export_pdf_duplex(project, path, pieces=None, marks=True):
    """Two-sided PDF: every front page is followed by its back. Pieces with an "-inside"
    partner (booklet, accordion, tray card) get it printed on the reverse. Returns
    (sheets, landscape, number of pieces printed on a back)."""
    pieces = pieces or project.pieces
    landscape, pages, backs = duplex_layout(project, pieces)
    pw, ph = (A4[1], A4[0]) if landscape else A4
    edge = "SHORT" if landscape else "LONG"
    w = _writer(path, Path(path).stem)
    _set_orientation(w, landscape)
    p = QPainter(w)
    try:
        for n, (_, items) in enumerate(pages):
            if n:
                w.newPage()
            _mm(p, w)
            for sl, x, y in items:
                p.save()
                p.translate(x, y)
                render_piece(p, project, sl.piece, clip=sl.box)
                if marks:
                    draw_marks(p, sl)
                p.restore()
            _small_text(p, MARGIN - 4, ph - 4,
                        f"Sheet {n + 1}/{len(pages)} front.  Print at 100% / actual size, "
                        f"two-sided, flip on the {edge} edge.")
            w.newPage()
            _mm(p, w)
            for back, x, y, clip in _back_items(project, items, backs, pw):
                p.save()
                p.translate(x, y)
                render_piece(p, project, back, clip=clip)
                p.restore()
            _small_text(p, MARGIN - 4, ph - 4, f"Sheet {n + 1}/{len(pages)} back.")
    finally:
        p.end()
    return len(pages), landscape, len(backs)


def export_test_page(path):
    """A4 page with rulers and a 120 mm square to check the printer doesn't scale."""
    w = _writer(path, "Case Art printer test")
    p = QPainter(w)
    try:
        _mm(p, w)
        p.setPen(QPen(QColor("black"), 0.15))
        ox, oy = 30.0, 40.0
        for i in range(101):                     # horizontal and vertical 100 mm rulers
            tick = 6 if i % 10 == 0 else 4 if i % 5 == 0 else 2.5
            p.drawLine(QPointF(ox + i, oy), QPointF(ox + i, oy + tick))
            p.drawLine(QPointF(ox - 10, oy + 15 + i), QPointF(ox - 10 + tick, oy + 15 + i))
            if i % 10 == 0:
                _small_text(p, ox + i - 1, oy + 10, str(i // 10), 3, "black")
        _small_text(p, ox, oy - 4, "Both rulers should measure exactly 100 mm (numbers are cm).", 3.5, "black")
        sq = QRectF(ox + 10, oy + 25, 120, 120)
        p.drawRect(sq)
        p.drawLine(sq.topLeft(), sq.bottomRight())
        p.drawLine(sq.topRight(), sq.bottomLeft())
        _small_text(p, sq.left() + 3, sq.top() + 7, "120 x 120 mm: should match a jewel case insert", 3.5, "black")
        _small_text(p, ox, sq.bottom() + 10, "Print at 100% / actual size, with no 'fit to page'.", 3.5, "black")
    finally:
        p.end()


def export_png(project, piece, path, dpi=300, bleed=True):
    t, b = piece.template, (project.bleed if bleed else 0.0)
    k = dpi / 25.4
    img = QImage(round((t.width + 2 * b) * k), round((t.height + 2 * b) * k),
                 QImage.Format.Format_RGB32)
    img.setDotsPerMeterX(round(dpi / 0.0254))
    img.setDotsPerMeterY(round(dpi / 0.0254))
    img.fill(QColor("white"))
    p = QPainter(img)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(k, k)
        p.translate(b, b)
        if not bleed:
            p.setClipRect(t.trim_rect())
        render_piece(p, project, piece)
    finally:
        p.end()
    img.save(str(path))


def preflight(project, pieces=None):
    """Human-readable warnings about things that will print badly."""
    out = []
    for piece in pieces or project.pieces:
        t, where = piece.template, piece.template.name
        visible = [l for l in piece.layers if l.visible]
        if not visible:
            out.append(f"{where}: nothing on it yet.")
        safe = [t.safe_rect(pn, project.safe) for pn in t.panels]
        for l in visible:
            if isinstance(l, ImageLayer):
                dpi = l.dpi(project.assets)
                if dpi < MIN_DPI:
                    out.append(f"{where}: image '{l.name}' prints at about {dpi:.0f} DPI "
                               f"and may look soft ({MIN_DPI}+ is better).")
            elif isinstance(l, TextLayer) and l.text.strip():
                b = l.bounds()
                if not any(s.adjusted(-0.05, -0.05, 0.05, 0.05).contains(b) for s in safe):
                    snippet = l.text.strip().splitlines()[0][:30]
                    out.append(f"{where}: text '{snippet}' is outside the safe area or crosses "
                               f"a fold, so it could get cut off.")
    return out
