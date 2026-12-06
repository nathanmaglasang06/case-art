<p align="center"><img src="assets/case-art.svg" width="96" alt="Case Art icon"></p>

<h1 align="center">Case Art</h1>

<p align="center">A desktop editor for designing CD jewel case and slim case inserts and printing them on A4 at true size.</p>

![The editor with a 4-panel accordion's outside open](docs/screenshots/editor.png)

Case Art lays everything out in millimetres, matched to real case sizes. You get the trim, bleed, folds and safe area as guides. It exports a vector PDF on A4 with crop marks and fold marks, ready to print at 100% and cut out. It also exports a two-sided PDF that puts each insert's inside on the back of the same sheet.

## Contents

- [Install](#install)
- [Getting started](#getting-started)
- [Editing](#editing)
- [Tray cards and the disc guide](#tray-cards-and-the-disc-guide)
- [Adding images](#adding-images)
- [Saving and notifications](#saving-and-notifications)
- [Printing](#printing)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Templates and sizes](#templates-and-sizes)
- [Project files](#project-files)
- [Development](#development)

## Install

You need Linux with Python 3.10 or newer, PyQt6 and Pillow.

```sh
git clone https://github.com/nathanmaglasang06/case-art.git
cd case-art
./install.sh
```

The script:

- **checks for PyQt6 and Pillow**. If they're missing, it offers to install them with your package manager (apt, dnf, pacman or zypper), or with `pip --user`. It asks before using `sudo`.
- **installs the launchers** `case-art` and `caseart` into `~/.local/bin`.
- **adds Case Art to your app menu**, with its icon.
- **makes `.caseart` files open in Case Art** when you double-click them.
- **installs the man page**, so `man case-art` works.

By default the launcher runs the app from the cloned folder, so `git pull` updates it.

| Option | What it does |
|---|---|
| `--copy` | Copy the app to `~/.local/share/case-art`, so you can delete the cloned folder afterwards |
| `--prefix DIR` | Install somewhere other than `~/.local` |
| `--skip-deps` | Don't check or install PyQt6 and Pillow |
| `-y`, `--yes` | Don't ask before installing packages |
| `--uninstall` | Remove everything it installed. Your projects and settings are kept |

### Without installing

```sh
sudo apt install python3-pyqt6 python3-pil      # Debian/Ubuntu; or: pip install PyQt6 Pillow
./case-art [project.caseart]
```

### Running it

```sh
case-art                     # home screen
case-art "Mini Mix.caseart"
case-art --version
man case-art
```

## Getting started

![The home screen](docs/screenshots/home.png)

The home screen lists your recent projects. To start a new one:

1. **Case**: choose a jewel case or a slim case.
2. **Insert style**: choose a single front insert, a 4-page booklet, or a 3- or 4-panel accordion foldout.
3. **Options**: the jewel case can also have the back tray card with spines, and the tray card's inside, which shows through a clear tray. You can also choose whether to design the booklet's inside pages.

The summary shows which pieces you'll get. Each piece opens in its own tab in the editor. File → New takes you back to the home screen.

## Editing

- **Layers**: images, text, spine text, rectangles and ellipses, background colours and paint layers, with undo and redo.
- **Moving**: drag a layer to move it. Its edges and centre snap to the trim, bleed, folds, panel edges and safe area; hold **Alt** to turn snapping off. Arrow keys nudge 0.5 mm (with **Shift**: 5 mm).
- **Resizing**: the eight handles resize, and the edge you drag snaps the same way (hold **Ctrl** to stop that). Image corners keep their proportions; **Shift** frees them, and **Alt** resizes from the centre.
- **Rotating**: drag the circle above the box. **Shift** rotates in 15° steps.
- **Navigation**: scroll to zoom. Drag with the middle mouse button, or hold Space and drag, to pan.
- **Painting**: Brush (**B**) and Eraser (**E**) paint on paint layers, with size, hardness, opacity and colour settings. **Alt**-click picks a colour, and `[` and `]` change the brush size. Strokes are saved as vectors, so they print sharply.
- **Colour picker** (**I**): click anywhere on the artwork to take its colour.
  - Selected text gets it as its colour.
  - Selected shapes get it as their fill (**Shift**-click: outline).
  - It also becomes the brush colour.
  - The ⌖ button beside any colour swatch picks a colour for just that setting.

### Cropping and adjusting images

![Cropping an image](docs/screenshots/crop.png)

- **Crop**: double-click an image or press **C**, then drag the dark handles. The rest of the picture stays faintly visible around the box, and **Esc** finishes.
- **Crop to square** (**Shift+C**, or the button in the properties panel): trims the longer side equally from both ends, so the picture becomes a perfect square around its middle.
- **Adjust**: mirror, flip, brightness, contrast, saturation, hue, blur, sharpen, black & white, sepia and invert. None of these change your original file, and you can reset them all.
- **DPI check**: the properties panel shows the image's print resolution, colour-coded against 300 DPI.

### Guides

Guides are only shown on screen and never print. **Ctrl+;** hides them.

| Guide | Meaning |
|---|---|
| Black and white line | Trim, where you cut |
| Red dashed | Bleed. Artwork should reach this line |
| Blue dotted | Safe area. Keep text inside it |
| Pink dashed | Fold |
| Orange dashed circles | Where the disc sits (tray card inside only) |

## Tray cards and the disc guide

![The back tray card with spine text](docs/screenshots/tray.png)

The jewel case tray card has a 138 mm back panel between two 6.5 mm spines. **Insert → Spine text** adds rotated text to both spines.

![The tray card inside, with the disc guide](docs/screenshots/tray-inside.png)

On the **tray card inside**, orange circles show where the disc (120 mm), the tray's centre hub and the hole will sit. The inside shows through a clear tray when the disc is out. Use the circles to keep important parts of the picture from being hidden behind the disc or hub.

## Adding images

![The image picker](docs/screenshots/image-picker.png)

You can add images in three ways:
- **Insert → Image** (**Ctrl+I**) opens the image picker.
- **Drag** image files onto the canvas.
- **Paste** an image with **Ctrl+V**.

The picker:

- **Thumbnails**: shown for PNG, JPEG, WebP, TIFF, BMP and GIF. They load in the background, so big folders don't freeze the window, and it reuses your file manager's thumbnails when they're up to date.
- **Sorting**: newest first by default, or oldest first, or by name. There's also a filter box.
- **Preview**: a large view of the selected image, with its pixel size and how sharp it would print across a full 120 mm panel.
- **Getting around**: shortcuts to common folders, the project's folder and the last folder you used. Select several images with **Ctrl** or **Shift**.

## Saving and notifications

![Notifications](docs/screenshots/notifications.png)

- **Status bar**: shows **● Unsaved changes** or **✓ Saved 21:57**. Click it to save.
- **Messages**: saving, opening and exporting show a short message in the bottom-right corner, with a button when there's a next step, like **Open PDF**.
- **Reminder**: if changes stay unsaved for 5 minutes, a reminder offers **Save now**. It repeats every 10 minutes until you save.
- **Errors** stay on screen until you dismiss them, and hovering over any message keeps it up.
- **Closing safely**: closing the app, or opening another project, asks before throwing away unsaved work.

## Printing

![A sheet of a two-sided PDF: the first part of an accordion's outside, with its inside panels on the back](docs/screenshots/print-two-sided.png)

| Export | What you get |
|---|---|
| **Export PDF for printing** (**Ctrl+P**) | One side per page, several pieces per A4 sheet where they fit, with crop and fold marks |
| **Export two-sided PDF** (**Ctrl+Shift+P**) | Each sheet followed by its back, with every inside piece placed behind its outside piece |
| **Export PNGs** (**Ctrl+Shift+E**) | One 300 DPI PNG per piece, including the bleed |
| **Printer test page** | Rulers and a 120 mm square, to check your printer prints at true size |

- **Scale**: always print at **100% / "actual size"**, never "fit to page".
- **Two-sided printing**: flip on the **long edge** for portrait files and the **short edge** for landscape files. The export message and each page's footer tell you which. Duplex printers can shift the back by a millimetre or so; the 3 mm bleed covers that.
- **Accordions**: they're wider than A4, so they're split at a fold. The left part gets a 7 mm glue tab, and you glue the next part over it.
- **Preflight**: before exporting, Case Art warns about images below 200 DPI and text outside the safe area.

## Keyboard shortcuts

| Keys | Action |
|---|---|
| Ctrl+N / Ctrl+O | New project (home screen) / open |
| Ctrl+S / Ctrl+Shift+S | Save / save as |
| Ctrl+P / Ctrl+Shift+P | Export PDF / two-sided PDF |
| Ctrl+Shift+E | Export PNGs |
| Ctrl+Z / Ctrl+Shift+Z | Undo / redo |
| Ctrl+V | Paste an image |
| Ctrl+D / Delete | Duplicate / delete layer |
| Ctrl+] / Ctrl+[ | Bring forward / send backward |
| Ctrl+I / Ctrl+T / Ctrl+R | Insert image / text / rectangle |
| V / B / E / I | Move / Brush / Eraser / Picker |
| C / Shift+C | Crop / crop to square |
| Esc | Finish cropping, cancel a colour pick |
| [ / ] | Smaller / bigger brush |
| Arrow keys | Nudge 0.5 mm (Shift: 5 mm) |
| Ctrl+0 | Fit the piece to the window |
| Ctrl+; | Show / hide guides |
| F1 | Help |

## Templates and sizes

All insert panels are 120 × 120 mm. The jewel tray card is 151 × 118 mm (6.5 mm spine, 138 mm back, 6.5 mm spine).

| id | size (mm) |
|---|---|
| `jewel-front`, `slim-front` | 120 × 120 |
| `{jewel,slim}-booklet`, `-booklet-inside` | 240 × 120 |
| `{jewel,slim}-accordion3`, `-accordion3-inside` | 360 × 120 |
| `{jewel,slim}-accordion4`, `-accordion4-inside` | 480 × 120 |
| `jewel-tray`, `jewel-tray-inside` | 151 × 118 |

Cases vary slightly, so measure yours. To change a size, put a JSON file with the same `id` in `~/.config/case-art/templates/`, for example:

```json
{"id": "jewel-tray", "name": "Jewel - back tray card", "case": "jewel", "width": 150, "height": 117.5,
 "panels": [{"name": "Spine", "x": 0, "w": 6.5, "spine": true},
            {"name": "Back", "x": 6.5, "w": 137},
            {"name": "Spine", "x": 143.5, "w": 6.5, "spine": true}]}
```

Each project keeps its own copy of its templates, so changing a template doesn't affect projects you've already saved.

## Project files

A `.caseart` file is a zip containing:
- `project.json`: the pieces and layers, in millimetres;
- `assets/`: the original image files.

| Path | What it holds |
|---|---|
| `~/.config/case-art/templates/` | Custom template sizes |
| `~/.config/case-art/recent.json` | Recently opened projects |

## Development

```
case-art              launcher script
caseart/
  app.py              main window, menus, saving, exporting
  canvas.py           editing canvas: transform box, snapping, guides
  model.py            project, pieces and layers; rendering
  templates.py        case sizes, panels and folds
  export.py           PDF (single and two-sided), PNG, test page, preflight
  panels.py           layers and properties panels
  home.py             home screen
  imagepicker.py      image picker with thumbnails
  notify.py           notifications and the save badge
assets/case-art.svg   icon
packaging/            app menu entry and .caseart file type
docs/case-art.1       man page
tools/screenshots.py  regenerates docs/screenshots
install.sh            installer
```

The screenshots show a sample project: a Magdalena Bay *mini mix vol. 1* case with a 4-panel accordion and a tray card. To regenerate them after UI changes (this needs `pdftoppm`, from poppler-utils, for the print preview):

```sh
# from your own project (it works on a temporary copy, so your file isn't changed)
python3 tools/screenshots.py --project my-case.caseart --images ~/art/my-case --sheet 2

# or from a built-in demo project with generated artwork
python3 tools/screenshots.py
```

`--images` is the folder shown in the image picker, and `--sheet` picks which sheet of the two-sided PDF goes in the print preview.
