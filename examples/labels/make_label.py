# make_label - print big, glanceable stickers: a freezer date label, a box label with a QR code,
# a name badge, a gift tag, a FRAGILE sticker. Text is sized to fill the label.
#
#   python make_label.py freezer "Chili" --days 90      "Chili", packed today, use by +90 days
#   python make_label.py box "Garage box 3" "winter tires" "jumper cables" "tarp"
#   python make_label.py box "Kitchen box 1" "plates" "mugs" --qr https://example.com/boxes/k1
#   python make_label.py badge "Alex Rivera" --sub "Guest"
#   python make_label.py tag "Happy birthday, Sam!" --sub "from Alex"
#   python make_label.py big "FRAGILE"
#   add --dry-run out.png (before the command) to see it without printing.
#   Each label uses one whole 4x6 sticker.

import argparse
import asyncio
import datetime as dt
import os
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import layout                                               # noqa: E402
import note_printer                                         # noqa: E402

W, H, M = layout.W, layout.LABEL_H, 40


def fit_lines(text: str, box_w: int, box_h: int, max_size: int = 260):
    """Largest font (and its wrapped lines) that fits the box."""
    for size in range(max_size, 23, -4):
        f = layout.font("bahnschrift.ttf", size, "Bold")
        if max(f.getlength(word) for word in text.split()) > box_w:
            continue                                        # never break a word across lines
        lines = layout.wrap(text, f, box_w)
        lh = int(size * 1.15)
        if len(lines) * lh <= box_h:
            return f, lines, lh
    f = layout.font("bahnschrift.ttf", 24, "Bold")
    return f, layout.wrap(text, f, box_w), 28


def centered(title: str, sub: str | None = None, foot: str | None = None, rotate: bool = False) -> Image.Image:
    """Big centred text on a label, with an optional smaller line under it and a footer.

    rotate=True lays the text out on a landscape page and turns it sideways (gift tags)."""
    w, h = (H, W) if rotate else (W, H)
    img = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(img)
    d.rectangle((14, 14, w - 15, h - 15), outline=0, width=6)
    sub_h = 130 if sub else 0
    foot_h = 70 if foot else 0
    f, lines, lh = fit_lines(title, w - 2 * M - 20, h - 2 * M - sub_h - foot_h - 20)
    y = (h - sub_h - foot_h - len(lines) * lh) // 2 + lh // 2 + 10
    for ln in lines:
        d.text((w // 2, y), ln, font=f, fill=0, anchor="mm")
        y += lh
    if sub:
        d.text((w // 2, y + 40), sub, font=layout.font("bahnschrift.ttf", 56, "SemiBold"), fill=0, anchor="mm")
    if foot:
        d.text((w // 2, h - M - 24), foot, font=layout.font("bahnschrift.ttf", 38, "SemiBold"), fill=0, anchor="mm")
    return img.rotate(90, expand=True) if rotate else img


def make(a) -> list[Image.Image]:
    if a.cmd == "freezer":
        today = dt.date.today()
        use_by = today + dt.timedelta(days=a.days)
        return [centered(a.text, f"USE BY {use_by:%b %d, %Y}".upper(), f"packed {today:%b %d, %Y}")]
    if a.cmd == "box":
        body = "\n".join(f"- {i}" for i in a.items) or " "
        return note_printer.render(body, a.text, "label", a.qr, None)
    return [centered(a.text, a.sub, rotate=a.cmd == "tag")]


def main() -> None:
    ap = argparse.ArgumentParser(description="Print big text stickers.")
    ap.add_argument("--dry-run", metavar="OUT.png", help="save the label image, print nothing")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("freezer", help="food name + use-by date")
    p.add_argument("text")
    p.add_argument("--days", type=int, default=90)
    p = sub.add_parser("box", help="box title + contents list (+ QR)")
    p.add_argument("text")
    p.add_argument("items", nargs="*")
    p.add_argument("--qr")
    for name, h in (("badge", "name badge"), ("tag", "sideways gift tag"), ("big", "any big text")):
        p = sub.add_parser(name, help=h)
        p.add_argument("text")
        p.add_argument("--sub", help="smaller line underneath")
    a = ap.parse_args()
    pages = make(a)
    if a.dry_run:
        for i, pg in enumerate(pages, 1):
            out = a.dry_run if len(pages) == 1 else a.dry_run.replace(".png", f"-{i}.png")
            note_printer.to_bitmap(pg).save(out)
            print("wrote", out)
        return
    try:
        print(asyncio.run(note_printer._deliver(pages, "label", "bluetooth", f"label: {a.text[:30]}")))
    except (note_printer.PrinterError, OSError) as e:
        sys.exit(f"NOT PRINTED: {e}")


if __name__ == "__main__":
    main()
