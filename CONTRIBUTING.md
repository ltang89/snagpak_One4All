# Contributing to One4All

Thanks for your interest in improving One4All! Bug reports, ideas and pull requests are welcome. One4All is based on SnagPak by Joseph Palmer.

## Set up a development environment

```bash
git clone https://github.com/ltang89/snagpak_One4All.git
cd snagpak_One4All
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

On Debian/Ubuntu you can install Pillow from apt and PySide6 from pip: `sudo apt install python3-pil python3-pytest && python3 -m pip install --user PySide6-Essentials`.

Run the app from the source folder:

```bash
python3 -m one4all
```

## Run the tests

The tests run headless with Qt's offscreen platform:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests
```

Please make sure the full suite passes before opening a pull request, and add tests for new behavior or bug fixes.

## Coding style

- Python 3.10 or newer, standard library + PySide6 + Pillow, plus pynput and mss for simulation recording.
- Follow [PEP 8](https://peps.python.org/pep-0008/): 4-space indentation and clear names.
- Keep UI work on the Qt main thread and keep capture backends isolated in `one4all/capture.py`.
- Icons and artwork must be original. Do not add third-party or copyrighted images.

## Report a bug or request a feature

Open an issue and use the bug report or feature request template. For bugs, include:

- your distribution and version, desktop environment, and whether you use Wayland or X11
- how you installed One4All (`.deb`, `install.sh`, or from source)
- steps to reproduce, what you expected, and what happened
- the output of running `one4all` from a terminal, if there is an error

## Pull requests

1. Fork the repository and create a branch for your change.
2. Make your change and add or update tests.
3. Run the test suite.
4. Open a pull request describing what changed and why.

By contributing, you agree that your contributions are licensed under the MIT License.
