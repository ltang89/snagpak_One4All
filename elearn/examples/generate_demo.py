"""Generate the fictional Acme Orders demo course and its screenshots."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent / "demo_course"
MEDIA = ROOT / "media"
W, H = 960, 600

# Shared field geometry so a sim-level mask can cover the same box on every screen.
ACCOUNT_BOX = (620, 78, 300, 36)
HOTSPOTS = {
    "orders": (24, 118, 150, 36),
    "new": (760, 118, 160, 40),
    "customer": (48, 200, 360, 40),
    "product": (48, 280, 280, 44),
    "save": (48, 500, 140, 44),
    "done": (48, 500, 180, 44),
}


def font(size: int) -> ImageFont.ImageFont:
    for name in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        path = Path(name)
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def chrome(draw: ImageDraw.ImageDraw, title: str) -> None:
    draw.rectangle((0, 0, W, 56), fill="#0f3d4c")
    draw.text((20, 16), "Acme Orders", fill="white", font=font(22))
    draw.text((200, 20), title, fill="#d1fae5", font=font(16))
    # Fictional account label used only as a mask target.
    x, y, w, h = ACCOUNT_BOX
    draw.rounded_rectangle((x, y, x + w, y + h), radius=6, fill="#134e4a")
    draw.text((x + 12, y + 8), "Account: Maple Desk 1042", fill="#ecfdf5", font=font(16))
    draw.rectangle((0, 56, 190, H), fill="#e7eef0")
    draw.text((24, 80), "Menu", fill="#334155", font=font(14))


def button(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], label: str, fill="#0f766e") -> None:
    x, y, w, h = box
    draw.rounded_rectangle((x, y, x + w, y + h), radius=8, fill=fill)
    draw.text((x + 14, y + 10), label, fill="white", font=font(16))


def field(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], label: str, value: str = "") -> None:
    x, y, w, h = box
    draw.text((x, y - 22), label, fill="#334155", font=font(14))
    draw.rounded_rectangle((x, y, x + w, y + h), radius=6, outline="#64748b", width=2, fill="white")
    if value:
        draw.text((x + 10, y + 10), value, fill="#0f172a", font=font(16))


def save_screen(name: str, painter) -> Path:
    image = Image.new("RGB", (W, H), "#f8fafc")
    draw = ImageDraw.Draw(image)
    painter(draw)
    path = MEDIA / name
    image.save(path)
    return path


def screen_home(draw: ImageDraw.ImageDraw) -> None:
    chrome(draw, "Home")
    draw.text((24, 118), "Orders", fill="#0f172a", font=font(18))
    draw.rectangle((24, 118, 174, 154), outline="#0f766e", width=2)
    draw.text((220, 140), "Welcome to the Acme Orders desk.", fill="#0f172a", font=font(22))
    draw.text((220, 180), "Open Orders to create a fictional supply request.", fill="#334155", font=font(16))


def screen_list(draw: ImageDraw.ImageDraw) -> None:
    chrome(draw, "Orders")
    draw.text((24, 118), "Orders", fill="#0f766e", font=font(18))
    button(draw, HOTSPOTS["new"], "New Order")
    draw.rectangle((220, 180, 900, 230), outline="#cbd5e1", width=1)
    draw.text((236, 194), "AO-1001   Paper cups   Ready", fill="#0f172a", font=font(16))
    draw.rectangle((220, 240, 900, 290), outline="#cbd5e1", width=1)
    draw.text((236, 254), "AO-1002   Desk lamps   Packing", fill="#0f172a", font=font(16))


def screen_form(draw: ImageDraw.ImageDraw) -> None:
    chrome(draw, "New Order")
    field(draw, HOTSPOTS["customer"], "Customer name", "")
    field(draw, (48, 280, 280, 40), "Item", "")
    draw.text((220, 140), "Enter a made-up customer for this practice order.", fill="#334155", font=font(16))


def screen_item(draw: ImageDraw.ImageDraw) -> None:
    chrome(draw, "New Order")
    field(draw, HOTSPOTS["customer"], "Customer name", "Jordan Hale")
    button(draw, HOTSPOTS["product"], "Blue Notebook", fill="#1d4ed8")
    draw.text((48, 340), "Choose the catalog item for this order.", fill="#334155", font=font(16))


def screen_review(draw: ImageDraw.ImageDraw) -> None:
    chrome(draw, "Review")
    field(draw, HOTSPOTS["customer"], "Customer name", "Jordan Hale")
    draw.text((48, 270), "Item: Blue Notebook", fill="#0f172a", font=font(18))
    # Internal desk note — covered by a per-step pixelate mask.
    draw.rounded_rectangle((48, 320, 520, 380), radius=6, fill="#fef3c7")
    draw.text((64, 338), "Internal note: hold for training desk only", fill="#92400e", font=font(16))
    button(draw, HOTSPOTS["save"], "Save Order")


def screen_done(draw: ImageDraw.ImageDraw) -> None:
    chrome(draw, "Saved")
    draw.text((48, 180), "Order AO-1042 saved for Jordan Hale.", fill="#0f172a", font=font(22))
    button(draw, HOTSPOTS["done"], "Back to Orders")


def make_banner() -> None:
    image = Image.new("RGB", (960, 240), "#0f3d4c")
    draw = ImageDraw.Draw(image)
    draw.text((36, 80), "Acme Orders practice desk", fill="white", font=font(32))
    draw.text((36, 140), "Fictional training app — no real customer data", fill="#99f6e4", font=font(18))
    image.save(MEDIA / "banner.png")


def course_dict() -> dict:
    return {
        "schema_version": 1,
        "id": "acme-orders-demo",
        "title": "Acme Orders Basics",
        "description": "Practice opening a fictional Acme Orders request.",
        "language": "en",
        "pass_score": 80,
        "lessons": [
            {
                "id": "lesson-welcome",
                "title": "Welcome",
                "blocks": [
                    {
                        "id": "block-intro",
                        "type": "text",
                        "html": (
                            "<h3>Meet Acme Orders</h3>"
                            "<p>Acme Orders is a made-up desk app used only for this demo. "
                            "You will open Orders, start a new request, and save it. "
                            "No real organizations or people appear in this course.</p>"
                        ),
                    },
                    {
                        "id": "block-banner",
                        "type": "image",
                        "src": "media/banner.png",
                        "alt": "Acme Orders practice desk banner",
                        "caption": "A fictional training banner for Acme Orders.",
                    },
                ],
            },
            {
                "id": "lesson-check",
                "title": "Knowledge check",
                "blocks": [
                    {
                        "id": "block-quiz",
                        "type": "quiz",
                        "title": "Acme Orders check",
                        "pass_score": 80,
                        "questions": [
                            {
                                "id": "q-start",
                                "prompt": "Where do you start a new request?",
                                "kind": "single",
                                "options": [
                                    {
                                        "id": "q-start-a",
                                        "text": "Orders, then New Order",
                                        "correct": True,
                                        "feedback": "Yes. Open Orders and choose New Order.",
                                    },
                                    {
                                        "id": "q-start-b",
                                        "text": "The account badge in the header",
                                        "correct": False,
                                        "feedback": "The account badge is display-only in this demo.",
                                    },
                                ],
                            },
                            {
                                "id": "q-save",
                                "prompt": "Which actions finish the practice order?",
                                "kind": "multi",
                                "options": [
                                    {
                                        "id": "q-save-a",
                                        "text": "Choose Blue Notebook",
                                        "correct": True,
                                        "feedback": "The catalog item is required.",
                                    },
                                    {
                                        "id": "q-save-b",
                                        "text": "Save Order",
                                        "correct": True,
                                        "feedback": "Save writes the fictional order.",
                                    },
                                    {
                                        "id": "q-save-c",
                                        "text": "Close the browser immediately",
                                        "correct": False,
                                        "feedback": "Save the order before leaving.",
                                    },
                                ],
                            },
                        ],
                    }
                ],
            },
            {
                "id": "lesson-sim",
                "title": "Create an order",
                "blocks": [
                    {
                        "id": "sim-create-order",
                        "type": "sim",
                        "title": "Create a practice order",
                        "pass_score": 80,
                        "masks": [
                            {
                                "id": "mask-account",
                                "x": ACCOUNT_BOX[0],
                                "y": ACCOUNT_BOX[1],
                                "w": ACCOUNT_BOX[2],
                                "h": ACCOUNT_BOX[3],
                                "style": "blur",
                            }
                        ],
                        "steps": [
                            {
                                "id": "step-orders",
                                "screenshot": "media/step1.png",
                                "hotspot": {"x": 24, "y": 118, "w": 150, "h": 36},
                                "action": "click",
                                "caption": "Open Orders from the side menu.",
                                "hint": "Select Orders in the left menu.",
                            },
                            {
                                "id": "step-new",
                                "screenshot": "media/step2.png",
                                "hotspot": {"x": 760, "y": 118, "w": 160, "h": 40},
                                "action": "click",
                                "caption": "Start a new order.",
                                "hint": "Choose New Order.",
                            },
                            {
                                "id": "step-customer",
                                "screenshot": "media/step3.png",
                                "hotspot": {"x": 48, "y": 200, "w": 360, "h": 40},
                                "action": "type",
                                "accepted_answers": ["Jordan Hale", "J. Hale"],
                                "caption": "Type the practice customer name.",
                                "hint": "Enter Jordan Hale or J. Hale.",
                                "field_name": "Customer name",
                            },
                            {
                                "id": "step-item",
                                "screenshot": "media/step4.png",
                                "hotspot": {"x": 48, "y": 280, "w": 280, "h": 44},
                                "action": "click",
                                "caption": "Choose Blue Notebook.",
                                "hint": "Select the Blue Notebook button.",
                            },
                            {
                                "id": "step-save",
                                "screenshot": "media/step5.png",
                                "hotspot": {"x": 48, "y": 500, "w": 140, "h": 44},
                                "action": "click",
                                "caption": "Save the order.",
                                "hint": "Choose Save Order.",
                                "masks": [
                                    {
                                        "x": 48,
                                        "y": 320,
                                        "w": 472,
                                        "h": 60,
                                        "style": "pixelate",
                                    }
                                ],
                            },
                            {
                                "id": "step-done",
                                "screenshot": "media/step6.png",
                                "hotspot": {"x": 48, "y": 500, "w": 180, "h": 44},
                                "action": "click",
                                "caption": "Return to the orders list.",
                                "hint": "Choose Back to Orders.",
                                "opt_out_masks": ["mask-account"],
                            },
                        ],
                    }
                ],
            },
        ],
    }


def main() -> None:
    MEDIA.mkdir(parents=True, exist_ok=True)
    make_banner()
    save_screen("step1.png", screen_home)
    save_screen("step2.png", screen_list)
    save_screen("step3.png", screen_form)
    save_screen("step4.png", screen_item)
    save_screen("step5.png", screen_review)
    save_screen("step6.png", screen_done)
    (ROOT / "course.json").write_text(json.dumps(course_dict(), indent=2) + "\n", encoding="utf-8")
    print(ROOT)


if __name__ == "__main__":
    main()
