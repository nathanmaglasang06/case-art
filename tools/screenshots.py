#!/usr/bin/env python3
"""Regenerate the README screenshots in docs/screenshots.

Builds a demo project from generated artwork (no real album art or photos), drives
the app off-screen and saves window grabs. Needs pdftoppm (poppler-utils) for the
print preview image.

    python3 tools/screenshots.py
"""
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from PyQt6.QtCore import QPointF, QRectF, Qt                       # noqa: E402
from PyQt6.QtGui import (QColor, QImage, QLinearGradient, QPainter,  # noqa: E402
                         QPainterPath, QPen, QRadialGradient)
from PyQt6.QtWidgets import QApplication                           # noqa: E402

app = QApplication(sys.argv[:1])
app.setApplicationName("Case Art")

import caseart.app as A                                            # noqa: E402
import caseart.home as H                                           # noqa: E402
from caseart import imagepicker as IP                              # noqa: E402
from caseart.model import ImageLayer, Project, RectLayer, TextLayer  # noqa: E402
from caseart.templates import load_templates                       # noqa: E402

OUT = REPO / "docs" / "screenshots"
# Never touch the real recent-files list.
H.add_recent = A.add_recent = lambda p: None
H.recent_files = lambda: []


def pump(secs=0.3):
    t0 = time.time()
    while time.time() - t0 < secs:
        app.processEvents()
        time.sleep(0.005)


# ---------------------------------------------------------------- demo artwork

def synthwave(out, size=1800, hue=320, seed=1):
    img = QImage(size, size, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    sky = QLinearGradient(0, 0, 0, size * 0.62)
    sky.setColorAt(0, QColor.fromHsv((hue + 260) % 360, 200, 40))
    sky.setColorAt(0.55, QColor.fromHsv((hue + 300) % 360, 190, 140))
    sky.setColorAt(1, QColor.fromHsv(hue % 360, 170, 255))
    p.fillRect(0, 0, size, int(size * 0.62), sky)
    rnd = random.Random(seed)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(140):                                   # stars
        p.setBrush(QColor(255, 255, 255, rnd.randint(60, 220)))
        r = rnd.uniform(1.5, 4.5)
        p.drawEllipse(QPointF(rnd.uniform(0, size), rnd.uniform(0, size * 0.4)), r, r)
    c = QPointF(size / 2, size * 0.5)                      # striped sun
    sun = QLinearGradient(0, c.y() - size * 0.24, 0, c.y() + size * 0.1)
    sun.setColorAt(0, QColor("#ffe66b"))
    sun.setColorAt(1, QColor.fromHsv(hue % 360, 220, 255))
    p.setBrush(sun)
    p.save()
    clip = QPainterPath()
    clip.addRect(QRectF(0, 0, size, size * 0.62))
    for i in range(7):
        y = c.y() - size * 0.02 + i * i * size * 0.004 + i * size * 0.012
        band = QPainterPath()
        band.addRect(QRectF(0, y, size, size * 0.006 + i * size * 0.003))
        clip = clip.subtracted(band)
    p.setClipPath(clip)
    p.drawEllipse(c, size * 0.24, size * 0.24)
    p.restore()
    for k, col in ((0, "#2a1140"), (1, "#3b1658")):        # mountains
        path = QPainterPath(QPointF(0, size * 0.62))
        x = 0.0
        while x < size:
            x += rnd.uniform(size * 0.05, size * 0.12)
            path.lineTo(x, size * (0.62 - rnd.uniform(0.04, 0.14) / (k + 1)))
        path.lineTo(size, size * 0.62)
        path.closeSubpath()
        p.setBrush(QColor(col))
        p.drawPath(path)
    floor = QLinearGradient(0, size * 0.62, 0, size)
    floor.setColorAt(0, QColor("#1a0b2e"))
    floor.setColorAt(1, QColor("#05020c"))
    p.fillRect(QRectF(0, size * 0.62, size, size * 0.38), floor)
    grid = QColor.fromHsv((hue + 20) % 360, 200, 255)
    p.setPen(QPen(grid, 3))
    hy = size * 0.62
    for i in range(-14, 15):                               # perspective grid
        p.drawLine(QPointF(size / 2 + i * size * 0.02, hy), QPointF(size / 2 + i * size * 0.16, size))
    y, step = hy, size * 0.012
    while y < size:
        p.drawLine(QPointF(0, y), QPointF(size, y))
        y += step
        step *= 1.32
    p.end()
    if not img.save(str(out)):
        raise OSError(f"couldn't write {out}")


def waves(out, size=1600, hue=190, seed=2):
    img = QImage(size, size, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor.fromHsv(hue, 160, 90))
    g.setColorAt(1, QColor.fromHsv((hue + 40) % 360, 200, 30))
    p.fillRect(0, 0, size, size, g)
    rnd = random.Random(seed)
    for i in range(26):
        col = QColor.fromHsv((hue + i * 4) % 360, 120 + i * 4, 255, 70 + i * 6)
        p.setPen(QPen(col, 2 + i * 0.35))
        path = QPainterPath()
        base = size * (0.15 + i * 0.03)
        amp, ph, f = rnd.uniform(20, 60), rnd.uniform(0, 6), rnd.uniform(1.5, 3)
        for x in range(0, size + 10, 10):
            y = base + amp * math.sin(x / size * f * math.tau + ph)
            path.lineTo(x, y) if x else path.moveTo(x, y)
        p.drawPath(path)
    p.end()
    if not img.save(str(out)):
        raise OSError(f"couldn't write {out}")


def bloom(out, size=1600, hue=300, seed=3):
    img = QImage(size, size, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.fillRect(0, 0, size, size, QColor.fromHsv(hue, 90, 40))
    rnd = random.Random(seed)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(60):
        c = QPointF(rnd.uniform(0, size), rnd.uniform(0, size))
        r = rnd.uniform(size * 0.04, size * 0.22)
        g = QRadialGradient(c, r)
        col = QColor.fromHsv((hue + rnd.randint(-50, 50)) % 360, rnd.randint(120, 220), 255)
        col.setAlpha(150)
        g.setColorAt(0, col)
        col.setAlpha(0)
        g.setColorAt(1, col)
        p.setBrush(g)
        p.drawEllipse(c, r, r)
    p.end()
    if not img.save(str(out)):
        raise OSError(f"couldn't write {out}")


# ---------------------------------------------------------------- demo project

def text(t, **kw):
    L = TextLayer(text=t, **kw)
    L.name = t.splitlines()[0][:24]
    L.measure()
    return L


def build_project(art):
    T = load_templates()
    pr = Project([T[i] for i in ("jewel-booklet", "jewel-booklet-inside",
                                 "jewel-tray", "jewel-tray-inside")])
    b = pr.bleed
    key = {name: pr.assets.add_file(path) for name, path in art.items()}
    outside, inside, tray, tray_in = pr.pieces

    def bg(piece, colour):
        r = piece.template.bleed_rect(b)
        piece.layers.append(RectLayer(name="Background", fill=colour, x=r.x(), y=r.y(),
                                      w=r.width(), h=r.height(), locked=True))

    # Booklet outside: back cover (left) and front cover (right).
    bg(outside, "#12081f")
    outside.layers.append(ImageLayer(asset=key["sunset"], name="Sunset", x=120, y=-b,
                                     w=120 + b, h=120 + 2 * b))
    outside.layers.append(ImageLayer(asset=key["waves"], name="Waves", x=-b, y=-b,
                                     w=120 + b, h=120 + 2 * b, opacity=0.9))
    outside.layers.append(text("NEON COAST", size=22, bold=True, color="#ffffff",
                               align="center", x=128, y=10, w=104, spacing=130))
    outside.layers.append(text("night drive", size=15, italic=True, color="#ffe66b",
                               align="center", x=128, y=22, w=104))
    tracks = ("1  Overpass\n2  Static Bloom\n3  Night Drive\n4  Glass Hours\n"
              "5  Tide Machine\n6  Afterglow")
    outside.layers.append(text(tracks, size=10, color="#ffffff", x=14, y=30, w=90))

    # Booklet inside.
    bg(inside, "#f4efe9")
    inside.layers.append(ImageLayer(asset=key["bloom"], name="Bloom", x=-b, y=-b,
                                    w=120 + b, h=120 + 2 * b))
    inside.layers.append(text("Written and recorded\nat home, 2026.\n\nThanks for listening.",
                              size=10, color="#222222", x=134, y=14, w=92))

    # Tray card and its inside.
    bg(tray, "#12081f")
    tray.layers.append(ImageLayer(asset=key["waves"], name="Waves", x=6.5, y=-b, w=138,
                                  h=118 + 2 * b, opacity=0.55))
    tray.layers.append(text(tracks, size=11, color="#ffffff", x=24, y=30, w=100))
    for x in (0, 144.5):
        L = text("NEON COAST  ·  NIGHT DRIVE", size=8, bold=True, color="#ffffff",
                 align="center", w=118 - 2 * pr.safe, rotation=90.0, spacing=110)
        L.x = x + 3.25 - L.w / 2
        L.y = 59 - L.h / 2
        tray.layers.append(L)
    bg(tray_in, "#12081f")
    tray_in.layers.append(ImageLayer(asset=key["sunset2"], name="Sunset (inside)",
                                     x=6.5, y=-b, w=138, h=118 + 2 * b,
                                     crop_t=0.08, crop_b=0.08))
    return pr


# ---------------------------------------------------------------- shots

def shot(widget, name):
    pump(0.4)
    widget.grab().save(str(OUT / name))
    print("  ", name)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="case-art-shots-"))
    try:
        art_dir = tmp / "Artwork"
        art_dir.mkdir()
        art = {"sunset": art_dir / "sunset.png", "sunset2": art_dir / "sunset-teal.png",
               "waves": art_dir / "waves.jpg", "bloom": art_dir / "bloom.png"}
        synthwave(art["sunset"])
        synthwave(art["sunset2"], hue=200, seed=5)
        waves(art["waves"])
        bloom(art["bloom"])
        # Extra images for the picker, with staggered dates so "newest first" shows.
        for i in range(10):
            f = art_dir / f"{['dusk', 'tide', 'neon', 'haze', 'glow'][i % 5]}-{i + 1:02}.png"
            (synthwave if i % 3 == 0 else waves if i % 3 == 1 else bloom)(
                f, size=900, hue=(i * 37) % 360, seed=10 + i)
        now = time.time()
        for n, f in enumerate(sorted(art_dir.iterdir())):
            os.utime(f, (now - n * 3600, now - n * 3600))

        project_path = tmp / "Night Drive.caseart"
        build_project(art).save(project_path)

        print("Writing screenshots to", OUT)
        w = A.MainWindow()
        w.resize(1400, 860)
        w.show()
        shot(w, "home.png")

        def reopen(tab=0):
            w.saved_state = w.project.state() if w.project else None   # no "save?" prompt
            w.open_path(str(project_path))
            for t in list(w.notifier.toasts):
                t.hide()
            w.notifier.toasts.clear()
            # Text is measured when the scenes are built; count that as the saved state.
            w.saved_state = w.project.state()
            w.update_title()
            w.tabs.setCurrentIndex(tab)
            w.scene().clearSelection()
            pump(0.5)

        reopen()

        # Booklet outside with the cover image selected (transform box).
        w.tabs.setCurrentIndex(0)
        item = w.scene().item_for(w.current_piece().layers[1])
        item.setSelected(True)
        shot(w, "editor.png")

        # Cropping the cover image.
        L = item.layer
        L.crop_l, L.crop_r, L.crop_t, L.crop_b = 0.12, 0.05, 0.1, 0.06
        L.w, L.h = L.w * 0.83, L.h * 0.84
        L.x += 8
        L.y += 10
        item.sync()
        w.set_crop_mode(L, True)
        shot(w, "crop.png")
        w.set_crop_mode(None, False)
        reopen()

        # Tray card with spines, and the inside with the disc guide.
        w.tabs.setCurrentIndex(2)
        w.scene().clearSelection()
        shot(w, "tray.png")
        w.tabs.setCurrentIndex(3)
        w.scene().clearSelection()
        shot(w, "tray-inside.png")

        # Notifications, with an unsaved edit so the status badge matches the reminder.
        reopen()
        w.current_piece().layers[2].opacity = 0.85
        w.commit()
        w.notifier.notify(
            "2 sheets (4 pages) saved to Night Drive-two-sided.pdf; 2 pieces with an inside "
            "on the back.\nPrint two-sided, flip on the SHORT edge, at 100% / “actual size”.",
            "success", title="Two-sided PDF exported", action=("Open PDF", lambda: None),
            timeout=0, key="export")
        w.notifier.notify("You have unsaved changes: 6 minutes of work so far.", "warning",
                          title="Don't lose your work", action=("Save now", lambda: None),
                          timeout=0, key="unsaved")
        shot(w, "notifications.png")
        for k in ("file", "export", "unsaved"):
            w.notifier.dismiss(k)
        pump(0.4)

        # Image picker.
        IP._last_dir = None
        d = IP.ImagePicker(w, str(art_dir))
        d.resize(1180, 720)
        d.show()
        t0 = time.time()
        while (any(it.icon().cacheKey() == d.loading.cacheKey() for it in d.items.values())
               and time.time() - t0 < 30):
            pump(0.1)
        d.items[str(art["sunset"])].setSelected(True)
        d.path_edit.setText("~/Pictures/Night Drive")      # tidier than the temp folder
        d.places.item(0).setText("Night Drive")
        pump(1.0)
        shot(d, "image-picker.png")
        d.reject()

        # Print preview: the first sheet of the two-sided PDF, front and back.
        from caseart.export import export_pdf_duplex
        pdf = tmp / "demo.pdf"
        export_pdf_duplex(w.project, pdf)
        if shutil.which("pdftoppm"):
            subprocess.run(["pdftoppm", "-r", "70", "-png", "-f", "1", "-l", "2", str(pdf),
                            str(tmp / "page")], check=True)
            pages = sorted(tmp.glob("page-*.png"))
            imgs = [QImage(str(p)) for p in pages]
            gap = 30
            out = QImage(sum(i.width() for i in imgs) + gap * (len(imgs) + 1),
                         max(i.height() for i in imgs) + 2 * gap, QImage.Format.Format_RGB32)
            out.fill(QColor("#3a3d42"))
            p = QPainter(out)
            x = gap
            for im in imgs:
                p.drawImage(x, gap, im)
                x += im.width() + gap
            p.end()
            out.save(str(OUT / "print-two-sided.png"))
            print("   print-two-sided.png")
        else:
            print("   (skipped print-two-sided.png: install poppler-utils for pdftoppm)")
        w.saved_state = w.project.state()        # no "save changes?" on close
        w.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
