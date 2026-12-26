# Changelog

All notable changes to One4All (formerly SnagPak, and SnapTray before that) are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Record-once click recorder (`one4all/recorder/`): Record simulation turns real clicks into an elearn sim (screenshot + hotspot per click, aggregated type steps, key steps). Pause with Ctrl+Shift+F8, stop with Ctrl+Shift+F9. Typed text is stored in the project as accepted answers. Re-record a step range and replace one screenshot without dropping hotspots, captions, or sim-level masks. Wayland shows a clear "not supported yet" message.
- Each recorded screenshot gets a sidecar JSON with window title, process name, window rect, monitor id, DPI scale, and a 64-bit dHash (mask rects blanked first). Learner export packages do not include these sidecars.
- Course editor (`one4all/course_editor/`): a Course workspace with a lesson outline, a scrolling lesson page of Text, Image, Video, Quiz, and Software Sim blocks, and a right-hand simulation step panel. Finished recordings open in the editor. Preview and export use the existing elearn player and packagers.
- Course editor step canvas: a selected simulation step opens on a large zoomable screenshot, with the hotspot and masks edited directly on the image, a filmstrip for step order, and a blank simulation that can be filled from existing screenshots.
- Course editor asks Save, Don't Save, or Cancel before opening, creating, or closing over unsaved work. Switching between Editor, Library, and Course keeps the unsaved course in memory. A failed save stays in the editor instead of dropping the edit.
- Word storyboard export and reimport (`python -m elearn storyboard`, and `one4all --export-storyboard`) for SME review. Sim thumbnails have masks burned in and the hotspot drawn. Reimport reports caption, hint, and text edits and writes them only with `--apply`. Windows, Snap, Flatpak, and Debian packages ship python-docx and lxml.
- Preview review comments: pin a comment on a block or sim step, resolve it, and download or import `review.json`. LMS exports do not include review mode.
- Shared screenshot library in `elearn/`: steps and image blocks can reference one asset, so replacing that asset updates every use. Similar screens are suggested from capture metadata, dHash, and content-tile change, with confirm, reject, and unlink. Cropped and Cut Out edits stay linked to the original capture. Imported crops are matched with local feature search. Lessons can declare learning objectives; quiz items and sim steps can be tagged to them.
- Course editor wiring: Export storyboard and Import storyboard edits show the change report and conflicts before applying. The screenshot library lists assets with use counts, replaces an asset and reports changed hotspots, and suggests similar screens on a background thread. Opening a version 1 course offers to add its screenshots to the library. Learning objectives are editable per lesson, quiz items and Test Me steps can be tagged, and objective warnings appear in the editor and before export.

### Fixed

- Similar-screen matching can be cancelled when the course is closed, opened, created, or undone. A match that finishes after the course changed is dropped, and linking a screen that is no longer in the course shows a message instead of failing.
- Storyboard export and import use the open course and do not save. Import is one undo step. A version 1 course stays version 1 on disk until the author saves. Views refresh after an import even when a caption field has focus.
- Flatpak storyboard smoke test exports a writable copy of the demo course. The installed course folder is read-only, and export records its baseline beside the course.

### Changed

- Ported Qt from PyQt5/PyQt6 to PySide6 (LGPL) and dropped Windows 8.1. Targets are Windows 10/11 and Linux (Wayland + X11).
- Renamed the product to One4All: display name, window titles, `APP_NAME`, CLI (`one4all`, with a `snagpak` alias for one release), installers, desktop entry, AppStream metadata, and default capture folder (`~/Pictures/One4All`). If `~/Pictures/SnagPak` exists and `~/Pictures/One4All` does not, the old folder is used in place. Existing SnagPak settings are read when the new config is absent.

## [4.0.0] - 2026-12-24

### Changed

- **Rebranded SnapTray to SnagPak** across the application, Python package (`snagpak`), CLI (`snagpak`), desktop entry, Flatpak app ID (`io.github.jpalmercht_create.SnagPak`), AppImage, Debian package (`snagpak`), Windows installer/portable builds, and default capture folder (`~/Pictures/SnagPak`; existing captures in `~/Pictures/SnapTray` are never deleted or modified).
- **New SnagPak icon**: crisp 1024x1024 vibrant electric-blue angled double-screen stack inside a pure black squircle with glowing cyan rims and neon mint capture brackets, bundled directly as multi-size PNGs and Windows `.ico` with zero `QtSvg` dependency.

## [3.4.8] - 2026-12-24

### Fixed

- Linux (.deb): SnapTray failed to start on Ubuntu and other Debian-based systems because `PyQt6.QtSvg` was imported as a hard requirement, but Ubuntu's `python3-pyqt6` package does not include it (it lives in the separate `python3-pyqt6.qtsvg` package). `QtSvg` is now optional: without it, the app icon is drawn with the built-in QPainter logo and SVG imports fall back cleanly.

### Improved

- Effects > **Sharpen...** now opens a dialog with **Strength** (25% - 400%, default 150%) and **Radius** (0.5 - 5.0 px, default 2.0 px) sliders with live value labels and Apply / Cancel buttons. Sharpen uses a proper Unsharp Mask, so the effect is clearly visible on screenshots (the old Sharpen used a subtle 3x3 filter that barely changed anything). Transparency is preserved, and the previous `sharpen(factor=...)` call still works.

## [3.4.7] - 2026-12-24

### Added

- Windows 8.1, 10 and 11 support: a per-user `SnapTray-3.4.7-windows-x64-setup.exe` installer and a portable `SnapTray-3.4.7-windows-x64-portable.zip`, native Win32 screen capture, a global Print Screen / Ctrl+Shift+Print Screen hotkey, and a PyQt5 compatibility layer.
- New SnapTray logo and branding across all app icons, the system tray, the Windows `.ico` and the SVG/PNG assets, and the README.

### Fixed

- Windows: single-instance IPC delivery, so launching SnapTray again forwards the command to the running instance.
- Windows: `SnapTray.exe --version` no longer fails in the windowed build when no console streams are attached.

## [3.4.6] - 2026-12-24

### Fixed

- GNOME Wayland: pressing Esc (or right-click) to cancel a capture no longer reopens SnapTray when its window was minimized. On Wayland a minimized window still reports itself as visible and not minimized, so SnapTray hid it for the capture and showed it again on cancel, which mapped a new, unminimized window. On Wayland, SnapTray now leaves its window untouched when it is not the focused window, so a minimized window stays minimized and a window in the background stays in the background.

## [3.4.5] - 2026-12-24

### Added

- Right-click Bring to Front / Send to Back for floating elements, with Undo/Redo.
- 2x12 Quick Access tray: the 24 most recent captures in 2 rows of 12, auto-fit thumbnails, no horizontal scrolling.
- New Blank Canvas toggle in the Canvas editor bar (1280 x 720 white by default, transparent or custom background color, size presets).
- Step numbering styles dropdown, first on the left of the Step toolbar (1, 2, 3; A, B, C; a, b, c; I, II, III; i, ii, iii), respected by Reset Step Counter.
- Curved Text with draggable two-point Bezier handles matching curved arrows, and Character Size Taper (-100% to +100%), synced in the Text editor toolbar and the Text floating edit box.

### Fixed

- Undo for curved text bend-handle drags.
- CI: the test suite no longer segfaults during session-fixture teardown on Python 3.12 after all tests pass (test-only change).

## [3.4.4] - 2026-12-24

### Added

- Right-click Bring to Front / Send to Back for floating elements, with Undo/Redo.
- 2x12 Quick Access tray: the 24 most recent captures in 2 rows of 12, auto-fit thumbnails, no horizontal scrolling.
- New Blank Canvas toggle in the Canvas editor bar (1280 x 720 white by default, transparent or custom background color, size presets).
- Step numbering styles dropdown, first on the left of the Step toolbar (1, 2, 3; A, B, C; a, b, c; I, II, III; i, ii, iii), respected by Reset Step Counter.
- Curved Text with draggable two-point Bezier handles matching curved arrows, and Character Size Taper (-100% to +100%), synced in the Text editor toolbar and the Text floating edit box.

### Fixed

- Undo for curved text bend-handle drags.

## [3.4.3] - 2026-12-23

### Fixed

- Desktop entry compatibility: packaging/snaptray.desktop now declares desktop-entry specification Version=1.4 instead of 1.5, so desktop-file-validate on Ubuntu 22.04 accepts it and the release build on Ubuntu 22.04 succeeds.

## [3.4.2] - 2026-12-23

### Added

- Flatpak build and Flathub metadata under the app ID io.github.jpalmercht_create.SnapTray, on the Freedesktop 25.08 runtime with pinned PyQt6 and Pillow wheels for x86_64 and aarch64.
- Store screenshots for the Flathub listing in docs/screenshots/.

### Fixed

- First screenshot capture inside the Flatpak sandbox on GNOME Wayland: SnapTray asks for screenshot permission while its window is still focused so GNOME can show its one-time "Allow" dialog, then hides and takes the clean capture. The .deb, AppImage and source installs are unchanged.

## [3.4.1] - 2026-12-23

### Added

- `Text` field in the Editor toolbar for Callouts.
- Bold, Italic and Underline for Callouts and Steps, in both the floating text edit box and the Editor toolbar.

### Fixed

- Floating Free Draw drawings can now be selected by clicking or hovering inside their bounding box, then moved or resized with the box handles.
- Changing font color (or any control) in the floating text edit box while editing Callout or Step text keeps the inline text box and the floating edit box open together; they close only when you click off both.
- While an element is selected, its floating edit box stays pinned to it until deselected; hovering over another element opens that element's box only when nothing is selected.
- GitHub Actions CI installs `desktop-file-utils` so the desktop entry check passes.

## [3.4.0] - 2026-12-23

Initial public open-source release.

### Added

- Screen capture on Wayland and X11 through the XDG Desktop Portal, with `gnome-screenshot`, `grim`, `spectacle` and Qt fallbacks.
- Instant click-drag-release region capture; <kbd>Print Screen</kbd> is the default capture key, with optional global GNOME binding.
- Annotation editor with Select, Draw, Erase, Arrow, Line, Shape, Ellipse, Callout, Text, Highlight, Blur, Step, Fill, Cut Out and Insert tools, each with its own editor bar.
- Floating objects with hover edit boxes, selection that keeps the edit box open, and a first-click-off deselect rule.
- Curved arrows with two draggable control points, configurable arrow caps, and solid, dashed or dotted lines.
- Callouts (rectangle, rounded, circle, oval) with a movable tail, and numbered or lettered Steps with inline text editing.
- Text with font, size, color, bold, italic, underline, outline color and thickness, and shadow.
- Free Draw in floating or flat mode with Smooth, Chalk/Pencil and Spray Paint textures; transparent Eraser with circle or square shape.
- Fill, and horizontal or vertical Cut Out with Smooth, Blurred Edges, Saw Tooth, Wave Edge and Torn Paper edges.
- Effects for the whole image or a selected item: color filters, greyscale, invert, sharpen, rotate, opacity, shadow, border and torn edge.
- Transparent canvas expansion and clipboard copy that preserves transparency.
- Persistent selection box with right-click copy and paste.
- Insert tool with 55 original transparent stamps and custom image import; inserted images support size, color and opacity editing.
- Last-used settings remembered for every tool.
- Library sidebar on the right organized by Dates, Folders and Tags, mirrored to real folders in `~/Pictures/SnapTray`.
- Linux packaging: Debian/Ubuntu `.deb`, universal installer with `--venv`, `--bind-print` and `--uninstall`, desktop entry, AppStream metadata and a Flatpak manifest.
