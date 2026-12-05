"""Project data (pieces, layers, embedded images), saving/loading and drawing.

All coordinates are millimetres. A piece's origin is the top-left corner of its trim box;
bleed extends into negative coordinates and past width/height.
"""
import copy
import hashlib
import io
import json
import math
import uuid
import zipfile
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QRadialGradient,
    QTransform)

from .templates import Template

PT_MM = 25.4 / 72          # one typographic point in mm
BASE_PX = 100              # fonts are laid out at this pixel size, then scaled to mm
PREVIEW_PX = 1600          # longest side of on-screen image previews
FORMAT_VERSION = 1


def pil_to_qimage(im):
    im = im.convert("RGBA")
    q = QImage(im.tobytes(), im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888)
    return q.copy()


class Assets:
    """Image files embedded in the project, keyed by content hash."""

    def __init__(self):
        self.data = {}
        self._base, self._out, self._size = {}, {}, {}

    def add_bytes(self, raw, ext=".png"):
        Image.open(io.BytesIO(raw)).verify()          # raises if it isn't an image
        key = hashlib.sha1(raw).hexdigest()[:16] + ext.lower()
        self.data[key] = raw
        return key

    def add_file(self, path):
        path = Path(path)
        return self.add_bytes(path.read_bytes(), path.suffix or ".png")

    def _open(self, key):
        return ImageOps.exif_transpose(Image.open(io.BytesIO(self.data[key])))

    def size(self, key):
        """Pixel size after EXIF rotation."""
        if key not in self._size:
            self._size[key] = self._open(key).size
        return self._size[key]

    def base(self, key, preview):
        k = (key, preview)
        if k not in self._base:
            im = self._open(key).convert("RGBA")
            if preview:
                im.thumbnail((PREVIEW_PX, PREVIEW_PX), Image.Resampling.LANCZOS)
            self._base[k] = im
        return self._base[k]

    def image(self, key, adjust=None, preview=False):
        adjust = adjust or NEUTRAL
        k = (key, adjust, preview)
        q = self._out.get(k)
        if q is None:
            im = self.base(key, preview)
            if adjust != NEUTRAL:
                im = process(im, adjust)
            q = pil_to_qimage(im)
            if len(self._out) > 60:
                self._out.clear()
            self._out[k] = q
        return q


# brightness, contrast, saturation, hue (deg), gray, sepia, invert, blur (fraction of width), sharpen
NEUTRAL = (1.0, 1.0, 1.0, 0.0, False, False, False, 0.0, 0.0)


def process(im, adjust):
    brightness, contrast, saturation, hue, gray, sepia, invert, blur, sharpen = adjust
    alpha, rgb = im.getchannel("A"), im.convert("RGB")
    if gray or sepia:
        g = ImageOps.grayscale(rgb)
        rgb = (ImageOps.colorize(g, "#1e130a", "#fff6e6", mid="#a27c55") if sepia
               else g.convert("RGB"))
    if hue:
        h, sat, v = rgb.convert("HSV").split()
        shift = round(hue / 360 * 256)
        h = h.point(lambda x: (x + shift) % 256)
        rgb = Image.merge("HSV", (h, sat, v)).convert("RGB")
    if saturation != 1:
        rgb = ImageEnhance.Color(rgb).enhance(saturation)
    if brightness != 1:
        rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
    if contrast != 1:
        rgb = ImageEnhance.Contrast(rgb).enhance(contrast)
    if invert:
        rgb = ImageOps.invert(rgb)
    if blur > 0:
        radius = blur * rgb.width            # scales with the image, so previews match prints
        if radius >= 0.3:
            rgb = rgb.filter(ImageFilter.GaussianBlur(radius))
    if sharpen > 0:
        rgb = rgb.filter(ImageFilter.UnsharpMask(max(1.0, rgb.width / 600), round(sharpen * 120), 2))
    rgb.putalpha(alpha)
    return rgb


# ---------------------------------------------------------------- layers

class Layer:
    kind = "layer"
    COMMON = dict(name="Layer", x=0.0, y=0.0, w=40.0, h=40.0, rotation=0.0,
                  opacity=1.0, visible=True, locked=False)
    DEFAULTS = {}

    def __init__(self, **kw):
        self.id = uuid.uuid4().hex[:8]
        for k, v in {**Layer.COMMON, **self.DEFAULTS, **kw}.items():
            setattr(self, k, copy.deepcopy(v))

    def fields(self):
        return list(dict.fromkeys(["id", *Layer.COMMON, *self.DEFAULTS]))

    def to_dict(self):
        return {"kind": self.kind, **{f: getattr(self, f) for f in self.fields()}}

    @staticmethod
    def from_dict(d):
        d = dict(d)
        return KINDS[d.pop("kind")](**d)

    def clone(self):
        d = self.to_dict()
        d.pop("id")
        return Layer.from_dict(d)

    def transform(self):
        """Local box (0,0,w,h) to piece coordinates; rotation is about the box centre."""
        t = QTransform()
        t.translate(self.x + self.w / 2, self.y + self.h / 2)
        t.rotate(self.rotation)
        t.translate(-self.w / 2, -self.h / 2)
        return t

    def bounds(self):
        return self.transform().mapRect(QRectF(0, 0, self.w, self.h))

    def paint(self, p, assets, preview):
        raise NotImplementedError


class ImageLayer(Layer):
    """A picture. crop_* are fractions of the source image trimmed off each side;
    w/h is the size of the part that is left."""
    kind = "image"
    DEFAULTS = dict(name="Image", asset="", brightness=1.0, contrast=1.0, saturation=1.0,
                    hue=0.0, grayscale=False, sepia=False, invert=False, blur=0.0, sharpen=0.0,
                    flip=False, flip_v=False, crop_l=0.0, crop_t=0.0, crop_r=0.0, crop_b=0.0)
    ADJUST_FIELDS = ("brightness", "contrast", "saturation", "hue", "grayscale", "sepia",
                     "invert", "blur", "sharpen")

    def visible_frac(self):
        return 1 - self.crop_l - self.crop_r, 1 - self.crop_t - self.crop_b

    def full_size(self):
        fw, fh = self.visible_frac()
        return self.w / fw, self.h / fh

    def visible_px(self, assets):
        px_w, px_h = assets.size(self.asset)
        fw, fh = self.visible_frac()
        return px_w * fw, px_h * fh

    def adjust(self):
        blur = round(self.blur / self.full_size()[0], 5) if self.blur > 0 else 0.0
        return (float(self.brightness), float(self.contrast), float(self.saturation),
                float(self.hue), bool(self.grayscale), bool(self.sepia), bool(self.invert),
                blur, float(self.sharpen))

    def dpi(self, assets):
        vw, vh = self.visible_px(assets)
        return min(vw / (self.w / 25.4), vh / (self.h / 25.4))

    def ghost_rect(self):
        """The whole uncropped image, in local coordinates (what crop mode shows faded)."""
        fw, fh = self.full_size()
        x = -(self.crop_r if self.flip else self.crop_l) * fw
        y = -(self.crop_b if self.flip_v else self.crop_t) * fh
        return QRectF(x, y, fw, fh)

    def paint(self, p, assets, preview, ghost=False):
        img = assets.image(self.asset, self.adjust(), preview)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.flip:
            p.translate(self.w, 0)
            p.scale(-1, 1)
        if self.flip_v:
            p.translate(0, self.h)
            p.scale(1, -1)
        iw, ih = img.width(), img.height()
        fw, fh = self.visible_frac()
        if ghost:
            full_w, full_h = self.full_size()
            p.save()
            p.setOpacity(p.opacity() * 0.3)
            p.drawImage(QRectF(-self.crop_l * full_w, -self.crop_t * full_h, full_w, full_h), img)
            p.restore()
        p.drawImage(QRectF(0, 0, self.w, self.h), img,
                    QRectF(self.crop_l * iw, self.crop_t * ih, fw * iw, fh * ih))


class TextLayer(Layer):
    kind = "text"
    DEFAULTS = dict(name="Text", text="Text", family="Sans Serif", size=14.0, bold=False,
                    italic=False, color="#000000", align="left", spacing=100.0,
                    w=60.0, h=10.0)
    ALIGN = {"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter,
             "right": Qt.AlignmentFlag.AlignRight}

    def font(self):
        f = QFont(self.family)
        f.setPixelSize(BASE_PX)
        f.setBold(bool(self.bold))
        f.setItalic(bool(self.italic))
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, float(self.spacing))
        f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        return f

    def scale(self):
        return self.size * PT_MM / BASE_PX

    def flags(self):
        return (self.ALIGN.get(self.align, Qt.AlignmentFlag.AlignLeft).value
                | Qt.AlignmentFlag.AlignTop.value | Qt.TextFlag.TextWordWrap.value)

    def measure(self):
        """Set the height from the text, wrapped at the box width."""
        s = self.scale()
        fm = QFontMetricsF(self.font())
        r = fm.boundingRect(QRectF(0, 0, self.w / s, 1e6), self.flags(), self.text or " ")
        self.h = max(r.height(), fm.height()) * s

    def paint(self, p, assets, preview):
        s = self.scale()
        p.scale(s, s)
        p.setFont(self.font())
        p.setPen(QColor(self.color))
        p.drawText(QRectF(0, 0, self.w / s, self.h / s + BASE_PX), self.flags(), self.text)


class RectLayer(Layer):
    kind = "rect"
    DEFAULTS = dict(name="Rectangle", fill="#ffffff", fill_on=True, stroke="#000000",
                    stroke_w=0.0, radius=0.0, ellipse=False)

    def paint(self, p, assets, preview):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sw = float(self.stroke_w)
        if sw > 0:
            pen = QPen(QColor(self.stroke), sw)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            p.setPen(pen)
        else:
            p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(self.fill)) if self.fill_on else Qt.BrushStyle.NoBrush)
        r = QRectF(0, 0, self.w, self.h).adjusted(sw / 2, sw / 2, -sw / 2, -sw / 2)
        if self.ellipse:
            p.drawEllipse(r)
        elif self.radius > 0:
            p.drawRoundedRect(r, self.radius, self.radius)
        else:
            p.drawRect(r)


def _stamps(pts, spacing):
    out = [QPointF(*pts[0])]
    carry = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg == 0:
            continue
        t = spacing - carry
        while t <= seg:
            out.append(QPointF(x0 + (x1 - x0) * t / seg, y0 + (y1 - y0) * t / seg))
            t += spacing
        carry = seg - (t - spacing)
    return out


def draw_stroke(p, s):
    """One brush stroke: {"p": [[x, y]...], "c": colour, "w": width, "h": hardness 0-1,
    "o": opacity 0-1, "e": eraser}."""
    pts, width = s["p"], s["w"]
    hard, op, erase = s.get("h", 1.0), s.get("o", 1.0), s.get("e", False)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if erase:
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
    color = QColor("black") if erase else QColor(s["c"])
    if hard >= 0.95:
        color.setAlphaF(op)
        p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath(QPointF(*pts[0]))
        if len(pts) == 1:
            path.lineTo(pts[0][0] + 0.001, pts[0][1])
        for x, y in pts[1:]:
            path.lineTo(x, y)
        p.drawPath(path)
    else:
        # Soft brush: overlapping radial stamps build up like an airbrush.
        r = width / 2
        solid, clear = QColor(color), QColor(color)
        solid.setAlphaF(max(0.02, op * 0.3))
        clear.setAlphaF(0)
        p.setPen(Qt.PenStyle.NoPen)
        for c in _stamps(pts, max(width * 0.12, 0.05)):
            g = QRadialGradient(c, r)
            g.setColorAt(0, solid)
            g.setColorAt(max(0.0, min(hard, 0.94)), solid)
            g.setColorAt(1, clear)
            p.setBrush(g)
            p.drawEllipse(c, r, r)
    p.restore()


class DrawLayer(Layer):
    """Freehand brush strokes. Strokes are stored in the layer's original size (base_w x
    base_h) and stretch with it when the layer is resized."""
    kind = "paint"
    DEFAULTS = dict(name="Paint", base_w=0.0, base_h=0.0, strokes=[])

    def __init__(self, **kw):
        super().__init__(**kw)
        self.base_w = self.base_w or self.w
        self.base_h = self.base_h or self.h
        self._cache = {}

    def paint(self, p, assets, preview):
        if not self.strokes:
            return
        p.setClipRect(QRectF(0, 0, self.w, self.h), Qt.ClipOperation.IntersectClip)
        if not any(s.get("e") for s in self.strokes):
            p.scale(self.w / self.base_w, self.h / self.base_h)      # pure vector, crisp at any size
            for s in self.strokes:
                draw_stroke(p, s)
            return
        p.drawImage(QRectF(0, 0, self.w, self.h), self._raster(8 if preview else 12))

    def _raster(self, k):
        """Erasing needs a transparent canvas: render to an image (k px per mm), reusing the
        finished strokes so only the newest one is redrawn while painting."""
        k = min(k, math.sqrt(30e6 / (self.w * self.h)))
        W, H = max(1, round(self.w * k)), max(1, round(self.h * k))
        n = len(self.strokes)
        done, base = self._cache.get((W, H), (0, None))
        if base is None or done > n - 1:
            done, base = 0, QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
            base.fill(Qt.GlobalColor.transparent)
        if done < n - 1:
            self._draw_onto(base, self.strokes[done:n - 1])
            done = n - 1
        self._cache[(W, H)] = (done, base)
        out = base.copy()
        self._draw_onto(out, self.strokes[n - 1:])
        return out

    def _draw_onto(self, img, strokes):
        p = QPainter(img)
        p.scale(img.width() / self.base_w, img.height() / self.base_h)
        for s in strokes:
            draw_stroke(p, s)
        p.end()


KINDS = {c.kind: c for c in (ImageLayer, TextLayer, RectLayer, DrawLayer)}


# ---------------------------------------------------------------- project

class Piece:
    """One printed piece (e.g. a front insert) and its layers, bottom first."""

    def __init__(self, template, layers=None):
        self.template = template
        self.layers = layers or []

    def to_dict(self):
        return {"template": self.template.to_dict(), "layers": [l.to_dict() for l in self.layers]}

    @classmethod
    def from_dict(cls, d):
        return cls(Template.from_dict(d["template"]), [Layer.from_dict(l) for l in d["layers"]])


class Project:
    def __init__(self, templates=()):
        self.bleed = 3.0
        self.safe = 3.0
        self.pieces = [Piece(t) for t in templates]
        self.assets = Assets()

    def to_dict(self):
        return {"version": FORMAT_VERSION, "bleed": self.bleed, "safe": self.safe,
                "pieces": [p.to_dict() for p in self.pieces]}

    def state(self):
        return json.dumps(self.to_dict(), sort_keys=True)

    def set_state(self, s):
        d = json.loads(s)
        self.bleed, self.safe = d["bleed"], d["safe"]
        self.pieces = [Piece.from_dict(p) for p in d["pieces"]]

    def used_assets(self):
        return {l.asset for p in self.pieces for l in p.layers if isinstance(l, ImageLayer)}

    def save(self, path):
        path = Path(path)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with zipfile.ZipFile(tmp, "w") as z:
            z.writestr("project.json", json.dumps(self.to_dict(), indent=1))
            for key in sorted(self.used_assets()):
                z.writestr("assets/" + key, self.assets.data[key], zipfile.ZIP_STORED)
        tmp.replace(path)

    @classmethod
    def load(cls, path):
        proj = cls()
        with zipfile.ZipFile(path) as z:
            proj.set_state(z.read("project.json").decode())
            for name in z.namelist():
                if name.startswith("assets/") and not name.endswith("/"):
                    proj.assets.data[name[len("assets/"):]] = z.read(name)
        return proj


def render_piece(p, project, piece, preview=False, clip=None):
    """Draw a piece's layers in mm coordinates, clipped to the bleed box (or `clip`)."""
    p.save()
    p.setClipRect(clip if clip is not None else piece.template.bleed_rect(project.bleed))
    for layer in piece.layers:
        if not layer.visible:
            continue
        p.save()
        p.setTransform(layer.transform(), True)
        p.setOpacity(layer.opacity)
        layer.paint(p, project.assets, preview)
        p.restore()
    p.restore()
