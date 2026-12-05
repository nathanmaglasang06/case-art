"""Editing canvas: one scene per piece, in millimetres."""
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QApplication, QGraphicsItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView)

from .model import ImageLayer, TextLayer

PASTEBOARD = QColor("#3a3d42")
DIM = QColor(58, 61, 66, 190)
SNAP_PX = 7


def cosmetic(color, style=Qt.PenStyle.SolidLine):
    pen = QPen(QColor(color), 1, style)
    pen.setCosmetic(True)
    return pen


class Handle(QGraphicsRectItem):
    """Bottom-right resize grip. Shift = free aspect for images."""
    S = 10

    def __init__(self, parent):
        super().__init__(-self.S / 2, -self.S / 2, self.S, self.S, parent)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.setBrush(QColor("white"))
        self.setPen(cosmetic("#2d8cff"))
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setZValue(1e6)
        self.hide()

    def mousePressEvent(self, e):
        e.accept()

    def mouseMoveEvent(self, e):
        item = self.parentItem()
        pos = item.mapFromScene(e.scenePos())
        item.resize_to(pos.x(), pos.y(), bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))

    def mouseReleaseEvent(self, e):
        self.scene().committed.emit("")


class LayerItem(QGraphicsItem):
    def __init__(self, layer, project):
        super().__init__()
        self.layer, self.project = layer, project
        self._syncing = False
        F = QGraphicsItem.GraphicsItemFlag
        self.setFlags(F.ItemIsMovable | F.ItemIsSelectable | F.ItemSendsGeometryChanges)
        self.handle = Handle(self)
        self.sync()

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
        self.handle.setPos(L.w, L.h)
        self.handle.setVisible(self.isSelected() and not L.locked)
        self.update()

    def boundingRect(self):
        return QRectF(0, 0, self.layer.w, self.layer.h)

    def paint(self, p, option, widget=None):
        p.save()
        p.setOpacity(self.layer.opacity)
        self.layer.paint(p, self.project.assets, True)
        p.restore()
        if self.isSelected():
            p.setPen(cosmetic("#2d8cff", Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.boundingRect())

    def itemChange(self, change, value):
        C = QGraphicsItem.GraphicsItemChange
        if change == C.ItemPositionChange and not self._syncing and self.scene():
            return self.scene().snap(self, value)
        if change == C.ItemPositionHasChanged:
            self.layer.x, self.layer.y = self.pos().x(), self.pos().y()
        if change == C.ItemSelectedHasChanged:
            self.handle.setVisible(bool(value) and not self.layer.locked)
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self.scene():
            self.scene().committed.emit("")

    def resize_to(self, lx, ly, free):
        L = self.layer
        anchor = self.mapToScene(QPointF(0, 0))
        w, h = max(1.0, lx), max(1.0, ly)
        if isinstance(L, TextLayer):
            L.w = w
        elif isinstance(L, ImageLayer) and not free:
            aspect = L.w / L.h
            L.w, L.h = (w, w / aspect) if w / aspect >= h else (h * aspect, h)
        else:
            L.w, L.h = w, h
        self.sync()
        # Rotation is about the centre, which just moved: keep the top-left corner in place.
        d = anchor - self.mapToScene(QPointF(0, 0))
        L.x += d.x()
        L.y += d.y()
        self.sync()


class PieceScene(QGraphicsScene):
    committed = pyqtSignal(str)     # an edit finished; argument is a merge key ("" = none)

    def __init__(self, project, piece):
        super().__init__()
        self.project = project
        self.show_guides = True
        self.items_by_id = {}
        self.set_piece(piece)

    @property
    def template(self):
        return self.piece.template

    def set_piece(self, piece):
        self.piece = piece
        t, m = piece.template, 30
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

    def item_for(self, layer):
        return self.items_by_id.get(layer.id)

    def selected_layers(self):
        items = sorted(self.selectedItems(), key=lambda i: i.zValue())
        return [i.layer for i in items if isinstance(i, LayerItem)]

    def bleed_rect(self):
        return self.template.bleed_rect(self.project.bleed)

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
        if not self.show_guides:
            return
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
        tol = SNAP_PX / self.views()[0].transform().m11()
        r = item.sceneBoundingRect().translated(pos - item.pos())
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

    def __init__(self, scene):
        super().__init__(scene)
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform
                            | QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setAcceptDrops(True)
        self.setBackgroundBrush(PASTEBOARD)
        self._fitted = False

    def fit(self):
        self.fitInView(self.scene().bleed_rect().adjusted(-8, -10, 8, 8),
                       Qt.AspectRatioMode.KeepAspectRatio)

    def showEvent(self, e):
        super().showEvent(e)
        if not self._fitted:
            self._fitted = True
            self.fit()

    def wheelEvent(self, e):
        factor = 1.15 ** (e.angleDelta().y() / 120)
        zoom = self.transform().m11() * factor
        if 0.5 < zoom < 200:
            self.scale(factor, factor)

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
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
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
