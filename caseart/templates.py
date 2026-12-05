"""Case templates: printed pieces with their panels, fold lines and sizes in mm."""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PyQt6.QtCore import QRectF

BUILTIN_DIR = Path(__file__).resolve().parent.parent / "templates"
USER_DIR = Path.home() / ".config/case-art/templates"

# What "File > New" offers: a name and the pieces it creates.
PRESETS = [
    ("Jewel case: front insert + tray card", ["jewel-front", "jewel-tray"]),
    ("Jewel case: booklet (outside + inside) + tray card",
     ["jewel-booklet", "jewel-booklet-inside", "jewel-tray"]),
    ("Slim case: front insert", ["slim-front"]),
    ("Slim case: folded insert (outside + inside)", ["slim-folded", "slim-folded-inside"]),
]


@dataclass
class Panel:
    name: str
    x: float
    w: float
    spine: bool = False


@dataclass
class Template:
    id: str
    name: str
    case: str
    width: float
    height: float
    panels: list = field(default_factory=list)
    note: str = ""

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        d["panels"] = [Panel(**p) for p in d.get("panels", [])] or [Panel("Front", 0, d["width"])]
        return cls(**d)

    def to_dict(self):
        return asdict(self)

    @property
    def folds(self):
        return [p.x for p in self.panels[1:]]

    def trim_rect(self):
        return QRectF(0, 0, self.width, self.height)

    def bleed_rect(self, bleed):
        return QRectF(-bleed, -bleed, self.width + 2 * bleed, self.height + 2 * bleed)

    def panel_rect(self, panel):
        return QRectF(panel.x, 0, panel.w, self.height)

    def safe_rect(self, panel, safe):
        # Spines are too narrow for the normal margin, so only keep a hair off the folds.
        dx = min(0.5, panel.w / 4) if panel.spine else safe
        return self.panel_rect(panel).adjusted(dx, safe, -dx, -safe)

    def cover_rect(self, panel, bleed):
        """Panel area plus bleed on every side that is an outer edge of the piece."""
        r = self.panel_rect(panel).adjusted(0, -bleed, 0, bleed)
        if panel.x <= 0.01:
            r.setLeft(-bleed)
        if panel.x + panel.w >= self.width - 0.01:
            r.setRight(self.width + bleed)
        return r


def load_templates():
    """Built-in templates, overridden or extended by JSON files in ~/.config/case-art/templates."""
    out = {}
    for folder in (BUILTIN_DIR, USER_DIR):
        if folder.is_dir():
            for f in sorted(folder.glob("*.json")):
                t = Template.from_dict(json.loads(f.read_text()))
                out[t.id] = t
    return out
