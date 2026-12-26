"""Generate a sim from a scripted fake recording session and export the web player.

Uses the fictional Acme Orders desk only. No live hooks or real screenshots.
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from elearn.export import export_web
from one4all.recorder.coords import GrabGeometry
from one4all.recorder.project import write_sim_course
from one4all.recorder.session import RecordingSession, SessionConfig


class DemoShot:
    def __init__(self, image: Image.Image, geometry: GrabGeometry):
        self.image = image
        self.geometry = geometry
        self.width = image.width
        self.height = image.height

    def save(self, path):
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.image.save(dest)
        return dest


class DemoGrabber:
    def __init__(self):
        self.geometry = GrabGeometry(0, 0, 960, 600, 1.0)
        self.frames = [
            _desk("Acme Orders", highlight="Orders"),
            _desk("Orders list", highlight="New Order"),
            _form("Customer name", value=""),
            _form("Customer name", value="Jordan Hale"),
            _desk("Order saved", highlight="Save Order"),
        ]
        self.index = 0

    def grab(self) -> DemoShot:
        image = self.frames[min(self.index, len(self.frames) - 1)]
        self.index += 1
        return DemoShot(image.copy(), self.geometry)


def _font(size: int):
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default()


def _desk(title: str, highlight: str) -> Image.Image:
    image = Image.new("RGB", (960, 600), "#f4f7fb")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 960, 64), fill="#1f3b57")
    draw.text((24, 20), "Acme Orders  ·  practice desk", fill="white", font=_font(22))
    draw.rectangle((0, 64, 200, 600), fill="#e8eef5")
    draw.text((24, 100), "Home", fill="#1f3b57", font=_font(18))
    color = "#1a73e8" if highlight == "Orders" else "#1f3b57"
    draw.rectangle((16, 140, 184, 180), fill="#d2e3fc" if highlight == "Orders" else "#e8eef5")
    draw.text((24, 148), "Orders", fill=color, font=_font(18))
    draw.text((240, 100), title, fill="#1f3b57", font=_font(26))
    if highlight == "New Order":
        draw.rectangle((740, 96, 920, 140), fill="#1a73e8")
        draw.text((760, 106), "New Order", fill="white", font=_font(18))
    if highlight == "Save Order":
        draw.rectangle((240, 500, 400, 548), fill="#1a73e8")
        draw.text((268, 512), "Save Order", fill="white", font=_font(18))
        draw.text((240, 180), "Practice order saved for Jordan Hale.", fill="#1f3b57", font=_font(18))
    return image


def _form(label: str, value: str) -> Image.Image:
    image = _desk("New order", highlight="")
    draw = ImageDraw.Draw(image)
    draw.text((240, 180), label, fill="#1f3b57", font=_font(16))
    draw.rectangle((240, 208, 620, 252), outline="#1a73e8", width=2, fill="white")
    if value:
        draw.text((252, 218), value, fill="#202124", font=_font(18))
    draw.rectangle((240, 500, 400, 548), fill="#1a73e8")
    draw.text((268, 512), "Save Order", fill="white", font=_font(18))
    return image


def build_demo(out_dir: Path) -> Path:
    media = out_dir / "session-media"
    media.mkdir(parents=True, exist_ok=True)
    session = RecordingSession(
        DemoGrabber(),
        SessionConfig(media_dir=media, hotspot_w=168, hotspot_h=40),
    )
    session.start()
    session.handle_mouse_down(100, 160, button="left", timestamp=1.0)
    session.handle_mouse_down(830, 118, button="left", timestamp=2.0)
    session.handle_mouse_down(300, 230, button="left", timestamp=3.0)
    for index, char in enumerate("Jordan Hale"):
        session.handle_key(char, char=char, timestamp=3.1 + index * 0.04)
    session.handle_mouse_down(300, 524, button="left", timestamp=5.0)
    session.stop()
    course_dir = out_dir / "course"
    write_sim_course(
        course_dir,
        session,
        course_id="acme-recorded-demo",
        title="Acme Orders recorded practice",
        lesson_title="Create an order",
        sim_title="Recorded practice order",
        fill_captions=True,
    )
    zip_path = out_dir / "acme-recorded-web.zip"
    export_web(course_dir, zip_path)
    player_dir = out_dir / "player"
    player_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(player_dir)
    return player_dir


def screenshot_player(player_dir: Path, dest: Path) -> Path:
    from playwright.sync_api import sync_playwright

    dest.parent.mkdir(parents=True, exist_ok=True)
    index = (player_dir / "index.html").resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(index)
        page.get_by_role("button", name="Create an order").click()
        page.get_by_role("heading", name="Create an order").wait_for()
        page.locator("#mode-show").click()
        page.locator("#sim-hotspot").wait_for()
        page.screenshot(path=str(dest), full_page=True)
        browser.close()
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/tmp/one4all-recorded-demo")
    parser.add_argument("--screenshot", default="")
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    player_dir = build_demo(out_dir)
    print(player_dir / "index.html")
    if args.screenshot:
        screenshot_player(player_dir, Path(args.screenshot))
        print(args.screenshot)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
