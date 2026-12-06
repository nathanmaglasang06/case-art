#!/usr/bin/env python3
"""Regenerate the README screenshots in docs/screenshots.

Builds a demo project from generated artwork (no real album art or photos), drives
the app off-screen and saves window grabs. Needs pdftoppm (poppler-utils) for the
print preview image.

    python3 tools/screenshots.py
    python3 tools/screenshots.py --project my.caseart --images ~/art/folder [--sheet 2]

With --project the shots use your own project instead (a temporary copy of it, so the
file itself is never changed); --images is the folder shown in the image picker and
--sheet picks which sheet of the two-sided PDF goes in the print preview.
"""
import argparse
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


def tidy(path):
    """Show a path under the home folder as ~/..."""
    path, home = str(path), str(Path.home())
    return "~" + path[len(home):] if path.startswith(home) else path


def find_tab(project, *suffixes):
    """Index of the first piece whose template id ends with one of the suffixes, trying
    them in order. An "-inside" piece only matches a suffix that asks for one."""
    for suffix in suffixes:
        for i, piece in enumerate(project.pieces):
            tid = piece.template.id
            if tid.endswith(suffix) and (suffix.endswith("-inside") or not tid.endswith("-inside")):
                return i
    return None


def demo_assets(tmp):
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
    return project_path, art_dir, art["sunset"]


def main():
    ap = argparse.ArgumentParser(description="Regenerate the README screenshots.")
    ap.add_argument("--project", help="use this .caseart project instead of the demo")
    ap.add_argument("--images", help="folder to show in the image picker")
    ap.add_argument("--sheet", type=int, default=1,
                    help="sheet of the two-sided PDF for the print preview (default 1)")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="case-art-shots-"))
    try:
        if args.project:
            src = Path(args.project).expanduser()
            project_path = tmp / src.name             # work on a copy; never save the original
            shutil.copy2(src, project_path)
            art_dir = Path(args.images).expanduser() if args.images else src.parent
            pick, art_label = None, None
        else:
            project_path, art_dir, pick = demo_assets(tmp)
            art_label = "~/Pictures/Night Drive"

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
            w.tabs.setCurrentIndex(tab or 0)
            w.scene().clearSelection()
            pump(0.5)

        reopen()
        pr = w.project
        main_tab = find_tab(pr, "booklet", "accordion4", "accordion3", "front")
        main_tab = 0 if main_tab is None else main_tab

        # Main piece with its biggest image selected (the topmost one if several tie).
        reopen(main_tab)
        layers = w.current_piece().layers
        images = [l for l in layers if isinstance(l, ImageLayer) and l.visible and not l.locked]
        if images:
            cover = max(reversed(images), key=lambda l: round(l.w * l.h))
            w.scene().item_for(cover).setSelected(True)
        shot(w, "editor.png")

        # Cropping: an image that's already cropped shows the trimmed part faintly.
        if images:
            trim = w.current_piece().template.trim_rect()
            cropped = [l for l in reversed(images) if l.crop_l + l.crop_r + l.crop_t + l.crop_b > 0.01
                       and trim.intersects(l.bounds())]
            L = max(cropped, key=lambda l: round(l.w * l.h)) if cropped else None
            if L is None:
                L = cover
                L.crop_l, L.crop_r, L.crop_t, L.crop_b = 0.12, 0.05, 0.1, 0.06
                L.w, L.h = L.w * 0.83, L.h * 0.84
                L.x += 8
                L.y += 10
            w.scene().clearSelection()
            w.scene().item_for(L).setSelected(True)
            w.scene().item_for(L).sync()
            w.set_crop_mode(L, True)
            shot(w, "crop.png")
            w.set_crop_mode(None, False)

        # Tray card with spines, and the inside with the disc guide.
        for suffix, name in (("tray", "tray.png"), ("tray-inside", "tray-inside.png")):
            tab = find_tab(pr, suffix)
            if tab is None:
                print(f"   (skipped {name}: the project has no {suffix} piece)")
                continue
            reopen(tab)
            shot(w, name)

        # The two-sided export (its numbers go in the notification; a sheet of it is the
        # print preview below).
        from caseart.export import export_pdf_duplex
        pdf = tmp / "preview.pdf"
        sheets, landscape, backed = export_pdf_duplex(w.project, pdf)

        # Notifications, with an unsaved edit so the status badge matches the reminder.
        # (A layer rename: changes the project without changing what's on screen.)
        reopen(main_tab)
        w.current_piece().layers[-1].name += " "
        w.commit()
        stem = project_path.stem
        w.notifier.notify(
            f"{sheets} sheet{'s' * (sheets > 1)} ({2 * sheets} pages) saved to "
            f"{stem}-two-sided.pdf; {backed} piece{'s' * (backed != 1)} with an inside on the "
            f"back.\nPrint two-sided, flip on the {'SHORT' if landscape else 'LONG'} edge, "
            "at 100% / “actual size”.",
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
        if pick is None and d.items:                  # the biggest image in the folder
            pick = max(d.items, key=lambda f: os.path.getsize(f))
        if pick is not None:
            d.items[str(pick)].setSelected(True)
        d.path_edit.setText(art_label or tidy(art_dir))
        if art_label:
            d.places.item(0).setText(Path(art_label).name)
        pump(1.0)
        shot(d, "image-picker.png")
        d.reject()

        # Print preview: one sheet of the two-sided PDF, front and back.
        sheet = max(1, min(args.sheet, sheets))
        if shutil.which("pdftoppm"):
            first = 2 * sheet - 1
            subprocess.run(["pdftoppm", "-r", "70", "-png", "-f", str(first), "-l", str(first + 1),
                            str(pdf), str(tmp / "page")], check=True)
            imgs = [QImage(str(f)) for f in sorted(tmp.glob("page-*.png"))]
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
            print(f"   print-two-sided.png (sheet {sheet} of {sheets})")
        else:
            print("   (skipped print-two-sided.png: install poppler-utils for pdftoppm)")
        w.saved_state = w.project.state()        # no "save changes?" on close
        w.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
