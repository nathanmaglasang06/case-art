# Case Art

A small desktop editor for designing CD jewel case and slim case inserts and printing them on A4 at true size.

## Run

    caseart [project.caseart]      # or ./case-art from the repo

Needs Python 3, PyQt6 and Pillow.

## Workflow

1. **Home screen**: open a recent project, or start a new one.
2. **Case**: jewel case or slim case.
3. **Insert style**: single front insert, 4-page booklet, or a 3- or 4-panel accordion foldout.
4. **Options**: back tray card with spines (jewel only), and whether to design the inside pages.
5. **Editor**: each printed piece gets its own tab. File → New takes you back to the home screen.

## Editor

- **Layers**: images, text and rectangles/ellipses, which you can move, resize, rotate and fade, with undo/redo. Images keep their original pixels inside the project file, and brightness, contrast, saturation, black & white and mirroring don't change them.
- **Guides**: black/white = trim (cut line), red dashed = bleed (art should reach it), blue dotted = safe area (keep text inside), pink dashed = fold. Things snap to all of these; hold Alt to stop snapping.
- **Export**: a vector PDF on A4 at 100% scale, with crop marks and fold marks, and several pieces per sheet where they fit. Pieces wider than A4 (accordions) are split at a fold. The left part gets a 7 mm glue tab, and you glue the next part over it. Also 300 DPI PNGs and a printer test page with rulers.
- **Preflight**: warns about low-DPI images and text outside the safe area before export.

## Templates

All insert panels are 120 × 120 mm. The jewel tray card is 151 × 118 mm (6.5 mm spine, 138 mm back, 6.5 mm spine).

| id | size (mm) |
|---|---|
| `jewel-front`, `slim-front` | 120 × 120 |
| `{jewel,slim}-booklet`, `-booklet-inside` | 240 × 120 |
| `{jewel,slim}-accordion3`, `-accordion3-inside` | 360 × 120 |
| `{jewel,slim}-accordion4`, `-accordion4-inside` | 480 × 120 |
| `jewel-tray` | 151 × 118 |

Measure your own cases. To change a size, put a JSON file in `~/.config/case-art/templates/` with the same `id`, for example:

```json
{"id": "jewel-tray", "name": "Jewel - back tray card", "case": "jewel", "width": 150, "height": 117.5,
 "panels": [{"name": "Spine", "x": 0, "w": 6.5, "spine": true},
            {"name": "Back", "x": 6.5, "w": 137},
            {"name": "Spine", "x": 143.5, "w": 6.5, "spine": true}]}
```

Each project stores a copy of its templates, so changing a template doesn't affect projects you've already saved.

## Project file

`.caseart` is a zip containing `project.json` (pieces and layers, in mm) and `assets/` (the original image files).
