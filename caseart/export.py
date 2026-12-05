"""Print output: true-size A4 PDFs with crop/fold marks, PNGs, a printer test page, preflight."""
from pathlib import Path

from PyQt6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

from .model import ImageLayer, TextLayer, render_piece

A4 = (210.0, 297.0)
MARK_OFF = 0.5       # gap between the bleed edge and a crop mark
MARK_LEN = 5.0
GAP = 2 * (MARK_OFF + MARK_LEN) + 1      # between bleed boxes, so marks never overlap art
MARGIN = MARK_OFF + MARK_LEN + 5         # page edge to bleed box
MIN_DPI = 200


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


def _fit_page(project, pieces):
    b = project.bleed
    sizes = [(p.template.width + 2 * b, p.template.height + 2 * b) for p in pieces]
    for landscape in (False, True):
        pw, ph = (A4[1], A4[0]) if landscape else A4
        pos = _pack(sizes, pw, ph)
        if pos:
            return landscape, [(piece, x + b, y + b) for piece, (x, y) in zip(pieces, pos)]
    return None


def layout(project, pieces):
    """Group pieces onto as few A4 pages as possible, keeping their order.
    Returns [(landscape, [(piece, trim_x, trim_y)])]."""
    pages, cur = [], []
    for piece in pieces:
        if _fit_page(project, cur + [piece]):
            cur.append(piece)
            continue
        if not _fit_page(project, [piece]):
            raise ValueError(f"{piece.template.name} is too big for A4")
        pages.append(_fit_page(project, cur))
        cur = [piece]
    if cur:
        pages.append(_fit_page(project, cur))
    return pages


def draw_marks(p, template, bleed):
    t = template
    pen = QPen(QColor("black"), 0.12)
    p.setPen(pen)
    near, far = bleed + MARK_OFF, bleed + MARK_OFF + MARK_LEN
    for cx, sx in ((0, -1), (t.width, 1)):
        for cy, sy in ((0, -1), (t.height, 1)):
            p.drawLine(QPointF(cx + sx * near, cy), QPointF(cx + sx * far, cy))
            p.drawLine(QPointF(cx, cy + sy * near), QPointF(cx, cy + sy * far))
    pen.setDashPattern([4, 3])       # in pen widths
    p.setPen(pen)
    for fx in t.folds:
        p.drawLine(QPointF(fx, -near), QPointF(fx, -far))
        p.drawLine(QPointF(fx, t.height + near), QPointF(fx, t.height + far))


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
            for piece, x, y in items:
                p.save()
                p.translate(x, y)
                render_piece(p, project, piece)
                if marks:
                    draw_marks(p, piece.template, project.bleed)
                p.restore()
            pw = A4[1] if landscape else A4[0]
            ph = A4[0] if landscape else A4[1]
            _small_text(p, MARGIN - 4, ph - 4,
                        f"Print at 100% / actual size (no 'fit to page').  Page {n + 1}/{len(pages)}")
    finally:
        p.end()
    return len(pages)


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
