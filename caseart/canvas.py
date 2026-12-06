"""Editing canvas: one scene per piece, in millimetres."""
import math

from PyQt6.QtCore import QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QTransform
from PyQt6.QtWidgets import QApplication, QGraphicsItem, QGraphicsScene, QGraphicsView

from .model import DrawLayer, ImageLayer, TextLayer, render_piece
from .templates import DISC, DISC_HOLE, DISC_HUB, disc_guide

PASTEBOARD = QColor("#3a3d42")
DIM = QColor(58, 61, 66, 190)
ACCENT = QColor("#2d8cff")
SNAP_PX = 7
ROT_OFFSET_PX = 28          # rotation handle distance above the box, in screen pixels
PAINT_TOOLS = ("brush", "eraser")
CROSS_TOOLS = PAINT_TOOLS + ("picker",)     # tools that take clicks instead of selecting
SAMPLE_PX_PER_MM = 8

HANDLE_FRAC = {"tl": (0, 0), "t": (.5, 0), "tr": (1, 0), "r": (1, .5),
               "br": (1, 1), "b": (.5, 1), "bl": (0, 1), "l": (0, .5)}
C = Qt.CursorShape
CURSORS = {"tl": C.SizeFDiagCursor, "br": C.SizeFDiagCursor, "tr": C.SizeBDiagCursor,
           "bl": C.SizeBDiagCursor, "t": C.SizeVerCursor, "b": C.SizeVerCursor,
           "l": C.SizeHorCursor, "r": C.SizeHorCursor, "rot": C.CrossCursor}


def cosmetic(color, style=Qt.PenStyle.SolidLine, width=1):
    pen = QPen(QColor(color), width, style)
    pen.setCosmetic(True)
    return pen


class Handle(QGraphicsItem):
    """A grip on the transform box. Drawn at a constant screen size."""

    def __init__(self, parent, role):
        super().__init__(parent)
        self.role = role
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.setCursor(CURSORS[role])
        self.setZValue(1e6)
        self.hide()

    def boundingRect(self):
        return QRectF(-7, -7, 14, 14)

    def paint(self, p, option, widget=None):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cropping = self.parentItem().cropping
        p.setPen(QPen(ACCENT, 1.4))
        p.setBrush(QColor("#1b1d21") if cropping else QColor("white"))
        if self.role == "rot":
            p.drawEllipse(QPointF(0, 0), 5.5, 5.5)
        else:
            p.drawRect(QRectF(-4.5, -4.5, 9, 9))

    def mousePressEvent(self, e):
        e.accept()

    def mouseMoveEvent(self, e):
        self.parentItem().drag_handle(self.role, e.scenePos(), e.modifiers())

    def mouseReleaseEvent(self, e):
        self.parentItem().end_handle()


class LayerItem(QGraphicsItem):
    def __init__(self, layer, project):
        super().__init__()
        self.layer, self.project = layer, project
        self.cropping = False
        self._syncing = False
        F = QGraphicsItem.GraphicsItemFlag
        self.setFlags(F.ItemIsMovable | F.ItemIsSelectable | F.ItemSendsGeometryChanges)
        roles = ["l", "r"] if isinstance(layer, TextLayer) else list(HANDLE_FRAC)
        self.handles = {r: Handle(self, r) for r in roles + ["rot"]}
        self.sync()

    # ---------------------------------------------------------- geometry

    def view_scale(self):
        return self.scene().view_scale() if self.scene() else 4.0

    def rot_offset(self):
        return ROT_OFFSET_PX / self.view_scale()

    def sync(self):
        """Copy the layer's geometry onto the item."""
        L = self.layer
        if isinstance(L, TextLayer):
            L.measure()
        self.prepareGeometryChange()
        self._syncing = True
        self.setPos(L.x, L.y)
        self.setTransformOriginPoint(L.w / 2, L.h / 2)
        self.setRotation(L.rotation)
        self._syncing = False
        self.setVisible(L.visible)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not L.locked)
        self.place_handles()
        self.update()

    def place_handles(self):
        L = self.layer
        show = (self.isSelected() and not L.locked and
                (not self.scene() or self.scene().tool == "select"))
        for role, h in self.handles.items():
            if role == "rot":
                h.setPos(L.w / 2, -self.rot_offset())
                h.setVisible(show and not self.cropping)
            else:
                fx, fy = HANDLE_FRAC[role]
                h.setPos(fx * L.w, fy * L.h)
                h.setVisible(show)

    def boundingRect(self):
        L = self.layer
        r = QRectF(0, 0, L.w, L.h)
        if self.cropping:
            r = r.united(L.ghost_rect())
        if self.isSelected():
            r = r.united(QRectF(L.w / 2 - 0.5, -self.rot_offset(), 1, self.rot_offset()))
        return r

    def shape(self):
        L = self.layer
        if not isinstance(L, DrawLayer) or self.isSelected():
            return super().shape()
        # A paint layer covers the whole page; only its strokes should catch clicks,
        # so the layers underneath stay clickable.
        key = (len(L.strokes), L.w, L.h)
        if getattr(self, "_shape_key", None) != key:
            path = QPainterPath()
            for st in L.strokes:
                if st.get("e") or not st["p"]:
                    continue
                line = QPainterPath(QPointF(*st["p"][0]))
                for x, y in st["p"][1:]:
                    line.lineTo(x, y)
                stroker = QPainterPathStroker()
                stroker.setWidth(max(st["w"], 1.0))
                path.addPath(stroker.createStroke(line))
            t = QTransform.fromScale(L.w / L.base_w, L.h / L.base_h)
            self._shape, self._shape_key = t.map(path), key
        return self._shape

    def set_cropping(self, on):
        if on and not isinstance(self.layer, ImageLayer):
            return
        self.prepareGeometryChange()
        self.cropping = on
        self.place_handles()
        for h in self.handles.values():
            h.update()
        self.update()

    # ---------------------------------------------------------- drawing

    def paint(self, p, option, widget=None):
        L = self.layer
        p.save()
        p.setOpacity(L.opacity)
        if isinstance(L, ImageLayer):
            L.paint(p, self.project.assets, True, ghost=self.cropping)
        else:
            L.paint(p, self.project.assets, True)
        p.restore()
        if self.isSelected():
            p.setBrush(Qt.BrushStyle.NoBrush)
            if self.cropping:
                p.setPen(cosmetic("#ffffff", Qt.PenStyle.SolidLine, 1.5))
                p.drawRect(QRectF(0, 0, L.w, L.h))
                p.setPen(cosmetic("#000000", Qt.PenStyle.DashLine))
                p.drawRect(QRectF(0, 0, L.w, L.h))
                return
            p.setPen(cosmetic(ACCENT, Qt.PenStyle.SolidLine, 1.2))
            p.drawRect(QRectF(0, 0, L.w, L.h))
            if self.handles["rot"].isVisible():
                p.drawLine(QPointF(L.w / 2, 0), QPointF(L.w / 2, -self.rot_offset()))

    # ---------------------------------------------------------- interaction

    def itemChange(self, change, value):
        Ch = QGraphicsItem.GraphicsItemChange
        if change == Ch.ItemPositionChange and not self._syncing and self.scene():
            return self.scene().snap(self, value)
        if change == Ch.ItemPositionHasChanged:
            self.layer.x, self.layer.y = self.pos().x(), self.pos().y()
        if change == Ch.ItemSelectedChange:
            self.prepareGeometryChange()
        if change == Ch.ItemSelectedHasChanged:
            if not value and self.cropping:
                self.set_cropping(False)
            self.place_handles()
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self.scene():
            self.scene().committed.emit("")

    def mouseDoubleClickEvent(self, e):
        if isinstance(self.layer, ImageLayer) and not self.layer.locked:
            self.set_cropping(not self.cropping)
        else:
            super().mouseDoubleClickEvent(e)

    def end_handle(self):
        if self.scene():
            self.scene().committed.emit("")
            self.scene().status.emit("")

    def drag_handle(self, role, scene_pos, mods):
        L = self.layer
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        if role == "rot":
            c = self.mapToScene(QPointF(L.w / 2, L.h / 2))
            a = math.degrees(math.atan2(scene_pos.y() - c.y(), scene_pos.x() - c.x())) + 90
            if shift:
                a = round(a / 15) * 15
            L.rotation = round(((a + 180) % 360) - 180, 2)
            self.sync()
            self.scene().status.emit(f"Rotation {L.rotation:.1f}°   (Shift: 15° steps)")
            return

        lp = self.mapFromScene(scene_pos)
        w, h = L.w, L.h
        nw, nh = w, h
        k = 2 if alt else 1                     # Alt: resize around the centre
        if "l" in role:
            nw = w - k * lp.x()
        if "r" in role:
            nw = w + k * (lp.x() - w)
        if "t" in role:
            nh = h - k * lp.y()
        if "b" in role:
            nh = h + k * (lp.y() - h)
        fx = 0.5 if alt else (1 if "l" in role else 0 if "r" in role else 0.5)
        fy = 0.5 if alt else (1 if "t" in role else 0 if "b" in role else 0.5)

        snap = not (mods & Qt.KeyboardModifier.ControlModifier)    # Ctrl: no snapping
        if self.cropping:
            if snap:
                nw, nh = self.snap_size(role, fx, fy, nw, nh, keep=False)
            nw, nh = self.crop_to(role, max(1.0, nw), max(1.0, nh))
        else:
            corner = len(role) == 2
            # Images keep proportions by default (Shift frees them); shapes are the other way round.
            keep = corner and (isinstance(L, ImageLayer) != shift)
            if keep:
                s = max(nw / w, nh / h)
                nw, nh = w * s, h * s
            if snap:
                nw, nh = self.snap_size(role, fx, fy, nw, nh, keep)
            nw, nh = max(1.0, nw), max(1.0, nh)

        before = self.mapToScene(QPointF(fx * w, fy * h))
        L.w = nw
        if not isinstance(L, TextLayer):
            L.h = nh
        self.sync()
        d = before - self.mapToScene(QPointF(fx * L.w, fy * L.h))
        L.x += d.x()
        L.y += d.y()
        self.sync()
        what = "Crop" if self.cropping else "Size"
        self.scene().status.emit(f"{what} {L.w:.1f} × {L.h:.1f} mm")

    def snap_size(self, role, fx, fy, nw, nh, keep):
        """Pull the edge being dragged onto a nearby guide, the same targets moving snaps to.
        (fx, fy) is the fixed anchor as a fraction of the box. Only for unrotated layers."""
        L, scene = self.layer, self.scene()
        if not scene or not scene.views() or abs(L.rotation) > 0.01:
            return nw, nh
        tol = SNAP_PX / scene.view_scale()
        xs, ys = scene.snap_targets()

        def fix(size, anchor, f, side, targets):
            # side +1: far edge (right/bottom) moves; -1: near edge (left/top) moves
            k = (1 - f) if side > 0 else f
            edge = anchor + side * k * size
            d = min((t - edge for t in targets), key=abs, default=None)
            if d is None or abs(d) > tol:
                return None
            return size + side * d / k, abs(d)

        hside = 1 if "r" in role else -1 if "l" in role else 0
        vside = 1 if "b" in role else -1 if "t" in role else 0
        sx = fix(nw, L.x + fx * L.w, fx, hside, xs) if hside else None
        sy = fix(nh, L.y + fy * L.h, fy, vside, ys) if vside and not isinstance(L, TextLayer) else None
        if keep:
            # One axis decides; the other follows to keep the proportions.
            best = min((c for c in ((sx, nw), (sy, nh)) if c[0]), key=lambda c: c[0][1], default=None)
            if best:
                s = best[0][0] / best[1]
                nw, nh = nw * s, nh * s
            return nw, nh
        return (sx[0] if sx else nw), (sy[0] if sy else nh)

    def crop_to(self, role, nw, nh):
        """Turn a handle drag into new crop fractions; returns the resulting box size."""
        L = self.layer
        per_w = (1 - L.crop_l - L.crop_r) / L.w        # image fraction per mm
        per_h = (1 - L.crop_t - L.crop_b) / L.h
        left, right = ("crop_r", "crop_l") if L.flip else ("crop_l", "crop_r")
        top, bottom = ("crop_b", "crop_t") if L.flip_v else ("crop_t", "crop_b")

        def move(attr, other, delta_mm, per):
            v = getattr(L, attr) + delta_mm * per
            setattr(L, attr, min(max(0.0, v), 0.98 - getattr(L, other)))

        if "l" in role:
            move(left, right, L.w - nw, per_w)
        if "r" in role:
            move(right, left, L.w - nw, per_w)
        if "t" in role:
            move(top, bottom, L.h - nh, per_h)
        if "b" in role:
            move(bottom, top, L.h - nh, per_h)
        return (1 - L.crop_l - L.crop_r) / per_w, (1 - L.crop_t - L.crop_b) / per_h


class PieceScene(QGraphicsScene):
    committed = pyqtSignal(str)     # an edit finished; argument is a merge key ("" = none)
    status = pyqtSignal(str)

    def __init__(self, project, piece):
        super().__init__()
        self.project = project
        self.show_guides = True
        self.tool = "select"
        self.brush_cursor = None         # (scene pos, radius mm) while a brush tool is active
        self.pick_cursor = None          # (scene pos, QColor) while the colour picker is active
        self.items_by_id = {}
        self.set_piece(piece)

    @property
    def template(self):
        return self.piece.template

    def view_scale(self):
        views = self.views()
        return views[0].transform().m11() if views else 4.0

    def set_piece(self, piece):
        self.piece = piece
        t, m = piece.template, 150
        self.setSceneRect(-m, -m, t.width + 2 * m, t.height + 2 * m)
        self.rebuild()

    def rebuild(self, select_ids=()):
        self.blockSignals(True)
        self.clear()
        self.items_by_id = {}
        for i, layer in enumerate(self.piece.layers):
            item = LayerItem(layer, self.project)
            item.setZValue(i)
            self.addItem(item)
            self.items_by_id[layer.id] = item
            item.setSelected(layer.id in select_ids)
        self.blockSignals(False)
        self.selectionChanged.emit()

    def refresh_handles(self):
        for item in self.items_by_id.values():
            item.prepareGeometryChange()
            item.place_handles()

    def item_for(self, layer):
        return self.items_by_id.get(layer.id)

    def selected_layers(self):
        items = sorted(self.selectedItems(), key=lambda i: i.zValue())
        return [i.layer for i in items if isinstance(i, LayerItem)]

    def bleed_rect(self):
        return self.template.bleed_rect(self.project.bleed)

    def sample(self, pos):
        """Colour of the artwork at a scene point (paper white under transparent areas),
        without guides or handles. None outside the bleed box."""
        if not self.bleed_rect().contains(pos):
            return None
        img = QImage(1, 1, QImage.Format.Format_ARGB32)
        img.fill(QColor("white"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(SAMPLE_PX_PER_MM, SAMPLE_PX_PER_MM)
        p.translate(-pos.x(), -pos.y())
        px = 1 / SAMPLE_PX_PER_MM
        render_piece(p, self.project, self.piece, preview=True,
                     clip=QRectF(pos.x(), pos.y(), px, px).intersected(self.bleed_rect()))
        p.end()
        return img.pixelColor(0, 0)

    # -------------------------------------------------------- drawing

    def drawBackground(self, p, rect):
        p.fillRect(rect, PASTEBOARD)
        p.fillRect(self.bleed_rect(), QColor("white"))

    def drawForeground(self, p, rect):
        outside = QPainterPath()
        outside.addRect(rect.united(self.sceneRect()))
        inner = QPainterPath()
        inner.addRect(self.bleed_rect())
        p.fillPath(outside.subtracted(inner), DIM)
        if self.show_guides:
            self._guides(p)
        if self.brush_cursor:
            pos, r = self.brush_cursor
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(cosmetic("#ffffff", Qt.PenStyle.SolidLine, 2))
            p.drawEllipse(pos, r, r)
            p.setPen(cosmetic("#000000"))
            p.drawEllipse(pos, r, r)
        if self.pick_cursor:
            pos, color = self.pick_cursor
            k = 1 / self.view_scale()               # screen pixels -> mm
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            centre = pos + QPointF(22 * k, -22 * k)
            p.setPen(cosmetic("#000000", Qt.PenStyle.SolidLine, 1))
            p.setBrush(color)
            p.drawEllipse(centre, 14 * k, 14 * k)
            p.setPen(cosmetic("#ffffff", Qt.PenStyle.SolidLine, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(centre, 15.5 * k, 15.5 * k)

    def _guides(self, p):
        t, b, s = self.template, self.project.bleed, self.project.safe
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(cosmetic("#e0344b", Qt.PenStyle.DashLine))
        p.drawRect(self.bleed_rect())
        p.setPen(cosmetic("#00a8c6", Qt.PenStyle.DotLine))
        for panel in t.panels:
            p.drawRect(t.safe_rect(panel, s))
        p.setPen(cosmetic("#d633c9", Qt.PenStyle.DashLine))
        for fx in t.folds:
            p.drawLine(QPointF(fx, -b), QPointF(fx, t.height + b))
        disc = disc_guide(t)
        if disc:
            # Where the CD sits when it's in the tray; only an on-screen guide, never printed.
            c = QPointF(*disc)
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            for d in (DISC, DISC_HUB, DISC_HOLE):
                p.setPen(cosmetic("#ffffff", Qt.PenStyle.SolidLine, 1))
                p.drawEllipse(c, d / 2, d / 2)
                p.setPen(cosmetic("#ff8c00", Qt.PenStyle.DashLine, 1))
                p.drawEllipse(c, d / 2, d / 2)
            p.restore()
        p.setPen(cosmetic("#ffffff"))          # trim line readable on light and dark art
        p.drawRect(t.trim_rect())
        p.setPen(cosmetic("#111111", Qt.PenStyle.DashLine))
        p.drawRect(t.trim_rect())
        f = QFont("Sans Serif")
        f.setPixelSize(100)
        p.setFont(f)
        p.setPen(QColor("#c8ccd2"))
        for panel in t.panels:
            p.save()
            # Spines are too narrow to label above; label them underneath instead.
            p.translate(panel.x + 0.5, t.height + b + 3.2 if panel.spine else -b - 1.2)
            p.scale(0.025, 0.025)
            p.drawText(QPointF(0, 0), panel.name)
            p.restore()

    # -------------------------------------------------------- snapping

    def snap_targets(self):
        t, b, s = self.template, self.project.bleed, self.project.safe
        xs = {-b, 0, t.width / 2, t.width, t.width + b}
        ys = {-b, 0, s, t.height / 2, t.height - s, t.height, t.height + b}
        for panel in t.panels:
            r = t.safe_rect(panel, s)
            xs |= {panel.x, panel.x + panel.w, panel.x + panel.w / 2, r.left(), r.right()}
        return xs, ys

    def snap(self, item, pos):
        if (QApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier
                or len(self.selectedItems()) > 1 or not self.views()):
            return pos
        tol = SNAP_PX / self.view_scale()
        r = item.mapRectToScene(QRectF(0, 0, item.layer.w, item.layer.h)).translated(pos - item.pos())
        xs, ys = self.snap_targets()

        def best(edges, targets):
            d = min(((tg - e) for e in edges for tg in targets), key=abs, default=0)
            return d if abs(d) <= tol else 0

        dx = best((r.left(), r.center().x(), r.right()), xs)
        dy = best((r.top(), r.center().y(), r.bottom()), ys)
        return pos + QPointF(dx, dy)


class PieceView(QGraphicsView):
    files_dropped = pyqtSignal(list, QPointF)
    nudged = pyqtSignal(float, float)
    paint_begin = pyqtSignal(QPointF)
    paint_move = pyqtSignal(QPointF)
    paint_end = pyqtSignal()
    color_picked = pyqtSignal(QColor)
    pick_hover = pyqtSignal(object)          # QColor under the picker, or None

    def __init__(self, scene):
        super().__init__(scene)
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform
                            | QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.tool = "select"
        self.brush_size = 4.0
        self._user_view = False          # once the user zooms/pans, stop auto-fitting
        self._pan = None
        self._painting = False

    def set_tool(self, tool, brush_size):
        self.tool, self.brush_size = tool, brush_size
        self.scene().tool = tool
        cross = tool in CROSS_TOOLS
        self.setDragMode(QGraphicsView.DragMode.NoDrag if cross
                         else QGraphicsView.DragMode.RubberBandDrag)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor if cross
                                  else Qt.CursorShape.ArrowCursor)
        if tool not in PAINT_TOOLS:
            self.scene().brush_cursor = None
        if tool != "picker":
            self.scene().pick_cursor = None
        self.scene().refresh_handles()
        self.scene().update()

    def fit(self):
        self.fitInView(self.scene().bleed_rect().adjusted(-8, -10, 8, 8),
                       Qt.AspectRatioMode.KeepAspectRatio)
        self.scene().refresh_handles()

    def showEvent(self, e):
        super().showEvent(e)
        if not self._user_view:
            self.fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self._user_view:
            self.fit()

    def wheelEvent(self, e):
        factor = 1.15 ** (e.angleDelta().y() / 120)
        zoom = self.transform().m11() * factor
        if 0.5 < zoom < 200:
            self._user_view = True
            self.scale(factor, factor)
            self.scene().refresh_handles()
            self._update_brush_cursor(e.position())

    # ---------------------------------------------------------- mouse

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.MiddleButton:
            self._pan = e.position()
            self._user_view = True
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            e.accept()
            return
        if self.tool == "picker" and e.button() == Qt.MouseButton.LeftButton:
            self.pick_color(e.position())
            e.accept()
            return
        if self.tool in PAINT_TOOLS and e.button() == Qt.MouseButton.LeftButton:
            if e.modifiers() & Qt.KeyboardModifier.AltModifier:
                self.pick_color(e.position())
            else:
                self._painting = True
                self.paint_begin.emit(self.mapToScene(e.position().toPoint()))
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position() - self._pan
            self._pan = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - round(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - round(d.y()))
            e.accept()
            return
        if self.tool == "picker":
            pos = self.mapToScene(e.position().toPoint())
            color = self.scene().sample(pos)
            self.scene().pick_cursor = (pos, color) if color is not None else None
            self.scene().update()
            self.pick_hover.emit(color)
            e.accept()
            return
        if self.tool in PAINT_TOOLS:
            self._update_brush_cursor(e.position())
            if self._painting:
                self.paint_move.emit(self.mapToScene(e.position().toPoint()))
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.MiddleButton and self._pan is not None:
            self._pan = None
            self.viewport().setCursor(Qt.CursorShape.CrossCursor if self.tool in CROSS_TOOLS
                                      else Qt.CursorShape.ArrowCursor)
            e.accept()
            return
        if self._painting and e.button() == Qt.MouseButton.LeftButton:
            self._painting = False
            self.paint_end.emit()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def leaveEvent(self, e):
        self.scene().brush_cursor = None
        self.scene().pick_cursor = None
        self.scene().update()
        super().leaveEvent(e)

    def _update_brush_cursor(self, pos):
        if self.tool in PAINT_TOOLS:
            self.scene().brush_cursor = (self.mapToScene(pos.toPoint()), self.brush_size / 2)
            self.scene().update()

    def pick_color(self, pos):
        color = self.scene().sample(self.mapToScene(pos.toPoint()))
        if color is not None:
            self.color_picked.emit(color)

    # ---------------------------------------------------------- keys / drops

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Space and not e.isAutoRepeat():
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            return
        step = 5.0 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 0.5
        moves = {Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0),
                 Qt.Key.Key_Up: (0, -step), Qt.Key.Key_Down: (0, step)}
        if k in moves and self.scene().selectedItems():
            self.nudged.emit(*moves[k])
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key.Key_Space and not e.isAutoRepeat():
            self.setDragMode(QGraphicsView.DragMode.NoDrag if self.tool in CROSS_TOOLS
                             else QGraphicsView.DragMode.RubberBandDrag)
            return
        super().keyReleaseEvent(e)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths, self.mapToScene(e.position().toPoint()))
            e.acceptProposedAction()
