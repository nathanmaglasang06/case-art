# Case Art

A small desktop editor for designing CD jewel case and slim case inserts and printing them on A4 at true size.

## Run

    caseart [project.caseart]      # or ./case-art from the repo

Needs Python 3, PyQt6 and Pillow.

## What it does

- **Pieces**: a project holds the printed pieces for one case (e.g. a front insert plus a back tray card). Each piece has its own tab.
- **Layers**: images, text and rectangles/ellipses, which you can move, resize, rotate and fade, with undo/redo. Images keep their original pixels inside the project file, and brightness, contrast, saturation, black & white and mirroring don't change them.
- **Guides**: black/white = trim (cut line), red dashed = bleed (art should reach it), blue dotted = safe area (keep text inside), pink dashed = fold. Things snap to all of these; hold Alt to stop snapping.
- **Export**: a vector PDF on A4 at 100% scale, with crop marks and fold marks, and several pieces per sheet where they fit (e.g. front + tray card on one portrait page; booklets go landscape). Also 300 DPI PNGs and a printer test page with rulers.
- **Preflight**: warns about low-DPI images and text outside the safe area before export.

## Templates

| id | size (mm) | panels |
|---|---|---|
| jewel-front | 120 × 120 | front |
| jewel-booklet / -inside | 240 × 120 | 2 × 120 |
| jewel-tray | 151 × 118 | 6.5 spine, 138 back, 6.5 spine |
| slim-front | 120 × 120 | front |
| slim-folded / -inside | 240 × 120 | 2 × 120 |

Measure your own cases. To change a size or add a format, copy a JSON file from `templates/` to `~/.config/case-art/templates/` and edit it. A file with the same `id` replaces the built-in one. Each project stores a copy of its templates, so editing a template doesn't change projects you've already saved.

## Project file

`.caseart` is a zip containing `project.json` (pieces and layers, in mm) and `assets/` (the original image files).
