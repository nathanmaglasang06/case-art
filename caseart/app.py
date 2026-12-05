"""Case Art main window."""
import sys
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QColor, QDesktopServices, QKeySequence
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QMainWindow, QMessageBox, QSplitter, QTabWidget,
    QStackedWidget, QToolBar)

from .canvas import PieceScene, PieceView
from .export import export_pdf, export_png, export_test_page, preflight
from .model import ImageLayer, Piece, Project, RectLayer, TextLayer
from .panels import LayersPanel, PropertiesPanel
from .home import HomePage, add_recent
from .templates import load_templates

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.tif *.tiff *.bmp *.gif)"
PROJECT_FILTER = "Case Art project (*.caseart)"


class MainWindow(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.templates = load_templates()
        self.align_panel = 0
        self.history, self.hidx, self.last_key = [], 0, None
        self.project, self.path = None, None
        self.resize(1400, 880)

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self.on_tab)
        self.layers = LayersPanel()
        self.layers.selection_changed.connect(self.on_list_selection)
        self.layers.renamed.connect(lambda lid, n: self.apply(self.layer_by_id(lid), name=n))
        self.layers.visibility_changed.connect(
            lambda lid, v: self.apply(self.layer_by_id(lid), visible=v))
        self.layers.action.connect(self.layer_action)
        self.props = PropertiesPanel(self)

        side = QSplitter(Qt.Orientation.Vertical)
        side.addWidget(self.layers)
        side.addWidget(self.props)
        side.setSizes([260, 600])
        main = QSplitter()
        main.addWidget(self.tabs)
        main.addWidget(side)
        main.setStretchFactor(0, 1)
        main.setSizes([1060, 340])
        self.home = HomePage(self.templates)
        self.home.create.connect(self.create_project)
        self.home.open_file.connect(lambda p: self.open_path(p) if p else self.open_project())
        self.home.back.connect(self.show_editor)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.home)
        self.stack.addWidget(main)
        self.setCentralWidget(self.stack)
        self.build_menus()

        self.show_home()
        if path:
            self.open_path(path)

    # ------------------------------------------------------------ menus

    def act(self, menu, text, slot, shortcut=None, toolbar=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(slot)
        menu.addAction(a)
        if toolbar:
            toolbar.addAction(a)
        return a

    def build_menus(self):
        mb = self.menuBar()
        tb = self.toolbar = QToolBar("Tools")
        tb.setMovable(False)
        self.addToolBar(tb)
        S = QKeySequence.StandardKey

        m = mb.addMenu("&File")
        self.act(m, "New… (home screen)", self.show_home, S.New)
        self.act(m, "Open…", self.open_project, S.Open)
        self.editor_actions = [
            self.act(m, "Save", self.save, S.Save),
            self.act(m, "Save as…", self.save_as, S.SaveAs)]
        m.addSeparator()
        self.editor_actions += [
            self.act(m, "Export PDF for printing…", self.export_pdf, "Ctrl+P", tb),
            self.act(m, "Export PNGs (300 DPI)…", self.export_pngs, "Ctrl+Shift+E")]
        self.act(m, "Printer test page…", self.export_test)
        m.addSeparator()
        self.act(m, "Quit", self.close, S.Quit)
        tb.addSeparator()

        self.editor_menus = []
        m = mb.addMenu("&Edit")
        self.editor_menus.append(m)
        self.act(m, "Undo", self.undo, S.Undo)
        self.act(m, "Redo", self.redo, S.Redo)
        m.addSeparator()
        self.act(m, "Paste image", self.paste, S.Paste)
        self.act(m, "Duplicate", lambda: self.layer_action("duplicate"), "Ctrl+D")
        self.act(m, "Delete", lambda: self.layer_action("delete"), S.Delete)
        self.act(m, "Bring forward", lambda: self.layer_action("up"), "Ctrl+]")
        self.act(m, "Send backward", lambda: self.layer_action("down"), "Ctrl+[")

        m = mb.addMenu("&Insert")
        self.editor_menus.append(m)
        self.act(m, "Image…", self.insert_image, "Ctrl+I", tb)
        self.act(m, "Text", self.insert_text, "Ctrl+T", tb)
        self.act(m, "Spine text", self.insert_spine_text, None, tb)
        self.act(m, "Rectangle", self.insert_rect, "Ctrl+R", tb)
        self.act(m, "Background colour", self.insert_background, None, tb)

        m = mb.addMenu("&Pieces")
        self.editor_menus.append(m)
        self.act(m, "Add piece…", self.add_piece)
        self.act(m, "Remove this piece", self.remove_piece)
        self.act(m, "About this piece", self.piece_info)

        m = mb.addMenu("&View")
        self.editor_actions += [
            self.act(m, "Fit to window", lambda: self.view().fit(), "Ctrl+0"),
            self.act(m, "Show / hide guides", self.toggle_guides, "Ctrl+;")]
        m.addSeparator()
        self.act(m, "Help", self.help, S.HelpContents)

    # ------------------------------------------------------------ project / tabs

    def show_home(self):
        self.home.set_can_go_back(self.project is not None)
        self.stack.setCurrentWidget(self.home)
        self.set_editing(False)
        self.setWindowTitle("Case Art")

    def show_editor(self):
        self.stack.setCurrentIndex(1)
        self.set_editing(True)
        self.update_title()
        if self.tabs.count():
            self.view().setFocus()

    def set_editing(self, on):
        self.toolbar.setVisible(on)
        for a in self.editor_actions:
            a.setEnabled(on)
        for m in self.editor_menus:
            m.menuAction().setEnabled(on)
            for a in m.actions():
                a.setEnabled(on)

    def create_project(self, template_ids):
        if not self.maybe_save():
            return
        self.set_project(Project([self.templates[tid] for tid in template_ids]), None)

    def set_project(self, project, path):
        self.project, self.path = project, path
        self.history, self.hidx, self.last_key = [project.state()], 0, None
        self.saved_state = project.state()
        self.rebuild_tabs()
        self.show_editor()

    def rebuild_tabs(self, index=0):
        self.tabs.blockSignals(True)
        while self.tabs.count():
            w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            w.deleteLater()
        for piece in self.project.pieces:
            scene = PieceScene(self.project, piece)
            scene.committed.connect(lambda key: self.commit(key or None))
            scene.selectionChanged.connect(self.on_scene_selection)
            view = PieceView(scene)
            view.files_dropped.connect(self.drop_files)
            view.nudged.connect(self.nudge)
            self.tabs.addTab(view, piece.template.name)
        self.tabs.setCurrentIndex(min(index, self.tabs.count() - 1))
        self.tabs.blockSignals(False)
        self.on_tab()

    def view(self):
        return self.tabs.currentWidget()

    def scene(self):
        return self.view().scene()

    def current_piece(self):
        return self.scene().piece

    def layer_by_id(self, lid):
        return next((l for l in self.current_piece().layers if l.id == lid), None)

    def on_tab(self, *_):
        if self.tabs.count():
            self.refresh_layers()
            self.on_scene_selection()

    def update_title(self):
        if self.project is None:
            return
        name = Path(self.path).name if self.path else "Untitled"
        mod = " *" if self.project.state() != self.saved_state else ""
        self.setWindowTitle(f"{name}{mod} — Case Art")

    # ------------------------------------------------------------ selection

    def refresh_layers(self):
        scene = self.scene()
        self.layers.set_layers(self.current_piece().layers,
                               {l.id for l in scene.selected_layers()})

    def on_scene_selection(self):
        sel = self.scene().selected_layers()
        self.layers.select_ids({l.id for l in sel})
        self.props.set_layer(sel[0] if len(sel) == 1 else None)

    def on_list_selection(self, ids):
        scene = self.scene()
        scene.blockSignals(True)
        for item in scene.items_by_id.values():
            item.setSelected(item.layer.id in ids)
        scene.blockSignals(False)
        sel = scene.selected_layers()
        self.props.set_layer(sel[0] if len(sel) == 1 else None)

    # ------------------------------------------------------------ undo

    def commit(self, key=None, refresh_props=True):
        s = self.project.state()
        if s != self.history[self.hidx]:
            del self.history[self.hidx + 1:]
            if key and key == self.last_key and self.hidx > 0:
                self.history[self.hidx] = s          # merge e.g. a run of spinbox steps
            else:
                self.history.append(s)
                self.hidx += 1
            self.last_key = key
        self.update_title()
        QTimer.singleShot(0, self.refresh_layers)   # may be called from the list's own signal
        if refresh_props:
            self.props.refresh_later()

    def restore(self, s):
        selected = {l.id for l in self.scene().selected_layers()}
        count = len(self.project.pieces)
        self.project.set_state(s)
        self.last_key = None
        if len(self.project.pieces) != count:
            self.rebuild_tabs(self.tabs.currentIndex())
        else:
            for i in range(self.tabs.count()):
                self.tabs.widget(i).scene().set_piece(self.project.pieces[i])
            self.scene().rebuild(selected)
        self.refresh_layers()
        self.on_scene_selection()
        self.update_title()

    def undo(self):
        if self.hidx > 0:
            self.hidx -= 1
            self.restore(self.history[self.hidx])

    def redo(self):
        if self.hidx < len(self.history) - 1:
            self.hidx += 1
            self.restore(self.history[self.hidx])

    # ------------------------------------------------------------ layer edits

    def apply(self, layer, **vals):
        """Set layer attributes from the panels."""
        if layer is None:
            return
        changed = {k: v for k, v in vals.items() if getattr(layer, k) != v}
        if not changed:
            return
        for k, v in changed.items():
            setattr(layer, k, v)
        item = self.scene().item_for(layer)
        if item:
            item.sync()
        self.commit(f"{layer.id}.{','.join(sorted(changed))}", refresh_props=False)

    def add_layer(self, layer, bottom=False):
        piece = self.current_piece()
        if bottom:
            piece.layers.insert(0, layer)
        else:
            piece.layers.append(layer)
        self.scene().rebuild({layer.id})
        self.commit()
        self.view().setFocus()

    def layer_action(self, what):
        piece, scene = self.current_piece(), self.scene()
        sel = scene.selected_layers()
        if not sel:
            return
        ids = {l.id for l in sel}
        layers = piece.layers
        if what == "delete":
            piece.layers = [l for l in layers if l.id not in ids]
            ids = set()
        elif what == "duplicate":
            ids = set()
            for l in sel:
                c = l.clone()
                c.x += 3
                c.y += 3
                c.name = l.name + " copy"
                layers.insert(layers.index(l) + 1, c)
                ids.add(c.id)
        elif what == "lock":
            lock = not all(l.locked for l in sel)
            for l in sel:
                l.locked = lock
        elif what in ("up", "down"):
            order = sel if what == "down" else list(reversed(sel))
            step = 1 if what == "up" else -1
            for l in order:
                i = layers.index(l)
                j = i + step
                if 0 <= j < len(layers) and layers[j].id not in ids:
                    layers[i], layers[j] = layers[j], layers[i]
        scene.rebuild(ids)
        self.commit()

    def nudge(self, dx, dy):
        for l in self.scene().selected_layers():
            if not l.locked:
                l.x += dx
                l.y += dy
                self.scene().item_for(l).sync()
        self.commit("nudge")

    def align(self, layer, panel_index, how):
        t, b = self.current_piece().template, self.project.bleed
        if panel_index < len(t.panels):
            panel = t.panels[panel_index]
            target = t.panel_rect(panel)
            cover = t.cover_rect(panel, b)
        else:
            target, cover = t.trim_rect(), t.bleed_rect(b)
        if how == "cover":
            layer.rotation = 0.0
            if isinstance(layer, ImageLayer):
                px_w, px_h = self.project.assets.size(layer.asset)
                k = max(cover.width() / px_w, cover.height() / px_h)
                layer.w, layer.h = px_w * k, px_h * k
            else:
                layer.w, layer.h = cover.width(), cover.height()
            layer.x = cover.center().x() - layer.w / 2
            layer.y = cover.center().y() - layer.h / 2
        else:
            r = layer.bounds()
            if how == "h":
                layer.x += target.center().x() - r.center().x()
            else:
                layer.y += target.center().y() - r.center().y()
        self.scene().item_for(layer).sync()
        self.commit()

    # ------------------------------------------------------------ inserting

    def image_layer(self, key, name, center=None):
        t = self.current_piece().template
        px_w, px_h = self.project.assets.size(key)
        k = min(t.width, t.height) * 0.6 / max(px_w, px_h)
        L = ImageLayer(asset=key, name=name, w=px_w * k, h=px_h * k)
        c = center or t.trim_rect().center()
        L.x, L.y = c.x() - L.w / 2, c.y() - L.h / 2
        return L

    def add_image_files(self, paths, center=None):
        bad = []
        for i, path in enumerate(paths):
            try:
                key = self.project.assets.add_file(path)
            except Exception as e:  # not an image, unreadable, …
                bad.append(f"{Path(path).name}: {e}")
                continue
            c = center + QPointF(4 * i, 4 * i) if center is not None else None
            self.add_layer(self.image_layer(key, Path(path).stem, c))
        if bad:
            QMessageBox.warning(self, "Couldn't add", "\n".join(bad))

    def insert_image(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add images", str(Path.home()), IMAGE_FILTER)
        self.add_image_files(paths)

    def drop_files(self, paths, pos):
        projects = [p for p in paths if p.endswith(".caseart")]
        if projects:
            self.open_path(projects[0])
            return
        self.add_image_files(paths, pos)

    def paste(self):
        clip = QApplication.clipboard()
        md = clip.mimeData()
        if md.hasImage():
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            clip.image().save(buf, "PNG")
            key = self.project.assets.add_bytes(bytes(ba.data()), ".png")
            self.add_layer(self.image_layer(key, "Pasted image"))
        elif md.hasUrls():
            self.add_image_files([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        elif md.hasText() and md.text().strip():
            self.insert_text(md.text().strip())

    def text_colour(self):
        """White text when the piece already has a dark background, else black."""
        layers = self.current_piece().layers
        dark = layers and isinstance(layers[0], RectLayer) and QColor(layers[0].fill).lightness() < 110
        return "#ffffff" if dark else "#000000"

    def insert_text(self, text=None):
        t = self.current_piece().template
        panel = t.panels[-1] if len(t.panels) > 1 and not t.panels[-1].spine else \
            max(t.panels, key=lambda p: p.w)
        r = t.safe_rect(panel, self.project.safe)
        L = TextLayer(text=text if isinstance(text, str) else "Album title", size=18,
                      w=r.width(), align="center", x=r.left(), y=r.top() + 5,
                      color=self.text_colour())
        L.name = L.text.splitlines()[0][:24]
        L.measure()
        self.add_layer(L)

    def insert_spine_text(self):
        t, s = self.current_piece().template, self.project.safe
        spines = [p for p in t.panels if p.spine]
        if not spines:
            QMessageBox.information(self, "No spines",
                                    "This piece has no spines. The back tray card has them.")
            return
        ids = set()
        for panel in spines:
            r = t.panel_rect(panel)
            L = TextLayer(name="Spine", text="ARTIST  ·  ALBUM", size=8, align="center",
                          w=t.height - 2 * s, rotation=90.0, bold=True, spacing=110.0,
                          color=self.text_colour())
            L.measure()
            L.x = r.center().x() - L.w / 2
            L.y = r.center().y() - L.h / 2
            self.current_piece().layers.append(L)
            ids.add(L.id)
        self.scene().rebuild(ids)
        self.commit()

    def insert_rect(self):
        t = self.current_piece().template
        self.add_layer(RectLayer(fill="#222222", x=t.width / 2 - 20, y=t.height / 2 - 10,
                                 w=40, h=20))

    def insert_background(self):
        t, b = self.current_piece().template, self.project.bleed
        r = t.bleed_rect(b)
        self.add_layer(RectLayer(name="Background", fill="#1d1d1f", x=r.x(), y=r.y(),
                                 w=r.width(), h=r.height()), bottom=True)

    # ------------------------------------------------------------ pieces

    def add_piece(self):
        items = [f"{t.name}  ({t.width:g} × {t.height:g} mm)" for t in self.templates.values()]
        choice, ok = QInputDialog.getItem(self, "Add piece", "Template:", items, 0, False)
        if ok:
            t = list(self.templates.values())[items.index(choice)]
            self.project.pieces.append(Piece(t))
            self.rebuild_tabs(len(self.project.pieces) - 1)
            self.commit()

    def remove_piece(self):
        if len(self.project.pieces) == 1:
            return
        i = self.tabs.currentIndex()
        piece = self.project.pieces[i]
        if piece.layers and QMessageBox.question(
                self, "Remove piece", f"Remove “{piece.template.name}” and its layers?") \
                != QMessageBox.StandardButton.Yes:
            return
        del self.project.pieces[i]
        self.rebuild_tabs(max(0, i - 1))
        self.commit()

    def piece_info(self):
        t = self.current_piece().template
        panels = "\n".join(f"  • {p.name}: {p.w:g} mm" for p in t.panels)
        QMessageBox.information(self, t.name, f"{t.width:g} × {t.height:g} mm trimmed, "
                                f"+{self.project.bleed:g} mm bleed\n\nPanels:\n{panels}\n\n{t.note}")

    def toggle_guides(self):
        for i in range(self.tabs.count()):
            s = self.tabs.widget(i).scene()
            s.show_guides = not s.show_guides
            s.update()

    # ------------------------------------------------------------ files

    def maybe_save(self):
        if self.project is None or self.project.state() == self.saved_state:
            return True
        r = QMessageBox.question(self, "Unsaved changes", "Save changes first?",
                                 QMessageBox.StandardButton.Save
                                 | QMessageBox.StandardButton.Discard
                                 | QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Save:
            return self.save()
        return r == QMessageBox.StandardButton.Discard

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open", self.start_dir(), PROJECT_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path):
        if not self.maybe_save():
            return
        try:
            project = Project.load(path)
        except Exception as e:
            QMessageBox.critical(self, "Open failed", f"{path}\n\n{e}")
            return
        self.set_project(project, path)
        add_recent(path)

    def start_dir(self):
        return str(Path(self.path).parent) if self.path else str(Path.home())

    def save(self):
        if not self.path:
            return self.save_as()
        try:
            self.project.save(self.path)
        except OSError as e:
            QMessageBox.critical(self, "Save failed", str(e))
            return False
        self.saved_state = self.project.state()
        self.update_title()
        add_recent(self.path)
        return True

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save as", self.start_dir() + "/untitled.caseart",
                                              PROJECT_FILTER)
        if not path:
            return False
        if not path.endswith(".caseart"):
            path += ".caseart"
        self.path = path
        return self.save()

    def default_out(self, ext):
        stem = Path(self.path).stem if self.path else "case-art"
        return f"{self.start_dir()}/{stem}.{ext}"

    def export_pdf(self):
        warnings = preflight(self.project)
        if warnings and QMessageBox.warning(
                self, "Before printing", "\n\n".join(warnings) + "\n\nExport anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", self.default_out("pdf"),
                                              "PDF (*.pdf)")
        if not path:
            return
        try:
            pages = export_pdf(self.project, path)
        except ValueError as e:
            QMessageBox.critical(self, "Export failed", str(e))
            return
        box = QMessageBox(self)
        box.setWindowTitle("Exported")
        box.setText(f"Saved {pages} A4 page{'s' * (pages > 1)}.\n\nPrint at 100% / “actual "
                    "size”; don't use “fit to page”. Cut on the crop marks and score along "
                    "the dashed fold marks.")
        open_btn = box.addButton("Open PDF", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def export_pngs(self):
        folder = QFileDialog.getExistingDirectory(self, "Export PNGs to folder", self.start_dir())
        if not folder:
            return
        stem = Path(self.path).stem if self.path else "case-art"
        for piece in self.project.pieces:
            export_png(self.project, piece, Path(folder) / f"{stem}-{piece.template.id}.png")
        QMessageBox.information(self, "Exported", f"{len(self.project.pieces)} PNG(s) "
                                f"saved to {folder} at 300 DPI, including bleed.")

    def export_test(self):
        path, _ = QFileDialog.getSaveFileName(self, "Printer test page",
                                              f"{self.start_dir()}/case-art-test.pdf", "PDF (*.pdf)")
        if path:
            export_test_page(path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def help(self):
        QMessageBox.information(self, "Case Art", (
            "• Drop images on the canvas, or paste them (Ctrl+V).\n"
            "• Drag to move. Drag the corner square to resize (Shift: free aspect).\n"
            "• Things snap to edges, folds and guides; hold Alt to stop snapping.\n"
            "• Arrow keys nudge 0.5 mm (Shift: 5 mm). Scroll to zoom, hold Space and drag to pan.\n"
            "• 'Cover + bleed' fills a panel edge to edge, including the bleed.\n\n"
            "Guides: black = trim (cut) line, red dashed = bleed (art must reach it),\n"
            "blue dotted = safe area (keep text inside), pink dashed = fold.\n\n"
            "Custom templates: put JSON files in ~/.config/case-art/templates/"))

    def closeEvent(self, e):
        if self.maybe_save():
            e.accept()
        else:
            e.ignore()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Case Art")
    app.setDesktopFileName("case-art")
    win = MainWindow(sys.argv[1] if len(sys.argv) > 1 else None)
    win.show()
    sys.exit(app.exec())
