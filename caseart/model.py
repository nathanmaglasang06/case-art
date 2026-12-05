"""Project data (pieces, layers, embedded images), saving/loading and drawing.

All coordinates are millimetres. A piece's origin is the top-left corner of its trim box;
bleed extends into negative coordinates and past width/height.
"""
import hashlib
import io
import json
import uuid
import zipfile
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter, QPen, QTransform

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

    def image(self, key, adjust=(1.0, 1.0, 1.0, False), preview=False):
        k = (key, adjust, preview)
        q = self._out.get(k)
        if q is None:
            im = self.base(key, preview)
            brightness, contrast, saturation, gray = adjust
            if adjust != (1.0, 1.0, 1.0, False):
                alpha, rgb = im.getchannel("A"), im.convert("RGB")
                if gray:
                    rgb = ImageOps.grayscale(rgb).convert("RGB")
                if saturation != 1:
                    rgb = ImageEnhance.Color(rgb).enhance(saturation)
                if brightness != 1:
                    rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
                if contrast != 1:
                    rgb = ImageEnhance.Contrast(rgb).enhance(contrast)
                rgb.putalpha(alpha)
                im = rgb
            q = pil_to_qimage(im)
            if len(self._out) > 60:
                self._out.clear()
            self._out[k] = q
        return q


# ---------------------------------------------------------------- layers

class Layer:
    kind = "layer"
    COMMON = dict(name="Layer", x=0.0, y=0.0, w=40.0, h=40.0, rotation=0.0,
                  opacity=1.0, visible=True, locked=False)
    DEFAULTS = {}

    def __init__(self, **kw):
        self.id = uuid.uuid4().hex[:8]
        for k, v in {**Layer.COMMON, **self.DEFAULTS, **kw}.items():
            setattr(self, k, v)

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
    kind = "image"
    DEFAULTS = dict(name="Image", asset="", brightness=1.0, contrast=1.0, saturation=1.0,
                    grayscale=False, flip=False)

    def adjust(self):
        return (float(self.brightness), float(self.contrast), float(self.saturation),
                bool(self.grayscale))

    def dpi(self, assets):
        px_w, px_h = assets.size(self.asset)
        return min(px_w / (self.w / 25.4), px_h / (self.h / 25.4))

    def paint(self, p, assets, preview):
        img = assets.image(self.asset, self.adjust(), preview)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.flip:
            p.translate(self.w, 0)
            p.scale(-1, 1)
        p.drawImage(QRectF(0, 0, self.w, self.h), img)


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


KINDS = {c.kind: c for c in (ImageLayer, TextLayer, RectLayer)}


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
