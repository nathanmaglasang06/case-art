"""Image picker with thumbnails. Thumbnails load in background threads, so big folders
or huge photos never block the window. Uses the desktop's thumbnail cache when it's fresh."""
import hashlib
import os
from collections import OrderedDict
from pathlib import Path
from urllib.parse import quote

from PyQt6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QImageIOHandler, QImageReader, QKeySequence, QPainter, QPixmap, QShortcut
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                             QLineEdit, QListView, QListWidget, QListWidgetItem, QSlider,
                             QSplitter, QStyle, QToolButton, QVBoxLayout, QWidget)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif"}
THUMB = 256                     # size thumbnails are made at; the slider only scales down
PREVIEW = 520
INSERT_MM = 120.0               # for the "prints up to" hint: a full jewel case panel
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "thumbnails"
PATH_ROLE = Qt.ItemDataRole.UserRole
DIR_ROLE = Qt.ItemDataRole.UserRole + 1

_cache = OrderedDict()          # (path, mtime, size) -> QImage, shared between dialogs
_CACHE_MAX = 3000
_last_dir = None
_sort = 0                       # index into SORTS, remembered between dialogs
SORTS = ("Newest first", "Oldest first", "Name")


def _added(entry):
    """When a file arrived: its modified time. Saving, downloading and copying all set it.
    The change time would also catch files moved in, but a backup restore resets it on
    every file, which scrambles the order, so it isn't used."""
    try:
        return entry.stat().st_mtime
    except OSError:
        return 0


def _desktop_thumb(path, mtime):
    """A fresh thumbnail from the freedesktop cache (made by Nemo, Nautilus, ...), or None."""
    uri = "file://" + quote(str(path))
    name = hashlib.md5(uri.encode()).hexdigest() + ".png"
    for sub in ("x-large", "large", "normal"):
        f = CACHE_DIR / sub / name
        if f.is_file():
            img = QImage(str(f))
            if not img.isNull() and img.text("Thumb::MTime") == str(int(mtime)):
                return img
    return None


def load_image(path, size):
    """The image scaled to fit size x size, read at reduced size where the format allows."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)                  # respect camera EXIF rotation
    full = reader.size()
    if full.isValid() and (full.width() > size or full.height() > size):
        reader.setScaledSize(full.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio))
    img = reader.read()
    if img.isNull():                               # formats Qt can't read: try Pillow
        try:
            from PIL import Image, ImageOps
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im).convert("RGBA")
                im.thumbnail((size, size))
                data = im.tobytes("raw", "RGBA")
                img = QImage(data, im.width, im.height, QImage.Format.Format_RGBA8888).copy()
        except Exception:
            return QImage()
    return img


def image_info(path):
    """(width, height) in pixels without decoding the whole image, or None."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    s = reader.size()
    if s.isValid():
        try:
            rotated = bool(reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90)
        except Exception:
            rotated = False
        return (s.height(), s.width()) if rotated else (s.width(), s.height())
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


class _Signals(QObject):
    done = pyqtSignal(int, str, QImage)


class _Job(QRunnable):
    def __init__(self, gen, path, size, signals, use_desktop):
        super().__init__()
        self.gen, self.path, self.size, self.signals = gen, path, size, signals
        self.use_desktop = use_desktop

    def run(self):
        try:
            mtime = os.path.getmtime(self.path)
            img = _desktop_thumb(self.path, mtime) if self.use_desktop else None
            if img is None or max(img.width(), img.height()) < min(self.size, 200):
                img = load_image(self.path, self.size)
        except Exception:
            img = QImage()
        try:
            self.signals.done.emit(self.gen, self.path, img)
        except RuntimeError:            # the picker closed while this was loading
            pass


def _placeholder(size, colour="#3a3d42"):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(colour))
    p.drawRoundedRect(8, 8, size - 16, size - 16, 8, 8)
    p.end()
    return QIcon(pm)


class ImagePicker(QDialog):
    def __init__(self, parent=None, start_dir=None, title="Add images", multi=True):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1180, 760)
        self.gen = 0
        self.dir = None
        self.history = []
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(2, (os.cpu_count() or 4) - 1))
        self.signals = _Signals()
        self.signals.done.connect(self._thumb_done)
        self.items = {}                              # path -> list item, current folder only
        self.loading = _placeholder(THUMB)
        self.broken = _placeholder(THUMB, "#5a2a30")

        # --- top bar: back, up, path
        top = QHBoxLayout()
        st = self.style()
        self.back_btn = QToolButton(icon=st.standardIcon(QStyle.StandardPixmap.SP_ArrowBack))
        self.back_btn.setToolTip("Back")
        self.back_btn.clicked.connect(self.go_back)
        up = QToolButton(icon=st.standardIcon(QStyle.StandardPixmap.SP_ArrowUp))
        up.setToolTip("Up a folder (Backspace)")
        up.clicked.connect(self.go_up)
        self.path_edit = QLineEdit()
        self.path_edit.returnPressed.connect(lambda: self.navigate(self.path_edit.text()))
        self.filter_edit = QLineEdit(placeholderText="Filter by name…")
        self.filter_edit.setMaximumWidth(220)
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.sort_box = QComboBox()
        self.sort_box.addItems(SORTS)
        self.sort_box.setCurrentIndex(_sort)
        self.sort_box.setToolTip("Newest = most recently saved, downloaded or copied")
        self.sort_box.currentIndexChanged.connect(self._sort_changed)
        for w in (self.back_btn, up):
            top.addWidget(w)
        top.addWidget(self.path_edit, 1)
        top.addWidget(self.sort_box)
        top.addWidget(self.filter_edit)

        # --- places
        self.places = QListWidget()
        self.places.setMaximumWidth(190)
        home = Path.home()
        folder_icon = st.standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        places = [("Home", home)]
        for name in ("Pictures", "Downloads", "Desktop", "Documents", "Photos"):
            if (home / name).is_dir():
                places.append((name, home / name))
        if start_dir and Path(start_dir).is_dir() and Path(start_dir) not in [p for _, p in places]:
            places.insert(0, ("Project folder", Path(start_dir)))
        if _last_dir and Path(_last_dir).is_dir() and Path(_last_dir) not in [p for _, p in places]:
            places.insert(0, ("Last used", Path(_last_dir)))
        for name, path in places:
            it = QListWidgetItem(folder_icon, name)
            it.setData(PATH_ROLE, str(path))
            it.setToolTip(str(path))
            self.places.addItem(it)
        self.places.itemClicked.connect(lambda it: self.navigate(it.data(PATH_ROLE)))

        # --- thumbnail grid
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setWordWrap(True)
        self.grid.setUniformItemSizes(True)
        self.grid.setSpacing(6)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if multi
                                   else QAbstractItemView.SelectionMode.SingleSelection)
        self.grid.itemDoubleClicked.connect(self._activated)
        self.grid.itemSelectionChanged.connect(self._selection_changed)

        # --- preview
        side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        self.preview = QLabel("Select an image to preview it")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(280, 280)
        self.preview.setStyleSheet("background:#2b2e33; color:#9aa0a8; border-radius:6px;")
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.TextFormat.RichText)
        sv.addWidget(self.preview, 1)
        sv.addWidget(self.info)
        self._preview_path = None

        split = QSplitter()
        split.addWidget(self.places)
        split.addWidget(self.grid)
        split.addWidget(side)
        split.setStretchFactor(1, 1)
        split.setSizes([170, 680, 330])

        # --- bottom: size slider, count, buttons
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("Thumbnail size"))
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(64, THUMB)
        self.size_slider.setValue(150)
        self.size_slider.setMaximumWidth(180)
        self.size_slider.valueChanged.connect(self._set_thumb_size)
        bottom.addWidget(self.size_slider)
        self.count = QLabel()
        bottom.addWidget(self.count, 1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open
                                        | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        bottom.addWidget(self.buttons)

        v = QVBoxLayout(self)
        v.addLayout(top)
        v.addWidget(split, 1)
        v.addLayout(bottom)

        QShortcut(QKeySequence(Qt.Key.Key_Backspace), self.grid, self.go_up)
        self._set_thumb_size(self.size_slider.value())
        start = _last_dir or start_dir or str(Path.home())
        self.navigate(start if Path(start).is_dir() else str(Path.home()), remember=False)

    # ------------------------------------------------------------ navigation

    def navigate(self, path, remember=True):
        p = Path(path).expanduser()
        if p.is_file():
            p = p.parent
        if not p.is_dir():
            self.path_edit.setText(str(self.dir or ""))
            return
        if remember and self.dir and p != self.dir:
            self.history.append(self.dir)
        self.dir = p
        self.back_btn.setEnabled(bool(self.history))
        self.path_edit.setText(str(p))
        self.filter_edit.clear()
        self._load_folder()

    def go_up(self):
        if self.dir and self.dir.parent != self.dir:
            self.navigate(str(self.dir.parent))

    def go_back(self):
        if self.history:
            self.navigate(str(self.history.pop()), remember=False)
            self.back_btn.setEnabled(bool(self.history))

    def _load_folder(self):
        self.gen += 1
        self.pool.clear()                     # drop queued thumbnails for the old folder
        self.grid.clear()
        self.items = {}
        try:
            entries = [e for e in os.scandir(self.dir) if not e.name.startswith(".")]
        except OSError as e:
            self.count.setText(f"Can't read this folder: {e.strerror}")
            return
        dirs, images = [], []
        for e in entries:
            try:
                if e.is_dir():
                    dirs.append(e)
                elif Path(e.name).suffix.lower() in IMAGE_EXTS:
                    images.append(e)
            except OSError:
                continue
        key = lambda e: e.name.lower()
        folder_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        if self.sort_box.currentIndex() == 2:
            images.sort(key=key)
        else:
            images.sort(key=_added, reverse=self.sort_box.currentIndex() == 0)
        for e in sorted(dirs, key=key):
            it = QListWidgetItem(folder_icon, e.name)
            it.setData(PATH_ROLE, e.path)
            it.setData(DIR_ROLE, True)
            it.setToolTip(e.path)
            self.grid.addItem(it)
        for e in images:
            it = QListWidgetItem(e.name)
            it.setData(PATH_ROLE, e.path)
            it.setToolTip(e.name)
            self.grid.addItem(it)
            self.items[e.path] = it
            try:
                ck = (e.path, e.stat().st_mtime, THUMB)
            except OSError:
                ck = None
            if ck in _cache:
                _cache.move_to_end(ck)
                it.setIcon(QIcon(QPixmap.fromImage(_cache[ck])))
            else:
                it.setIcon(self.loading)
                self.pool.start(_Job(self.gen, e.path, THUMB, self.signals, True))
        n = len(images)
        self.count.setText(f"{n} image{'s' * (n != 1)}" + (f", {len(dirs)} folders" if dirs else ""))
        self._selection_changed()

    def _sort_changed(self, i):
        global _sort
        _sort = i
        keep = self.selected_paths()
        text = self.filter_edit.text()
        self._load_folder()
        self.filter_edit.setText(text)
        for path in keep:
            if path in self.items:
                self.items[path].setSelected(True)
        if keep and keep[0] in self.items:
            self.grid.scrollToItem(self.items[keep[0]])

    def _thumb_done(self, gen, path, img):
        if gen == -1:                                    # a full-size preview
            if path == self._preview_path and not img.isNull():
                self._show_preview(img)
            return
        if gen != self.gen:
            return
        it = self.items.get(path)
        if it is None:
            return
        if img.isNull():
            it.setIcon(self.broken)
            it.setToolTip(f"{Path(path).name}\n(couldn't read this image)")
            return
        try:
            _cache[(path, os.path.getmtime(path), THUMB)] = img
            while len(_cache) > _CACHE_MAX:
                _cache.popitem(last=False)
        except OSError:
            pass
        it.setIcon(QIcon(QPixmap.fromImage(img)))

    def _set_thumb_size(self, s):
        self.grid.setIconSize(QSize(s, s))
        self.grid.setGridSize(QSize(s + 24, s + 44))

    def _apply_filter(self, text):
        t = text.lower().strip()
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    # ------------------------------------------------------------ selection / preview

    def selected_paths(self):
        return [it.data(PATH_ROLE) for it in self.grid.selectedItems() if not it.data(DIR_ROLE)]

    def _selection_changed(self):
        paths = self.selected_paths()
        self.buttons.button(QDialogButtonBox.StandardButton.Open).setEnabled(bool(paths))
        if len(paths) != 1:
            self._preview_path = None
            self.preview.setPixmap(QPixmap())
            self.preview.setText(f"{len(paths)} images selected" if paths
                                 else "Select an image to preview it")
            self.info.setText("")
            return
        path = paths[0]
        self._preview_path = path
        cached = self.items.get(path)
        if cached is not None and not cached.icon().isNull():
            self.preview.setPixmap(cached.icon().pixmap(THUMB, THUMB))   # quick, then sharpen
        job = _Job(-1, path, PREVIEW, self.signals, False)
        self.pool.start(job, priority=1)
        self._show_info(path)

    def _show_preview(self, img):
        pm = QPixmap.fromImage(img).scaled(self.preview.size() - QSize(12, 12),
                                           Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
        self.preview.setPixmap(pm)

    def _show_info(self, path):
        name = Path(path).name
        try:
            kb = os.path.getsize(path) / 1024
            size = f"{kb / 1024:.1f} MB" if kb > 1024 else f"{kb:.0f} KB"
        except OSError:
            size = "?"
        dims = image_info(path)
        if not dims:
            self.info.setText(f"<b>{name}</b><br>{size}")
            return
        w, h = dims
        # How well it fills a full 120 mm panel at print resolution.
        dpi = min(w, h) / (INSERT_MM / 25.4)
        colour = "#2e9d4f" if dpi >= 300 else "#e08a00" if dpi >= 200 else "#d6334a"
        sharp_mm = min(w, h) / 300 * 25.4
        self.info.setText(
            f"<b>{name}</b><br>{w} × {h} px · {size}<br>"
            f"Across a full 120 mm panel: <span style='color:{colour}'><b>{dpi:.0f} DPI</b></span><br>"
            f"Sharp (300 DPI) up to {sharp_mm:.0f} mm on its short side")

    # ------------------------------------------------------------ accept

    def _activated(self, it):
        if it.data(DIR_ROLE):
            self.navigate(it.data(PATH_ROLE))
        else:
            self._accept()

    def _accept(self):
        if self.selected_paths():
            global _last_dir
            _last_dir = str(self.dir)
            self.accept()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.grid.hasFocus():
            sel = self.grid.selectedItems()
            if len(sel) == 1 and sel[0].data(DIR_ROLE):
                self.navigate(sel[0].data(PATH_ROLE))
                return
            self._accept()
            return
        super().keyPressEvent(e)

    def done(self, r):
        self.gen += 1
        self.pool.clear()
        super().done(r)


def get_images(parent=None, start_dir=None, title="Add images", multi=True):
    """Show the picker; returns the chosen paths ([] if cancelled)."""
    dlg = ImagePicker(parent, start_dir, title, multi)
    return dlg.selected_paths() if dlg.exec() == QDialog.DialogCode.Accepted else []
