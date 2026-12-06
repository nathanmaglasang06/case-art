"""In-app notifications: toasts stacked in the bottom-right corner of the window."""
from PyQt6.QtCore import QEasingCurve, QEvent, QObject, QPropertyAnimation, Qt, QTimer
from PyQt6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton,
                             QToolButton, QVBoxLayout, QWidget)

STYLES = {   # kind: (accent colour, icon)
    "info": ("#2d8cff", "ℹ"),
    "success": ("#2e9d4f", "✓"),
    "warning": ("#e08a00", "!"),
    "error": ("#d6334a", "✕"),
}
WIDTH = 340
MARGIN = 14
SPACING = 8
MAX_TOASTS = 4


class Toast(QFrame):
    def __init__(self, parent, text, kind, title, action, timeout, on_close):
        super().__init__(parent)
        accent, icon = STYLES.get(kind, STYLES["info"])
        self.key = None
        self._on_close = on_close
        self._closing = False
        self.setObjectName("toast")
        self.setStyleSheet(f"""
            #toast {{ background: #26292e; border: 1px solid #3c4048;
                      border-left: 4px solid {accent}; border-radius: 6px; }}
            QLabel {{ color: #e6e8eb; background: transparent; }}
            QLabel#icon {{ color: {accent}; font-weight: bold; font-size: 15px; }}
            QLabel#title {{ font-weight: bold; }}
            QPushButton {{ color: white; background: {accent}; border: none;
                           border-radius: 4px; padding: 4px 10px; font-weight: bold; }}
            QPushButton:hover {{ background: {accent}cc; }}
            QToolButton {{ color: #9aa0a8; background: transparent; border: none; font-size: 13px; }}
            QToolButton:hover {{ color: white; }}
        """)
        self.setFixedWidth(WIDTH)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 8, 6, 8)
        outer.setSpacing(8)
        ic = QLabel(icon)
        ic.setObjectName("icon")
        ic.setAlignment(Qt.AlignmentFlag.AlignTop)
        outer.addWidget(ic)
        body = QVBoxLayout()
        body.setSpacing(3)
        if title:
            t = QLabel(title)
            t.setObjectName("title")
            body.addWidget(t)
        msg = QLabel(text)
        msg.setWordWrap(True)
        msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(msg)
        if action:
            label, callback = action
            row = QHBoxLayout()
            row.addStretch(1)
            b = QPushButton(label)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda: (self.dismiss(), callback()))
            row.addWidget(b)
            body.addLayout(row)
        outer.addLayout(body, 1)
        close = QToolButton()
        close.setText("✕")
        close.setToolTip("Dismiss")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.dismiss)
        outer.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)

        self.effect = QGraphicsOpacityEffect(self)
        self.effect.setOpacity(0.0)
        self.setGraphicsEffect(self.effect)
        self.anim = QPropertyAnimation(self.effect, b"opacity", self)
        self.anim.setDuration(180)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        self.timeout = timeout
        self.adjustSize()

    def appear(self):
        self.show()
        self.raise_()
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.start()
        self.restart_timer()

    def restart_timer(self):
        if self.timeout:
            self.timer.start(self.timeout)

    # Hovering keeps a toast up so it doesn't vanish while you're reading it.
    def enterEvent(self, e):
        self.timer.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.restart_timer()
        super().leaveEvent(e)

    def dismiss(self):
        if self._closing:
            return
        self._closing = True
        self.timer.stop()
        self.anim.stop()
        self.anim.setStartValue(self.effect.opacity())
        self.anim.setEndValue(0.0)
        self.anim.finished.connect(self._finish)
        self.anim.start()

    def _finish(self):
        self.hide()
        self._on_close(self)
        self.deleteLater()


class Notifier(QObject):
    """Shows toasts over a window. notify(..., key=...) replaces an earlier toast with
    the same key instead of stacking another copy."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.toasts = []
        window.installEventFilter(self)

    def notify(self, text, kind="info", title=None, action=None, timeout=None, key=None):
        if timeout is None:
            # Errors stay until dismissed; toasts with a button stay a little longer.
            timeout = 0 if kind == "error" else 9000 if action else 4500
        if key:
            for t in list(self.toasts):
                if t.key == key:
                    self._remove(t)
                    t.hide()
                    t.deleteLater()
        t = Toast(self.window, text, kind, title, action, timeout, self._remove)
        t.key = key
        self.toasts.append(t)
        while len(self.toasts) > MAX_TOASTS:
            self.toasts[0].dismiss()
            self._remove(self.toasts[0])
        self._layout()
        t.appear()
        return t

    def dismiss(self, key):
        for t in list(self.toasts):
            if t.key == key:
                t.dismiss()

    def _remove(self, t):
        if t in self.toasts:
            self.toasts.remove(t)
            self._layout()

    def _layout(self):
        w = self.window
        bottom = w.height() - MARGIN
        sb = w.statusBar() if hasattr(w, "statusBar") else None
        if sb and sb.isVisible():
            bottom -= sb.height()
        for t in reversed(self.toasts):           # newest at the bottom
            t.adjustSize()
            bottom -= t.height()
            t.move(w.width() - WIDTH - MARGIN, bottom)
            t.raise_()
            bottom -= SPACING

    def eventFilter(self, obj, e):
        if obj is self.window and e.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._layout()
        return False


class SaveIndicator(QWidget):
    """Status-bar badge: unsaved changes / saved at hh:mm / never saved."""

    def __init__(self, on_click):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 6, 0)
        self.label = QLabel()
        self.label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.label.setToolTip("Click to save (Ctrl+S)")
        self.label.mousePressEvent = lambda e: on_click()
        lay.addWidget(self.label)

    def set_state(self, dirty, saved_at=None, has_path=True):
        if dirty:
            text, colour = ("● Unsaved changes" if has_path else "● Not saved yet"), "#e08a00"
        elif saved_at:
            text, colour = f"✓ Saved {saved_at.strftime('%H:%M')}", "#2e9d4f"
        else:
            text, colour = ("✓ No changes" if has_path else "Not saved yet"), "#7a8089"
        self.label.setText(f"<span style='color:{colour}; font-weight:bold'>{text}</span>")
