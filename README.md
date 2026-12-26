<p align="center">
  <img src="assets/one4all-256.png" alt="One4All logo" width="128">
</p>

# One4All

**Capture, annotate and organize screenshots on Linux and Windows.** One4All is a free, open-source (MIT) screen capture tool with a full annotation editor and a built-in capture library. It is based on SnagPak by Joseph Palmer. It is written in Python with Qt (PySide6) and Pillow, and works on **Linux (Wayland and X11)** and on **Windows 10 and 11**.

![One4All editor with the Insert tool](screenshots/editor_v4_insert.png)

| Built-in stamp library | Vertical Cut Out |
| --- | --- |
| ![Stamp library](screenshots/insert_library_dialog.png) | ![Vertical Cut Out](screenshots/cutout_vertical_view.png) |

![Capture library with the sidebar on the right](screenshots/library_view.png)

## Features

- **Instant region capture.** Press <kbd>Print Screen</kbd>, click and drag a box, and release: the region is captured as soon as you let go of the mouse. No extra Capture button. Press <kbd>Esc</kbd> or right-click to cancel.
- **Print Screen by default.** <kbd>Print Screen</kbd> is the capture key inside One4All, and on GNOME you can bind it globally with one command or from Settings.
- **Wayland-native capture** through the XDG Desktop Portal, with fallbacks to `gnome-screenshot`, `grim`, `spectacle` and Qt.
- **Transparent canvas.** Expanding the canvas adds transparent space (shown over a checkerboard), and copying to the clipboard keeps the alpha channel, so transparency survives when you paste into documents.
- **Floating objects with hover edit boxes.** Hover over or click any object you drew to select it and open its edit box. The toolbar and the editor bar switch to that object's tool. The first click on empty canvas deselects.
- **Arrows and lines.** Color, thickness, shadow, start and end caps (None, Open Arrow, Filled, Stealth, Circle, Diamond, Square), solid, dashed or dotted lines, and curved arrows shaped with two draggable control points.
- **Shapes and ellipses.** Stroke color, fill or transparent center, thickness, solid/dashed/dotted borders, shadow, and switching the shape in place.
- **Callouts.** Rectangle, rounded, circle and oval callouts with a draggable tail. Double-click to edit the text while the font edit box stays open beside it.
- **Steps.** Numbered or lettered badges in several shapes. Double-click to change the label, and edit the text from the editor bar's **Text** field too.
- **Text** with font family, size, color, bold, italic, underline, outline color and thickness, and shadow.
- **Free Draw** in two modes: *Float Draw* (an editable, movable object) and *Flat Draw* (painted straight onto the image), with Smooth, Chalk/Pencil, Spray Paint (Fine) and Spray Paint (Heavy) textures.
- **Eraser** with circle or square shape and adjustable size. It erases to transparency by default, or to a color you choose, and only affects flattened pixels.
- **Highlighter** (color and opacity), **Blur** (Gaussian, Pixelate, Box Blur) and **Fill** (flood fill, including transparent areas, with custom colors).
- **Cut Out** instead of crop: make a horizontal or vertical cut with two clicks to remove a band across the whole image, with Smooth, Blurred Edges, Saw Tooth, Wave Edge or Torn Paper edges.
- **Effects** for the whole image or a single selected item: color filters, greyscale, invert, sharpen, rotate, opacity, drop shadow, border and torn edge.
- **Insert**: 55 original built-in transparent stamps in six categories, or import your own PNG, SVG, WebP or JPG. Inserted images can be resized, recolored and made more or less opaque.
- **Select box.** Drag a persistent selection box, resize it by its handles, then right-click to copy the flattened area and right-click to paste it elsewhere as a movable layer.
- **Library sidebar on the right**, open by default, organized by Dates, Folders and Tags. Captures are saved as real PNG files in `~/Pictures/One4All`, with subfolders that mirror the folders in the app.
- **Sticky settings.** Each tool remembers the settings you last used.
- **Record simulation.** Choose **Record simulation** (or <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>R</kbd>), do the task in the real app, and each click becomes a sim step. Pause with <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F8</kbd> and stop with <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F9</kbd>. A red always-on-top control shows that recording is on. Typed text is stored in the project, so pause before entering secrets. Recording needs Windows, or Linux on X11; Wayland is not supported yet. When recording stops, the course opens in the Course editor.
- **Course editor.** Open **Course** (or <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>E</kbd>) to edit a lesson as one scrolling page of blocks. A software simulation can be recorded or started blank and filled from existing screenshots. Selecting a step opens a large canvas: drag or resize the hotspot and masks, zoom with Ctrl and the mouse wheel, and jump between steps on the filmstrip. Save writes `course.json`. Preview opens the existing web player. Export defaults to SCORM 1.2. The Course menu exports a Word storyboard and imports reviewed edits after showing the change report. The screenshot library lists shared screens, replaces one everywhere it is used, and suggests similar screens. Each lesson can declare learning objectives, and quiz items and Test Me steps can be tagged to them.

## Install

### Windows 10 / 11 (installer or portable)

Download one of these from the [Releases](https://github.com/ltang89/snagpak_One4All/releases) page:

- `One4All-4.0.0-windows-x64-setup.exe`: a per-user installer. Run it and follow the prompts; it does not need administrator rights. Start One4All from the Start menu or the desktop shortcut.
- `One4All-4.0.0-windows-x64-portable.zip`: a portable build. Extract the zip anywhere and run `One4All\One4All.exe`.

On Windows, <kbd>Print Screen</kbd> (or <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Print Screen</kbd>) starts a region capture globally, and captures are saved in `%USERPROFILE%\Pictures\One4All`. If `%USERPROFILE%\Pictures\SnagPak` already exists and the One4All folder does not, One4All keeps using the old folder in place.

### Debian / Ubuntu / Linux Mint / Pop!_OS (.deb)

Download `one4all_4.0.0_all.deb` from the [Releases](https://github.com/ltang89/snagpak_One4All/releases) page, then:

```bash
sudo apt install ./one4all_4.0.0_all.deb
one4all
```

The `.deb` needs Python 3.10+, Pillow, and PySide6. Ubuntu 24.04 does not ship PySide6 packages, so install PySide6 with `python3 -m pip install --user PySide6-Essentials` if the launcher reports it missing.

To remove it: `sudo apt remove one4all`

### AppImage (portable, any distribution, no installation)

Download `One4All-4.0.0-x86_64.AppImage` from the [Releases](https://github.com/ltang89/snagpak_One4All/releases) page. It bundles Python, PySide6 and Pillow, so nothing else needs to be installed. Then:

```bash
chmod +x One4All-4.0.0-x86_64.AppImage
./One4All-4.0.0-x86_64.AppImage
```

If it does not start and complains about `libfuse.so.2` (newer Ubuntu releases no longer install FUSE 2 by default), either install it with `sudo apt install libfuse2t64` (or `libfuse2` on older releases) or run the AppImage without FUSE:

```bash
./One4All-4.0.0-x86_64.AppImage --appimage-extract-and-run
```

Keep the `.AppImage` file in a permanent place (for example `~/Applications`), because the **Bind in GNOME (Wayland)** button in Settings points the Print Screen shortcut at the AppImage file itself. To remove it, just delete the file.

To build the AppImage yourself: `python3 scripts/build_appimage.py` (writes `One4All-<version>-x86_64.AppImage` and updates `SHA256SUMS.txt` in an output folder (default `/workspace/one4all-release`), or pass `--out DIR`).

### Universal installer (Ubuntu, Fedora, Arch, openSUSE and others)

Download and extract `one4all-4.0.0-linux.tar.gz` from the [Releases](https://github.com/ltang89/snagpak_One4All/releases) page, then:

```bash
tar -xzf one4all-4.0.0-linux.tar.gz
cd one4all
./install.sh --venv
~/.local/bin/one4all
```

`--venv` installs PySide6 and Pillow into a private virtualenv inside the extracted folder, so it works the same on every distribution. If you prefer your distribution's packages, install them and run `./install.sh` without `--venv`:

| Distribution | Dependencies |
| --- | --- |
| Debian / Ubuntu / Mint / Pop!_OS | `sudo apt install python3 python3-venv python3-pil` then `python3 -m pip install --user PySide6-Essentials` |
| Fedora | `sudo dnf install python3 python3-pillow` then `python3 -m pip install --user PySide6-Essentials` |
| Arch Linux / Manjaro | `sudo pacman -S python python-pyside6 python-pillow` |
| openSUSE | `sudo zypper install python3 python3-pip python3-Pillow` then `python3 -m pip install --user PySide6-Essentials` |

The installer adds `~/.local/bin/one4all` (plus a `snagpak` alias for one release), an app-grid entry, the app icon and AppStream metadata, and uses `~/Pictures/One4All`. If `~/Pictures/SnagPak` already exists and `~/Pictures/One4All` does not, the old folder is used in place. Keep the extracted folder where it is, because the launcher runs the code from it.

### Run from source

```bash
git clone https://github.com/ltang89/snagpak_One4All.git
cd snagpak_One4All
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/one4all
```

Or, with the dependencies installed: `python3 -m one4all`

### Bind Print Screen globally (GNOME Wayland)

```bash
./install.sh --bind-print
```

This registers a GNOME custom shortcut so <kbd>Print Screen</kbd> starts a One4All region capture. You can also click **Bind in GNOME (Wayland)** in One4All's Settings. On other desktops, add a custom shortcut that runs `one4all --capture region`.

### Uninstall the per-user install

```bash
./install.sh --uninstall
```

This removes the launcher, desktop entry and icons. Your captures in `~/Pictures/One4All` (and any existing `~/Pictures/SnagPak` folder) are kept.

## Wayland and X11

- **Wayland:** Wayland does not let applications read the screen directly, so One4All asks the XDG Desktop Portal for a silent full-screen grab and then shows its own selection overlay. Install `xdg-desktop-portal` and the portal backend for your desktop (`xdg-desktop-portal-gnome`, `-kde`, `-wlr`, ...). If the portal is unavailable, One4All falls back to `gnome-screenshot`, `grim` (wlroots compositors such as Sway) or `spectacle` (KDE).
- **X11:** One4All uses the portal when available and otherwise grabs the screen directly through Qt, or uses `gnome-screenshot` / `spectacle`.
- Window capture uses the desktop's own window picker through the portal where supported.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| <kbd>Print Screen</kbd> | Capture a region (configurable in Settings) |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>W</kbd> | Capture a window |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F</kbd> | Capture the full screen |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>R</kbd> | Record a software simulation |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F8</kbd> | Pause or resume simulation recording |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F9</kbd> | Stop simulation recording |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>E</kbd> | Open the Course editor |
| <kbd>Ctrl</kbd>+<kbd>S</kbd> | Save the open course (Course editor) |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd> | Undo / redo a course edit |
| <kbd>Ctrl</kbd>+<kbd>P</kbd> | Preview the open course |
| <kbd>Alt</kbd>+<kbd>Down</kbd> / <kbd>Alt</kbd>+<kbd>Up</kbd> | Next / previous simulation step |
| <kbd>Enter</kbd> | Edit the selected step caption |
| Arrow keys | Nudge the selected hotspot or mask (Shift resizes, Ctrl moves by 10 px) |
| <kbd>Ctrl</kbd>+mouse wheel | Zoom the simulation step canvas |
| <kbd>Ctrl</kbd>+<kbd>0</kbd> / <kbd>Ctrl</kbd>+<kbd>1</kbd> | Fit the step canvas / show it at 100% |
| <kbd>V</kbd> | Select |
| <kbd>P</kbd> | Draw |
| <kbd>K</kbd> | Erase |
| <kbd>A</kbd> | Arrow |
| <kbd>L</kbd> | Line |
| <kbd>R</kbd> | Shape |
| <kbd>E</kbd> | Ellipse |
| <kbd>C</kbd> | Callout |
| <kbd>T</kbd> | Text |
| <kbd>H</kbd> | Highlight |
| <kbd>B</kbd> | Blur |
| <kbd>N</kbd> | Step |
| <kbd>G</kbd> | Fill |
| <kbd>X</kbd> | Cut Out |
| <kbd>I</kbd> | Insert |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd> | Undo / Redo |
| <kbd>Ctrl</kbd>+<kbd>C</kbd> / <kbd>Ctrl</kbd>+<kbd>V</kbd> | Copy / paste the selection |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>C</kbd> | Copy the image to the clipboard |
| <kbd>Ctrl</kbd>+<kbd>S</kbd> | Save / export |
| <kbd>Delete</kbd> | Delete the selected object |
| <kbd>Esc</kbd> | Cancel the current action or capture |

## Command line

```bash
one4all                       # open the editor
one4all --capture region      # start a region capture
one4all --capture window
one4all --capture fullscreen
one4all --library             # open the Library view
one4all --version
one4all --export-storyboard COURSE_DIR storyboard.docx
one4all --import-storyboard COURSE_DIR storyboard.docx
python -m elearn storyboard COURSE_DIR storyboard.docx
python -m elearn storyboard-import COURSE_DIR storyboard.docx
python -m elearn storyboard-import COURSE_DIR storyboard.docx --apply
```

Preview opens the course with review mode. A browser cannot write beside a local file, so comments stay in the page until you download `review.json` and save it next to `course.json`. Import that file to continue a review. Web, SCORM, and cmi5 packages do not include review comments.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md). To run the tests:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests
```

## License

One4All's code and artwork, including the app icon and the built-in stamps, are released under the [MIT License](LICENSE). Copyright (c) 2026 Joseph Palmer. One4All modifications Copyright (c) 2026 Lawrence Tang. One4All is based on SnagPak by Joseph Palmer.
