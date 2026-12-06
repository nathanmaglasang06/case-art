"""Case Art main window."""
import sys
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QIcon, QKeySequence
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QMainWindow, QMessageBox, QSplitter, QTabWidget,
    QLabel, QStackedWidget, QToolBar)

from .canvas import PieceScene, PieceView
from .export import export_pdf, export_pdf_duplex, export_png, export_test_page, preflight
from .model import DrawLayer, ImageLayer, Piece, Project, RectLayer, TextLayer
from .panels import ColorButton, LayersPanel, PropertiesPanel, dspin
from .home import HomePage, add_recent
from .imagepicker import get_images
from .notify import Notifier, SaveIndicator
from .templates import load_templates

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.tif *.tiff *.bmp *.gif)"
PROJECT_FILTER = "Case Art project (*.caseart)"
REMIND_AFTER = 5 * 60       # seconds of unsaved work before the first reminder
REMIND_EVERY = 10 * 60      # and between reminders after that


class MainWindow(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.templates = load_templates()
        self.align_panel = 0
        self.history, self.hidx, self.last_key = [], 0, None
        self.project, self.path = None, None
        self.tool = "select"
        self.brush = {"size": 4.0, "hardness": 1.0, "opacity": 1.0, "color": "#000000"}
        self.pick_target = None          # one-shot pick from a colour swatch: callback(hex)
        self.pick_return = "select"      # tool to go back to after a one-shot pick
        ColorButton.picker = self.start_pick
        self._stroke = None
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

        self.notifier = Notifier(self)
        self.saved_at = None             # when this session last saved the project
        self.dirty_since = None          # when the first unsaved change was made
        self.reminded_at = None
        self.save_indicator = SaveIndicator(self.save)
        self.statusBar().addPermanentWidget(self.save_indicator)
        self.remind_timer = QTimer(self)
        self.remind_timer.timeout.connect(self.remind_unsaved)
        self.remind_timer.start(30_000)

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
            self.act(m, "Export two-sided PDF…", self.export_pdf_duplex, "Ctrl+Shift+P"),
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
        self.act(m, "Paint layer", self.insert_paint_layer)

        m = mb.addMenu("&Tools")
        self.editor_menus.append(m)
        self.tools_bar = QToolBar("Tools")
        self.tools_bar.setMovable(False)
        self.tools_bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.tools_bar)
        group = QActionGroup(self)
        self.tool_actions = {}
        for key, text, sc in (("select", "Move", "V"), ("brush", "Brush", "B"),
                              ("eraser", "Eraser", "E"), ("picker", "Picker", "I")):
            a = self.act(m, f"{text}  ({sc})", lambda _=False, k=key: self.set_tool(k), sc)
            a.setIconText(f"{text}\n{sc}")
            a.setCheckable(True)
            group.addAction(a)
            self.tools_bar.addAction(a)
            self.tool_actions[key] = a
        self.tool_actions["select"].setChecked(True)
        m.addSeparator()
        crop = self.act(m, "Crop selected image  (C)", self.toggle_crop, "C")
        crop.setIconText("Crop\nC")
        self.tools_bar.addSeparator()
        self.tools_bar.addAction(crop)
        self.act(m, "Crop selected image to a square  (Shift+C)", self.crop_square_selected, "Shift+C")
        self.act(m, "Finish crop / cancel pick", self.escape, "Esc")
        m.addSeparator()
        self.act(m, "Smaller brush", lambda: self.brush_size.setValue(self.brush_size.value() / 1.25), "[")
        self.act(m, "Bigger brush", lambda: self.brush_size.setValue(self.brush_size.value() * 1.25), "]")

        bb = self.brush_bar = QToolBar("Brush")
        bb.setMovable(False)
        self.addToolBarBreak()
        self.addToolBar(bb)
        bb.addWidget(QLabel("  Brush  "))
        self.brush_size = dspin(4.0, 0.2, 80, 0.5, 1, " mm", lambda v: self.set_brush(size=v))
        self.brush_hard = dspin(100, 0, 100, 5, 0, " % hard", lambda v: self.set_brush(hardness=v / 100))
        self.brush_op = dspin(100, 1, 100, 5, 0, " % opacity", lambda v: self.set_brush(opacity=v / 100))
        self.brush_color = ColorButton("#000000", lambda c: self.set_brush(color=c))
        self.brush_color.setFixedWidth(130)
        for wdg in (self.brush_size, self.brush_hard, self.brush_op, self.brush_color):
            bb.addWidget(wdg)
        bb.addWidget(QLabel("   Alt-click or Picker (I) takes a colour · [ ] change size · middle-drag pans"))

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
        self.save_indicator.hide()
        self.setWindowTitle("Case Art")

    def show_editor(self):
        self.stack.setCurrentIndex(1)
        self.set_editing(True)
        self.save_indicator.show()
        self.update_title()
        if self.tabs.count():
            self.view().setFocus()

    def set_editing(self, on):
        self.toolbar.setVisible(on)
        self.tools_bar.setVisible(on)
        self.brush_bar.setVisible(on and self.tool != "select")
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
        self.saved_at = self.dirty_since = self.reminded_at = None
        self.notifier.dismiss("unsaved")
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
            view.paint_begin.connect(self.paint_begin)
            view.paint_move.connect(self.paint_move)
            view.paint_end.connect(self.paint_end)
            view.color_picked.connect(self.color_picked)
            view.pick_hover.connect(self.pick_hover)
            scene.status.connect(lambda m: self.statusBar().showMessage(m))
            view.set_tool(self.tool, self.brush["size"])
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
        self.cancel_pick()
        self.statusBar().clearMessage()
        if self.tabs.count():
            self.refresh_layers()
            self.on_scene_selection()

    def update_title(self):
        if self.project is None:
            return
        name = Path(self.path).name if self.path else "Untitled"
        dirty = self.is_dirty()
        self.setWindowTitle(f"{name}{' *' if dirty else ''} — Case Art")
        if dirty and self.dirty_since is None:
            self.dirty_since = datetime.now()
        elif not dirty:
            self.dirty_since = self.reminded_at = None
            self.notifier.dismiss("unsaved")
        self.save_indicator.set_state(dirty, self.saved_at, bool(self.path))

    def is_dirty(self):
        return self.project is not None and self.project.state() != self.saved_state

    def remind_unsaved(self):
        """Nudge with a toast when work has gone unsaved for a while."""
        if not self.is_dirty() or self.dirty_since is None or self.stack.currentIndex() != 1:
            return
        now = datetime.now()
        if (now - self.dirty_since).total_seconds() < REMIND_AFTER:
            return
        if self.reminded_at and (now - self.reminded_at).total_seconds() < REMIND_EVERY:
            return
        self.reminded_at = now
        mins = int((now - self.dirty_since).total_seconds() // 60)
        what = "This project has never been saved" if not self.path else "You have unsaved changes"
        self.notifier.notify(f"{what}: {mins} minutes of work so far.", "warning",
                             title="Don't lose your work", action=("Save now", self.save),
                             timeout=20000, key="unsaved")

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
        self.cancel_pick()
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
                px_w, px_h = layer.visible_px(self.project.assets)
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
        paths = get_images(self, self.start_dir())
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
            self.notifier.notify(f"{Path(path).name}: {e}", "error", title="Couldn't open")
            return
        self.set_project(project, path)
        add_recent(path)
        self.notifier.notify(f"Opened {Path(path).name}", "info", key="file")

    def start_dir(self):
        return str(Path(self.path).parent) if self.path else str(Path.home())

    def save(self):
        if not self.path:
            return self.save_as()
        try:
            self.project.save(self.path)
        except OSError as e:
            self.notifier.notify(str(e), "error", title="Save failed",
                                 action=("Save as…", self.save_as), key="file")
            return False
        self.saved_state = self.project.state()
        self.saved_at = datetime.now()
        self.update_title()
        add_recent(self.path)
        self.notifier.notify(f"Saved {Path(self.path).name}", "success", key="file")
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
            self.notifier.notify(str(e), "error", title="Export failed", key="export")
            return
        self.notifier.notify(
            f"{pages} A4 page{'s' * (pages > 1)} saved to {Path(path).name}.\n"
            "Print at 100% / “actual size” (no “fit to page”). Cut on the crop marks and "
            "score along the dashed fold marks.", "success", title="PDF exported",
            action=("Open PDF", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path))),
            timeout=15000, key="export")

    def export_pdf_duplex(self):
        warnings = preflight(self.project)
        if warnings and QMessageBox.warning(
                self, "Before printing", "\n\n".join(warnings) + "\n\nExport anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        stem = Path(self.default_out("pdf")).with_suffix("")
        path, _ = QFileDialog.getSaveFileName(self, "Export two-sided PDF",
                                              f"{stem}-two-sided.pdf", "PDF (*.pdf)")
        if not path:
            return
        try:
            sheets, landscape, backed = export_pdf_duplex(self.project, path)
        except ValueError as e:
            self.notifier.notify(str(e), "error", title="Export failed", key="export")
            return
        edge = "SHORT edge" if landscape else "LONG edge"
        self.notifier.notify(
            f"{sheets} sheet{'s' * (sheets > 1)} ({2 * sheets} pages) saved to {Path(path).name}; "
            f"{backed} piece{'s' * (backed != 1)} with an inside on the back.\n"
            f"Print two-sided, flip on the {edge}, at 100% / “actual size”. "
            "Cut on the crop marks on the front.", "success", title="Two-sided PDF exported",
            action=("Open PDF", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path))),
            timeout=20000, key="export")

    def export_pngs(self):
        folder = QFileDialog.getExistingDirectory(self, "Export PNGs to folder", self.start_dir())
        if not folder:
            return
        stem = Path(self.path).stem if self.path else "case-art"
        for piece in self.project.pieces:
            export_png(self.project, piece, Path(folder) / f"{stem}-{piece.template.id}.png")
        n = len(self.project.pieces)
        self.notifier.notify(
            f"{n} PNG{'s' * (n != 1)} saved at 300 DPI, including bleed.", "success",
            title="PNGs exported",
            action=("Open folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder))),
            key="export")

    def export_test(self):
        path, _ = QFileDialog.getSaveFileName(self, "Printer test page",
                                              f"{self.start_dir()}/case-art-test.pdf", "PDF (*.pdf)")
        if path:
            export_test_page(path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ------------------------------------------------------------ tools / painting

    def set_tool(self, tool):
        if tool != "picker":
            self.pick_target = None
        self.tool = tool
        self.tool_actions[tool].setChecked(True)
        self.brush_bar.setVisible(tool != "select")
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_tool(tool, self.brush["size"])
        hints = {"select": "Drag to move · handles resize (Shift: free / keep ratio, Alt: from centre) "
                           "· top circle rotates (Shift: 15°) · double-click an image to crop",
                 "brush": "Paint on the selected paint layer (a new one is made if none is selected)",
                 "eraser": "Erase strokes on the selected (or topmost) paint layer",
                 "picker": "Click a colour on the canvas to give it to the selected layers "
                           "(text colour, shape fill; Shift: shape outline) and the brush"}
        self.statusBar().showMessage(hints[tool])

    # colour picker

    def start_pick(self, callback):
        """Take the next canvas click's colour for one colour swatch, then go back."""
        if self.project is None:
            return
        if self.tool != "picker":
            self.pick_return = self.tool
        self.set_tool("picker")
        self.pick_target = callback
        self.statusBar().showMessage("Click a colour on the canvas · Esc cancels")
        self.view().setFocus()

    def cancel_pick(self):
        if self.pick_target is not None:
            self.pick_target = None
            self.set_tool(self.pick_return)

    def escape(self):
        if self.pick_target is not None:
            self.cancel_pick()
            self.statusBar().showMessage("Pick cancelled")
        elif self.tool == "picker":
            self.set_tool("select")
        else:
            self.set_crop_mode(None, False)

    def pick_hover(self, color):
        if color is None:
            self.statusBar().clearMessage()
        else:
            r, g, b = color.red(), color.green(), color.blue()
            self.statusBar().showMessage(f"{color.name()}   RGB {r}, {g}, {b}")

    def set_brush_color(self, hexname):
        self.brush_color.set(hexname)
        self.set_brush(color=hexname)

    def color_picked(self, color):
        hexname = color.name()
        if self.tool != "picker":                       # Alt-click with a brush
            self.set_brush_color(hexname)
            self.statusBar().showMessage(f"Brush colour {hexname}")
            return
        if self.pick_target is not None:                # a swatch's pipette
            cb, self.pick_target = self.pick_target, None
            try:
                cb(hexname)
            except RuntimeError:                        # its panel was rebuilt meanwhile
                pass
            self.set_tool(self.pick_return)
            self.statusBar().showMessage(f"Picked {hexname}")
            self.props.refresh_later()
            return
        outline = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        changed = 0
        for layer in self.scene().selected_layers():
            if isinstance(layer, TextLayer):
                vals = {"color": hexname}
            elif isinstance(layer, RectLayer):
                vals = ({"stroke": hexname, "stroke_w": layer.stroke_w or 0.5} if outline
                        else {"fill": hexname, "fill_on": True})
            else:
                continue
            for k, v in vals.items():
                setattr(layer, k, v)
            item = self.scene().item_for(layer)
            if item:
                item.sync()
            changed += 1
        self.set_brush_color(hexname)
        if changed:
            self.commit()                               # one undo step for all of them
            self.statusBar().showMessage(
                f"Set {changed} layer{'s' * (changed > 1)} to {hexname} (and the brush)")
        else:
            self.statusBar().showMessage(
                f"Brush colour {hexname}. Select a text or shape layer to recolour it.")

    def set_brush(self, **vals):
        self.brush.update(vals)
        if "size" in vals:
            for i in range(self.tabs.count()):
                v = self.tabs.widget(i)
                v.brush_size = self.brush["size"]

    def new_paint_layer(self):
        r = self.current_piece().template.bleed_rect(self.project.bleed)
        return DrawLayer(x=r.x(), y=r.y(), w=r.width(), h=r.height())

    def insert_paint_layer(self):
        self.add_layer(self.new_paint_layer())
        self.set_tool("brush")

    def _base_point(self, layer, item, pos):
        lp = item.mapFromScene(pos)
        return [round(lp.x() * layer.base_w / layer.w, 2), round(lp.y() * layer.base_h / layer.h, 2)]

    def paint_begin(self, pos):
        scene, piece = self.scene(), self.current_piece()
        sel = scene.selected_layers()
        target = sel[0] if len(sel) == 1 and isinstance(sel[0], DrawLayer) else None
        if target is None and self.tool == "eraser":
            target = next((l for l in reversed(piece.layers)
                           if isinstance(l, DrawLayer) and l.visible), None)
            if target is None:
                self.statusBar().showMessage("Nothing to erase: the eraser works on paint layers.", 4000)
                return
        if target is None:
            target = self.new_paint_layer()
            piece.layers.append(target)
            scene.rebuild({target.id})
        if target.locked or not target.visible:
            self.statusBar().showMessage(f"“{target.name}” is locked or hidden.", 4000)
            return
        item = scene.item_for(target)
        k = target.base_w / target.w
        target.strokes.append({"p": [self._base_point(target, item, pos)], "c": self.brush["color"],
                               "w": round(self.brush["size"] * k, 3),
                               "h": round(self.brush["hardness"], 2),
                               "o": round(self.brush["opacity"], 2), "e": self.tool == "eraser"})
        self._stroke = (target, item)
        item.update()

    def paint_move(self, pos):
        if not self._stroke:
            return
        layer, item = self._stroke
        pt = self._base_point(layer, item, pos)
        pts = layer.strokes[-1]["p"]
        if abs(pt[0] - pts[-1][0]) + abs(pt[1] - pts[-1][1]) >= 0.12:
            pts.append(pt)
            item.update()

    def paint_end(self):
        if self._stroke:
            self._stroke = None
            self.commit()

    # ------------------------------------------------------------ crop

    def selected_image(self):
        sel = self.scene().selected_layers()
        return sel[0] if len(sel) == 1 and isinstance(sel[0], ImageLayer) else None

    def toggle_crop(self):
        layer = self.selected_image()
        if layer:
            item = self.scene().item_for(layer)
            self.set_crop_mode(layer, not item.cropping)
        else:
            self.statusBar().showMessage("Select an image to crop it.", 3000)

    def set_crop_mode(self, layer, on):
        if self.tool != "select":
            self.set_tool("select")
        for item in self.scene().items_by_id.values():
            if layer is None or item.layer is layer:
                item.set_cropping(on and item.layer is layer)
        self.statusBar().showMessage("Cropping: drag the dark handles. Press C or Esc to finish."
                                     if on else "")
        self.props.refresh_later()

    def reset_crop(self, layer):
        fw, fh = layer.visible_frac()
        full_w, full_h = layer.w / fw, layer.h / fh
        ghost = layer.ghost_rect()
        c = layer.transform().map(ghost.center())
        layer.crop_l = layer.crop_t = layer.crop_r = layer.crop_b = 0.0
        layer.w, layer.h = full_w, full_h
        layer.x, layer.y = c.x() - full_w / 2, c.y() - full_h / 2
        self.scene().item_for(layer).sync()
        self.commit()

    def crop_square_selected(self):
        layer = self.selected_image()
        if layer:
            self.crop_square(layer)
        else:
            self.statusBar().showMessage("Select an image to crop it.", 3000)

    def crop_square(self, layer):
        """Trim the longer side of what's showing so the image becomes a perfect square,
        keeping the middle of the picture and the box centre where they are."""
        if layer.locked:
            return
        vw, vh = layer.visible_px(self.project.assets)
        if vw <= 0 or vh <= 0 or abs(vw - vh) < 0.5:
            self.statusBar().showMessage("The image is already square.", 3000)
            return
        c = layer.transform().map(QPointF(layer.w / 2, layer.h / 2))
        fw, fh = layer.visible_frac()
        if vw > vh:
            cut = fw * (1 - vh / vw) / 2            # source fraction off each side
            layer.crop_l += cut
            layer.crop_r += cut
            side = layer.h                           # keep the height, shrink the width
        else:
            cut = fh * (1 - vw / vh) / 2
            layer.crop_t += cut
            layer.crop_b += cut
            side = layer.w
        layer.w = layer.h = side
        layer.x, layer.y = c.x() - side / 2, c.y() - side / 2
        self.scene().item_for(layer).sync()
        self.commit()
        self.statusBar().showMessage(f"Cropped to a {side:.1f} mm square.", 3000)

    def help(self):
        QMessageBox.information(self, "Case Art", (
            "• Drop images on the canvas, or paste them (Ctrl+V).\n"
            "• Drag to move. Handles resize: corners keep proportions for images (Shift frees them),\n"
            "  Alt resizes from the centre, Ctrl stops edge snapping. Drag the circle above the box to rotate (Shift: 15° steps).\n"
            "• Double-click an image (or press C) to crop it; Esc finishes. Shift+C crops it to a square.\n"
            "• Brush (B) / Eraser (E) paint on paint layers. Alt-click picks a colour, [ ] resize.\n"
            "• Picker (I): click a colour on the canvas to give it to the selected text/shapes "
            "(Shift-click: shape outline) and the brush. The ⌖ button next to any colour "
            "swatch picks just that colour.\n"
            "• Middle-drag or Space-drag pans; scroll zooms.\n"
            "• Things snap to edges, folds and guides; hold Alt to stop snapping.\n"
            "• Arrow keys nudge 0.5 mm (Shift: 5 mm).\n"
            "• 'Cover + bleed' fills a panel edge to edge, including the bleed.\n\n"
            "Guides: black = trim (cut) line, red dashed = bleed (art must reach it),\n"
            "blue dotted = safe area (keep text inside), pink dashed = fold,\n"
            "orange dashed circles (tray card inside) = where the disc and tray hub sit.\n\n"
            "Custom templates: put JSON files in ~/.config/case-art/templates/"))

    def closeEvent(self, e):
        if self.maybe_save():
            e.accept()
        else:
            e.ignore()


USAGE = """usage: case-art [-h] [-v] [PROJECT.caseart]

Design CD jewel and slim case inserts and print them on A4 at true size.

positional arguments:
  PROJECT.caseart  project to open

options:
  -h, --help       show this help and exit
  -v, --version    show the version and exit

See "man case-art" for the full manual."""


def app_icon():
    """The icon from the repo (or an installed copy), else the icon theme's."""
    svg = Path(__file__).resolve().parent.parent / "assets" / "case-art.svg"
    if svg.is_file():
        return QIcon(str(svg))
    return QIcon.fromTheme("case-art", QIcon.fromTheme("media-optical"))


def main():
    args = sys.argv[1:]
    if any(a in ("-h", "--help") for a in args):
        print(USAGE)
        return
    if any(a in ("-v", "--version") for a in args):
        from . import __version__
        print(f"Case Art {__version__}")
        return
    files = [a for a in args if not a.startswith("-")]
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Case Art")
    app.setDesktopFileName("case-art")
    app.setWindowIcon(app_icon())
    win = MainWindow(files[0] if files else None)
    win.show()
    sys.exit(app.exec())
