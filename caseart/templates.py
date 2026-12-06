"""Case templates: printed pieces with their panels, fold lines and sizes in mm."""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PyQt6.QtCore import QRectF

USER_DIR = Path.home() / ".config/case-art/templates"

INSERT = 120.0          # jewel and slim cases take the same 120 x 120 mm insert panel

CASES = {
    "jewel": ("Jewel case", "Standard 10.4 mm case with a back tray card and spines."),
    "slim": ("Slim case", "5.2 mm case. Front insert only, no tray card or spines."),
}

# style id: (title, description, panels on the sheet)
STYLES = {
    "single": ("Single front insert", "One 120 × 120 mm sheet behind the front lid.", 1),
    "booklet": ("4-page booklet", "One sheet folded in half: front, back and two inside pages.", 2),
    "accordion3": ("Accordion foldout, 3 panels", "Zig-zag fold, 6 pages. Printed in two parts "
                   "on A4 and glued together.", 3),
    "accordion4": ("Accordion foldout, 4 panels", "Zig-zag fold, 8 pages. Printed in two parts "
                   "on A4 and glued together.", 4),
}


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


DISC = 120.0            # CD diameter
DISC_HUB = 33.0         # the tray's centre rosette / the disc's clamping ring
DISC_HOLE = 15.0        # centre hole


def disc_guide(template):
    """(centre x, centre y) of where the disc sits over a tray card inside, or None.
    The disc is centred on the visible (non-spine) panel."""
    if not template.id.endswith("tray-inside"):
        return None
    main = [p for p in template.panels if not p.spine] or template.panels
    panel = max(main, key=lambda p: p.w)
    return panel.x + panel.w / 2, template.height / 2


def _strip(tid, name, case, names, note):
    panels = [Panel(n, i * INSERT, INSERT) for i, n in enumerate(names)]
    return Template(tid, name, case, INSERT * len(names), INSERT, panels, note)


def builtin_templates():
    out = []
    for case, (case_name, _) in CASES.items():
        short = case_name.split()[0]
        out.append(_strip(f"{case}-front", f"{short} - front insert", case, ["Front"],
                          "Single sheet that sits behind the front lid."))
        out.append(_strip(f"{case}-booklet", f"{short} - booklet outside", case,
                          ["Back cover", "Front cover"],
                          "Outside of the booklet. Folds in the middle; the front cover is the "
                          "right half."))
        out.append(_strip(f"{case}-booklet-inside", f"{short} - booklet inside", case,
                          ["Inside left", "Inside right"],
                          "Inside spread. Print it on the back of the outside sheet."))
        for n in (3, 4):
            outside = [f"Outside {n - i}" for i in range(n - 1)] + ["Front cover"]
            note = ("Zig-zag folded. The front cover is the right-hand panel. Too wide for one "
                    "A4 sheet, so export splits it at a fold and adds a glue tab. If it binds "
                    "when folded, make the inner panels 1 mm narrower.")
            out.append(_strip(f"{case}-accordion{n}", f"{short} - {n}-panel accordion outside",
                              case, outside, note))
            out.append(_strip(f"{case}-accordion{n}-inside",
                              f"{short} - {n}-panel accordion inside", case,
                              [f"Inside {i + 1}" for i in range(n)],
                              "Inside of the accordion. Print it on the back of the outside sheet."))
    out.append(Template(
        "jewel-tray", "Jewel - back tray card", "jewel", 151, 118,
        [Panel("Spine", 0, 6.5, True), Panel("Back", 6.5, 138), Panel("Spine", 144.5, 6.5, True)],
        "Sits under the disc tray; the spines fold at the dashed lines. Some cases want "
        "150 x 117.5 mm, so measure yours."))
    out.append(Template(
        "jewel-tray-inside", "Jewel - tray card inside", "jewel", 151, 118,
        [Panel("Spine (hidden)", 0, 6.5, True), Panel("Inside (seen through a clear tray)", 6.5, 138),
         Panel("Spine (hidden)", 144.5, 6.5, True)],
        "The side of the tray card that faces the disc. It shows through a clear tray "
        "when the disc is out. Print it on the back of the tray card sheet; the spine "
        "strips fold away and aren't seen."))
    return out


def load_templates():
    """Built-in templates, overridden or extended by JSON files in ~/.config/case-art/templates."""
    out = {t.id: t for t in builtin_templates()}
    if USER_DIR.is_dir():
        for f in sorted(USER_DIR.glob("*.json")):
            t = Template.from_dict(json.loads(f.read_text()))
            out[t.id] = t
    return out


def pieces_for(case, style, tray=True, inside=True, tray_inside=True):
    """Template ids a new project gets for the choices on the home screen."""
    ids = {"single": [f"{case}-front"],
           "booklet": [f"{case}-booklet"] + ([f"{case}-booklet-inside"] if inside else []),
           }.get(style)
    if ids is None:                                   # accordion3 / accordion4
        ids = [f"{case}-{style}"] + ([f"{case}-{style}-inside"] if inside else [])
    if case == "jewel" and tray:
        ids.append("jewel-tray")
        if tray_inside:
            ids.append("jewel-tray-inside")
    return ids
