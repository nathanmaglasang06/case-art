"""Home screen: open a recent project or start a new one by case and insert style."""
import json
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .templates import CASES, STYLES, pieces_for

RECENT = Path.home() / ".config/case-art/recent.json"
ACCENT = "#2d8cff"


def recent_files():
    try:
        return [p for p in json.loads(RECENT.read_text()) if Path(p).is_file()]
    except (OSError, ValueError):
        return []


def add_recent(path):
    path = str(Path(path).resolve())
    items = [path] + [p for p in recent_files() if p != path]
    RECENT.parent.mkdir(parents=True, exist_ok=True)
    RECENT.write_text(json.dumps(items[:12], indent=1))


# ---------------------------------------------------------------- card pictures

def _canvas(w=168, h=112):
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    return pm, p


def case_picture(case):
    pm, p = _canvas()
    depth = 16 if case == "jewel" else 7
    s = 70
    x, y = 44, 22
    p.setPen(QPen(QColor("#555b66"), 1.5))
    p.setBrush(QColor("#dfe6ee"))
    p.drawRect(QRectF(x + depth, y - depth * 0.6, s, s))           # back face
    p.setBrush(QColor("#f5f8fb"))
    p.drawRect(QRectF(x, y, s, s))                                  # front face
    for a, b in ((QPointF(x, y), QPointF(x + depth, y - depth * .6)),
                 (QPointF(x + s, y), QPointF(x + s + depth, y - depth * .6)),
                 (QPointF(x + s, y + s), QPointF(x + s + depth, y + s - depth * .6))):
        p.drawLine(a, b)
    p.setPen(QPen(QColor("#9aa4b1"), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(x + s / 2, y + s / 2), 26, 26)
    p.drawEllipse(QPointF(x + s / 2, y + s / 2), 6, 6)
    if case == "jewel":                                             # hinge bumps
        p.setPen(QPen(QColor("#555b66"), 1.5))
        p.drawLine(QPointF(x + 4, y + 4), QPointF(x + 4, y + s - 4))
    p.end()
    return QIcon(pm)


def style_picture(n, folds_zigzag):
    pm, p = _canvas()
    panel = min(36, 136 / n)
    x0 = (168 - panel * n) / 2
    y0 = 56 - panel / 2
    for i in range(n):
        r = QRectF(x0 + i * panel, y0, panel, panel)
        p.setPen(QPen(QColor("#555b66"), 1.5))
        p.setBrush(QColor(ACCENT) if i == n - 1 else QColor("#f5f8fb"))
        p.drawRect(r)
    p.setPen(QPen(QColor("#d633c9"), 1.2, Qt.PenStyle.DashLine))
    for i in range(1, n):
        x = x0 + i * panel
        p.drawLine(QPointF(x, y0 - 6), QPointF(x, y0 + panel + 6))
    if folds_zigzag:                                                # little zig-zag icon
        p.setPen(QPen(QColor("#555b66"), 1.5))
        pts = [QPointF(70 + i * 7, 100 if i % 2 else 92) for i in range(n + 1)]
        p.drawPolyline(pts)
    p.end()
    return QIcon(pm)


def card(text, icon, tip):
    b = QToolButton()
    b.setCheckable(True)
    b.setIcon(icon)
    b.setIconSize(QSize(168, 112))
    b.setText(text)
    b.setToolTip(tip)
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    b.setMinimumSize(196, 160)
    b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    b.setStyleSheet(
        "QToolButton { border: 2px solid #d5dae1; border-radius: 10px; background: white;"
        " padding: 8px; font-size: 13px; }"
        "QToolButton:hover { border-color: #9cc6ff; }"
        f"QToolButton:checked {{ border: 3px solid {ACCENT}; background: #eef5ff; }}")
    return b


def heading(text):
    l = QLabel(text)
    f = l.font()
    f.setPointSizeF(f.pointSizeF() * 1.25)
    f.setBold(True)
    l.setFont(f)
    return l


class HomePage(QWidget):
    create = pyqtSignal(list)          # template ids
    open_file = pyqtSignal(str)        # "" = ask with a file dialog
    back = pyqtSignal()

    def __init__(self, templates):
        super().__init__()
        self.templates = templates
        root = QHBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(28)

        # ---- left: open / recent
        left = QVBoxLayout()
        title = QLabel("Case Art")
        f = QFont(title.font())
        f.setPointSizeF(f.pointSizeF() * 2.4)
        f.setBold(True)
        title.setFont(f)
        left.addWidget(title)
        left.addWidget(QLabel("Art for CD jewel and slim cases, printed on A4."))
        left.addSpacing(16)
        self.back_btn = QPushButton("← Back to current project")
        self.back_btn.clicked.connect(self.back)
        left.addWidget(self.back_btn)
        open_btn = QPushButton("Open project…")
        open_btn.clicked.connect(lambda: self.open_file.emit(""))
        left.addWidget(open_btn)
        left.addSpacing(10)
        left.addWidget(heading("Recent"))
        self.recent = QListWidget()
        self.recent.itemActivated.connect(
            lambda it: self.open_file.emit(it.data(Qt.ItemDataRole.UserRole)))
        left.addWidget(self.recent, 1)
        side = QWidget()
        side.setLayout(left)
        side.setFixedWidth(300)
        root.addWidget(side)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setStyleSheet("color: #d5dae1;")
        root.addWidget(line)

        # ---- right: new project steps
        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(heading("1.  Case"))
        row = QHBoxLayout()
        self.case_group = QButtonGroup(self)
        for cid, (name, desc) in CASES.items():
            b = card(name, case_picture(cid), desc)
            b.setProperty("cid", cid)
            self.case_group.addButton(b)
            row.addWidget(b)
        row.addStretch()
        right.addLayout(row)
        self.case_desc = QLabel()
        self.case_desc.setStyleSheet("color: #5b6370;")
        right.addWidget(self.case_desc)

        right.addSpacing(8)
        right.addWidget(heading("2.  Insert style"))
        grid = QGridLayout()
        self.style_group = QButtonGroup(self)
        for i, (sid, (name, desc, n)) in enumerate(STYLES.items()):
            b = card(name, style_picture(n, sid.startswith("accordion")), desc)
            b.setProperty("sid", sid)
            self.style_group.addButton(b)
            grid.addWidget(b, 0, i)
        right.addLayout(grid)
        self.style_desc = QLabel()
        self.style_desc.setStyleSheet("color: #5b6370;")
        right.addWidget(self.style_desc)

        right.addSpacing(8)
        right.addWidget(heading("3.  Options"))
        self.tray = QCheckBox("Back tray card with spines")
        self.tray.setChecked(True)
        self.tray_inside = QCheckBox("Tray card inside too (shows through a clear tray)")
        self.tray_inside.setChecked(True)
        self.tray_inside.setStyleSheet("margin-left: 22px;")
        self.inside = QCheckBox("Design the inside pages too")
        self.inside.setChecked(True)
        for c in (self.tray, self.tray_inside, self.inside):
            c.toggled.connect(self.update_summary)
            right.addWidget(c)

        right.addSpacing(8)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.RichText)
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("background:#f3f5f8; border-radius:8px; padding:10px;")
        right.addWidget(self.summary)
        right.addStretch()
        go = QHBoxLayout()
        go.addStretch()
        self.create_btn = QPushButton("Create  →")
        self.create_btn.setMinimumSize(160, 40)
        self.create_btn.setStyleSheet(
            f"QPushButton {{ background:{ACCENT}; color:white; border-radius:8px; font-weight:bold;"
            " font-size:14px; } QPushButton:hover { background:#1a76e0; }")
        self.create_btn.clicked.connect(lambda: self.create.emit(self.chosen()))
        go.addWidget(self.create_btn)
        right.addLayout(go)
        root.addLayout(right, 1)

        self.case_group.buttons()[0].setChecked(True)
        self.style_group.buttons()[0].setChecked(True)
        self.case_group.buttonToggled.connect(self.update_summary)
        self.style_group.buttonToggled.connect(self.update_summary)
        self.update_summary()

    def showEvent(self, e):
        super().showEvent(e)
        self.recent.clear()
        for path in recent_files():
            it = QListWidgetItem(f"{Path(path).stem}\n{Path(path).parent}")
            it.setData(Qt.ItemDataRole.UserRole, path)
            it.setToolTip(path)
            self.recent.addItem(it)
        if not self.recent.count():
            self.recent.addItem(QListWidgetItem("Nothing yet"))
            self.recent.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

    def set_can_go_back(self, yes):
        self.back_btn.setVisible(yes)

    def choice(self):
        return (self.case_group.checkedButton().property("cid"),
                self.style_group.checkedButton().property("sid"))

    def chosen(self):
        case, style = self.choice()
        return pieces_for(case, style, self.tray.isChecked(), self.inside.isChecked(),
                          self.tray_inside.isChecked())

    def update_summary(self, *_):
        case, style = self.choice()
        self.case_desc.setText(CASES[case][1])
        self.style_desc.setText(STYLES[style][1])
        self.tray.setVisible(case == "jewel")
        self.tray_inside.setVisible(case == "jewel")
        self.tray_inside.setEnabled(self.tray.isChecked())
        self.inside.setVisible(style != "single")
        rows = []
        for tid in self.chosen():
            t = self.templates[tid]
            rows.append(f"• {t.name} &nbsp;<span style='color:#5b6370'>"
                        f"{t.width:g} × {t.height:g} mm</span>")
        self.summary.setText("<b>You'll get these pieces, each in its own tab:</b><br>"
                             + "<br>".join(rows))
