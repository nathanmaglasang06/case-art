"""Side panels: layer list and properties of the selected layer."""
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFontComboBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
    QScrollArea, QToolButton, QVBoxLayout, QWidget)

from .model import DrawLayer, ImageLayer, RectLayer, TextLayer

ICONS = {"image": "▣", "text": "T", "rect": "■", "paint": "✎"}


class LayersPanel(QWidget):
    selection_changed = pyqtSignal(list)            # layer ids
    renamed = pyqtSignal(str, str)                  # id, name
    visibility_changed = pyqtSignal(str, bool)
    action = pyqtSignal(str)                        # up/down/duplicate/delete/lock

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QLabel("<b>Layers</b> (top first)"))
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self._sel)
        self.list.itemChanged.connect(self._changed)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        for key, text, tip in (("up", "▲", "Bring forward"), ("down", "▼", "Send backward"),
                               ("duplicate", "⧉", "Duplicate"), ("lock", "🔒", "Lock / unlock"),
                               ("delete", "✕", "Delete")):
            b = QToolButton(text=text, toolTip=tip)
            b.clicked.connect(lambda _=False, k=key: self.action.emit(k))
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self._quiet = False

    def set_layers(self, layers, selected_ids):
        self._quiet = True
        self.list.clear()
        for layer in reversed(layers):
            label = f"{ICONS.get(layer.kind, '?')}  {layer.name}" + ("  🔒" if layer.locked else "")
            it = QListWidgetItem(label)
            it.setData(Qt.ItemDataRole.UserRole, layer.id)
            it.setData(Qt.ItemDataRole.UserRole + 1, layer.name)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            it.setCheckState(Qt.CheckState.Checked if layer.visible else Qt.CheckState.Unchecked)
            self.list.addItem(it)
            it.setSelected(layer.id in selected_ids)
        self._quiet = False

    def select_ids(self, ids):
        self._quiet = True
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setSelected(it.data(Qt.ItemDataRole.UserRole) in ids)
        self._quiet = False

    def _sel(self):
        if not self._quiet:
            self.selection_changed.emit(
                [it.data(Qt.ItemDataRole.UserRole) for it in self.list.selectedItems()])

    def _changed(self, it):
        if self._quiet:
            return
        lid = it.data(Qt.ItemDataRole.UserRole)
        text = it.text()
        old = it.data(Qt.ItemDataRole.UserRole + 1)
        # Editing shows the decorated label; strip the icon/lock before saving the name.
        name = text.split("  ", 1)[-1].replace("  🔒", "").strip() if "  " in text else text.strip()
        if name and name != old:
            self.renamed.emit(lid, name)
        self.visibility_changed.emit(lid, it.checkState() == Qt.CheckState.Checked)


def dspin(value, lo, hi, step, dec, suffix, cb):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setSuffix(suffix)
    s.setValue(value)
    s.setKeyboardTracking(False)
    s.valueChanged.connect(cb)
    return s


class ColorButton(QWidget):
    """Colour swatch (opens a colour dialog) plus a pipette that takes the colour off the canvas."""
    picker = None            # set by the main window: picker(callback) starts a canvas pick

    def __init__(self, value, cb):
        super().__init__()
        self.cb = cb
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.btn = QPushButton()
        self.btn.clicked.connect(self._dialog)
        self.pip = QToolButton()
        self.pip.setText("⌖")
        self.pip.setToolTip("Pick this colour from the canvas (I)")
        self.pip.clicked.connect(self._canvas)
        lay.addWidget(self.btn, 1)
        lay.addWidget(self.pip)
        self.set(value)

    def set(self, value):
        self.value = value
        fg = "#000" if QColor(value).lightness() > 128 else "#fff"
        self.btn.setText(value)
        self.btn.setStyleSheet(f"background:{value}; color:{fg}; padding:3px;")

    def _choose(self, value):
        self.set(value)
        self.cb(value)

    def _dialog(self):
        c = QColorDialog.getColor(QColor(self.value), self, "Colour")
        if c.isValid():
            self._choose(c.name())

    def _canvas(self):
        if ColorButton.picker:
            ColorButton.picker(self._choose)


class PropertiesPanel(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.layer = None
        self.lock_aspect = True
        self.setWidgetResizable(True)
        self._timer = QTimer(self, singleShot=True, interval=0, timeout=self.refresh)
        self.refresh()

    def set_layer(self, layer):
        self.layer = layer
        self.refresh_later()

    def refresh_later(self):
        # Rebuilding deletes widgets; never do that inside one of their own signals.
        self._timer.start()

    def _set(self, **vals):
        self.win.apply(self.layer, **vals)

    def refresh(self):
        w = QWidget()
        outer = QVBoxLayout(w)
        L = self.layer
        if L is None or L not in self.win.current_piece().layers:
            self.layer = None
            outer.addWidget(QLabel("Select a layer to edit it.\n\nDrop image files onto the "
                                   "canvas, or use Insert."))
            outer.addStretch()
            self.setWidget(w)
            return

        form = QFormLayout()
        outer.addLayout(form)
        name = QLineEdit(L.name)
        name.editingFinished.connect(lambda: self._set(name=name.text().strip() or L.name))
        form.addRow("Name", name)

        # ---- geometry
        self.sx = dspin(L.x, -500, 500, 0.5, 2, " mm", lambda v: self._set(x=v))
        self.sy = dspin(L.y, -500, 500, 0.5, 2, " mm", lambda v: self._set(y=v))
        form.addRow("X", self.sx)
        form.addRow("Y", self.sy)
        self.sw = dspin(L.w, 1, 1000, 0.5, 2, " mm", self._width)
        form.addRow("Width", self.sw)
        if isinstance(L, TextLayer):
            form.addRow("Height", QLabel(f"{L.h:.2f} mm (from text)"))
        else:
            self.sh = dspin(L.h, 1, 1000, 0.5, 2, " mm", self._height)
            form.addRow("Height", self.sh)
        if isinstance(L, ImageLayer):
            lock = QCheckBox("Keep proportions", checked=self.lock_aspect)
            lock.toggled.connect(lambda v: setattr(self, "lock_aspect", v))
            form.addRow("", lock)
        rot = QHBoxLayout()
        rs = dspin(L.rotation, -360, 360, 1, 1, "°", lambda v: self._set(rotation=v))
        rot.addWidget(rs)
        for text, delta in (("↺90", -90), ("↻90", 90)):
            b = QToolButton(text=text)
            b.clicked.connect(lambda _=False, d=delta: rs.setValue(((L.rotation + d + 180) % 360) - 180))
            rot.addWidget(b)
        form.addRow("Rotation", rot)
        form.addRow("Opacity", dspin(L.opacity * 100, 0, 100, 5, 0, " %",
                                     lambda v: self._set(opacity=v / 100)))

        if isinstance(L, TextLayer):
            outer.addWidget(self._text_box(L))
        elif isinstance(L, ImageLayer):
            outer.addWidget(self._image_box(L))
        elif isinstance(L, RectLayer):
            outer.addWidget(self._rect_box(L))
        elif isinstance(L, DrawLayer):
            outer.addWidget(self._paint_box(L))
        outer.addWidget(self._align_box(L))
        outer.addStretch()
        self.setWidget(w)

    def _width(self, v):
        L = self.layer
        if isinstance(L, ImageLayer) and self.lock_aspect:
            h = v * L.h / L.w
            self.sh.blockSignals(True)
            self.sh.setValue(h)
            self.sh.blockSignals(False)
            self._set(w=v, h=h)
        else:
            self._set(w=v)

    def _height(self, v):
        L = self.layer
        if isinstance(L, ImageLayer) and self.lock_aspect:
            w = v * L.w / L.h
            self.sw.blockSignals(True)
            self.sw.setValue(w)
            self.sw.blockSignals(False)
            self._set(w=w, h=v)
        else:
            self._set(h=v)

    def _text_box(self, L):
        box = QGroupBox("Text")
        f = QFormLayout(box)
        edit = QPlainTextEdit(L.text)
        edit.setFixedHeight(90)
        edit.textChanged.connect(lambda: self._set(text=edit.toPlainText()))
        f.addRow(edit)
        font = QFontComboBox()
        font.setCurrentFont(QFont(L.family))
        font.currentFontChanged.connect(lambda fn: self._set(family=fn.family()))
        f.addRow("Font", font)
        f.addRow("Size", dspin(L.size, 3, 300, 0.5, 1, " pt", lambda v: self._set(size=v)))
        style = QHBoxLayout()
        for attr, label in (("bold", "Bold"), ("italic", "Italic")):
            c = QCheckBox(label, checked=bool(getattr(L, attr)))
            c.toggled.connect(lambda v, a=attr: self._set(**{a: v}))
            style.addWidget(c)
        f.addRow("Style", style)
        align = QComboBox()
        align.addItems(["left", "center", "right"])
        align.setCurrentText(L.align)
        align.currentTextChanged.connect(lambda v: self._set(align=v))
        f.addRow("Align", align)
        f.addRow("Letter spacing", dspin(L.spacing, 50, 400, 5, 0, " %",
                                         lambda v: self._set(spacing=v)))
        f.addRow("Colour", ColorButton(L.color, lambda v: self._set(color=v)))
        return box

    def _image_box(self, L):
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        assets = self.win.project.assets

        info = QGroupBox("Image")
        f = QFormLayout(info)
        vw, vh = L.visible_px(assets)
        dpi = L.dpi(assets)
        colour = "#2e7d32" if dpi >= 300 else "#b26a00" if dpi >= 200 else "#c62828"
        f.addRow("Pixels used", QLabel(f"{vw:.0f} × {vh:.0f}"))
        f.addRow("Print DPI", QLabel(f"<span style='color:{colour}'><b>{dpi:.0f}</b></span>"
                                     "  (300 ideal)"))
        v.addWidget(info)

        crop = QGroupBox("Crop and flip")
        g = QVBoxLayout(crop)
        row = QHBoxLayout()
        item = self.win.scene().item_for(L)
        cb = QPushButton("Crop (C)")
        cb.setCheckable(True)
        cb.setChecked(bool(item and item.cropping))
        cb.setToolTip("Drag the handles to trim the picture. Double-click the image also toggles it.")
        cb.toggled.connect(lambda on: self.win.set_crop_mode(L, on))
        row.addWidget(cb)
        reset = QPushButton("Reset crop")
        reset.clicked.connect(lambda: self.win.reset_crop(L))
        row.addWidget(reset)
        g.addLayout(row)
        square = QPushButton("Crop to square (Shift+C)")
        square.setToolTip("Trim the longer side equally from both ends so the picture is a perfect square.")
        square.clicked.connect(lambda: self.win.crop_square(L))
        g.addWidget(square)
        row = QHBoxLayout()
        for attr, label in (("flip", "Mirror ↔"), ("flip_v", "Flip ↕")):
            c = QCheckBox(label, checked=bool(getattr(L, attr)))
            c.toggled.connect(lambda on, a=attr: self._set(**{a: on}))
            row.addWidget(c)
        g.addLayout(row)
        v.addWidget(crop)

        adj = QGroupBox("Adjust")
        f = QFormLayout(adj)
        for attr, label, lo, hi, step, dec, suffix in (
                ("brightness", "Brightness", 0, 3, 0.05, 2, ""),
                ("contrast", "Contrast", 0, 3, 0.05, 2, ""),
                ("saturation", "Saturation", 0, 3, 0.05, 2, ""),
                ("hue", "Hue shift", -180, 180, 5, 0, "°"),
                ("blur", "Blur", 0, 20, 0.1, 1, " mm"),
                ("sharpen", "Sharpen", 0, 3, 0.1, 1, "")):
            f.addRow(label, dspin(getattr(L, attr), lo, hi, step, dec, suffix,
                                  lambda val, a=attr: self._set(**{a: val})))
        row = QHBoxLayout()
        for attr, label in (("grayscale", "B&W"), ("sepia", "Sepia"), ("invert", "Invert")):
            c = QCheckBox(label, checked=bool(getattr(L, attr)))
            c.toggled.connect(lambda on, a=attr: self._set(**{a: on}))
            row.addWidget(c)
        f.addRow("Effects", row)
        reset = QPushButton("Reset adjustments")
        reset.clicked.connect(lambda: (self._set(**{a: ImageLayer.DEFAULTS[a]
                                                    for a in ImageLayer.ADJUST_FIELDS}),
                                       self.refresh_later()))
        f.addRow(reset)
        v.addWidget(adj)
        return box

    def _paint_box(self, L):
        box = QGroupBox("Paint layer")
        f = QFormLayout(box)
        f.addRow("Strokes", QLabel(str(len(L.strokes))))
        f.addRow(QLabel("Use the Brush (B) and Eraser (E) tools to paint on this layer. "
                        "Alt-click or the Picker (I) takes a colour from the canvas."))
        clear = QPushButton("Clear all strokes")
        clear.clicked.connect(lambda: (self._set(strokes=[]), self.refresh_later()))
        f.addRow(clear)
        return box

    def _rect_box(self, L):
        box = QGroupBox("Shape")
        f = QFormLayout(box)
        fill = QCheckBox("Fill", checked=bool(L.fill_on))
        fill.toggled.connect(lambda v: self._set(fill_on=v))
        f.addRow(fill, ColorButton(L.fill, lambda v: self._set(fill=v)))
        f.addRow("Outline", ColorButton(L.stroke, lambda v: self._set(stroke=v)))
        f.addRow("Outline width", dspin(L.stroke_w, 0, 20, 0.1, 2, " mm",
                                        lambda v: self._set(stroke_w=v)))
        f.addRow("Corner radius", dspin(L.radius, 0, 60, 0.5, 1, " mm",
                                        lambda v: self._set(radius=v)))
        e = QCheckBox("Ellipse", checked=bool(L.ellipse))
        e.toggled.connect(lambda v: self._set(ellipse=v))
        f.addRow("", e)
        return box

    def _align_box(self, L):
        box = QGroupBox("Place on panel")
        v = QVBoxLayout(box)
        t = self.win.current_piece().template
        combo = QComboBox()
        combo.addItems([f"{p.name} ({p.w:g} mm)" for p in t.panels] + ["Whole piece"])
        combo.setCurrentIndex(self.win.align_panel if self.win.align_panel <= len(t.panels) else 0)
        combo.currentIndexChanged.connect(lambda i: setattr(self.win, "align_panel", i))
        v.addWidget(combo)
        row = QHBoxLayout()
        buttons = [("Centre ↔", "h"), ("Centre ↕", "v")]
        if not isinstance(L, TextLayer):
            buttons.append(("Cover + bleed", "cover"))
        for text, how in buttons:
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, h=how: self.win.align(L, combo.currentIndex(), h))
            row.addWidget(b)
        v.addLayout(row)
        return box
