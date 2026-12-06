# Case Art

A small desktop editor for designing CD jewel case and slim case inserts and printing them on A4 at true size.

## Run

    caseart [project.caseart]      # or ./case-art from the repo

Needs Python 3, PyQt6 and Pillow.

## Workflow

1. **Home screen**: open a recent project, or start a new one.
2. **Case**: jewel case or slim case.
3. **Insert style**: single front insert, 4-page booklet, or a 3- or 4-panel accordion foldout.
4. **Options**: back tray card with spines (jewel only), the tray card's inside (shows through a clear tray), and whether to design the inside pages.
5. **Editor**: each printed piece gets its own tab. File → New takes you back to the home screen.

## Editor

- **Layers**: images, text, rectangles/ellipses and paint layers, with undo/redo.
- **Transform box**: drag to move, with snapping to edges, folds and guides (Alt turns snapping off).
  - 8 handles resize the layer. Image corners keep their proportions; Shift frees them, and Alt resizes from the centre.
  - Resized edges snap to the same edges, folds and guides as moving does (Ctrl turns it off).
  - The circle above the box rotates it; Shift snaps to 15° steps.
  - Arrow keys nudge 0.5 mm (Shift: 5 mm).
- **Navigation**: scroll to zoom; drag with the middle mouse button or Space to pan.
- **Image tools**: crop (double-click the image or press C; Esc finishes), crop to a perfect square (Shift+C, or the button in the properties panel), mirror/flip, brightness, contrast, saturation, hue, blur, sharpen, black & white, sepia and invert. None of these change the original image file, and you can reset them.
- **Brushes**: Brush (B) and Eraser (E) paint on paint layers.
  - Settings: size, hardness (soft airbrush up to hard edge), opacity and colour.
  - Alt-click picks a colour; `[` and `]` change the size.
  - If no paint layer is selected, painting creates one. The eraser only affects paint layers.
  - Strokes are saved as vector paths, so they stay sharp when printed.
- **Colour picker** (I): click anywhere on the artwork to take its colour. Selected text
  layers get it as their colour, selected shapes as their fill (Shift-click: outline), and
  it becomes the brush colour. The ⌖ button beside any colour swatch in the properties
  panel picks a colour for just that setting, then returns to the previous tool.
  It samples the artwork itself, so guides and handles never get in the way.
- **Guides**: black/white = trim (cut line), red dashed = bleed (art should reach it), blue dotted = safe area (keep text inside), pink dashed = fold, orange dashed circles = where the disc (120 mm), the tray's centre hub and the hole sit, on the tray card inside. Use them to keep important art from being hidden behind the disc. Guides are never printed.
- **Export**: a vector PDF on A4 at 100% scale, with crop marks and fold marks, and several pieces per sheet where they fit. Pieces wider than A4 (accordions) are split at a fold. The left part gets a 7 mm glue tab, and you glue the next part over it. Also 300 DPI PNGs and a printer test page with rulers.
- **Two-sided export** (Ctrl+Shift+P): the same layout, with each sheet followed by its back. Booklet, accordion and tray card insides are printed behind their outsides automatically, so you don't have to line them up by hand. Print two-sided, flipping on the long edge (or the short edge if the PDF is landscape, which happens when an accordion part needs it); the export dialog tells you which. Pieces without an inside get a blank back.
- **Image picker**: Insert → Image opens a picker with thumbnails (loaded in the background, using the desktop's thumbnail cache when it can) and a large preview showing pixel size and how sharp it prints on a 120 mm panel. Sorted newest first by default (or oldest first, or by name), with a name filter, folder shortcuts and multi-select.
- **Notifications**: saving, opening and exporting show a short message in the bottom-right corner, with a button where there's something to do next (Open PDF, Save as…). The status bar shows whether you have unsaved changes and when you last saved; click it to save. If changes stay unsaved for 5 minutes you get a reminder with a Save now button (every 10 minutes after that). Errors stay until you dismiss them, and hovering over a message keeps it on screen.
- **Preflight**: warns about low-DPI images and text outside the safe area before export.

## Templates

All insert panels are 120 × 120 mm. The jewel tray card is 151 × 118 mm (6.5 mm spine, 138 mm back, 6.5 mm spine).

| id | size (mm) |
|---|---|
| `jewel-front`, `slim-front` | 120 × 120 |
| `{jewel,slim}-booklet`, `-booklet-inside` | 240 × 120 |
| `{jewel,slim}-accordion3`, `-accordion3-inside` | 360 × 120 |
| `{jewel,slim}-accordion4`, `-accordion4-inside` | 480 × 120 |
| `jewel-tray`, `jewel-tray-inside` | 151 × 118 |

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
