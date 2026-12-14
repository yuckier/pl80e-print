# preview_sheet - render sample notes exactly as the printer would receive them
# (1-bit, 203 dpi) and lay them out side by side on one PNG. No paper used.
#
#   python preview_sheet.py                      every theme, one row each -> preview_themes.png
#   python preview_sheet.py --theme modern       all samples in one theme  -> preview_modern.png
#   options: [out.png] [--paper label|continuous]
#
# Edit SAMPLES to try your own notes; edit layout.py and re-run to compare.

import datetime as dt
import sys

from PIL import Image, ImageDraw, ImageFont

import layout
import note_printer as np_

WHEN = dt.datetime(2026, 11, 26, 6, 30)

SAMPLES = [
    ("daily to-do", "Thursday plan", """Morning:
[x] Run 5k
[ ] ! Reply to Priya about launch date
[ ] Review the migration PR
[ ] Book dentist appointment

Afternoon:
13:00 1:1 with Sam
14:30-15:30 Design review
[ ] Write up the printer project notes
[ ] Order 4x6 labels (500 pack)

Errands:
- Pick up parcel at the depot
- Library books due
  - The Overstory
  - Piranesi"""),
    ("groceries", "Groceries", "[ ] Oat milk\n[ ] Eggs (12)\n[x] Coffee beans\n[ ] Sourdough\n[ ] Lemons\n[ ] Parmesan"),
    ("one-liner", None, "Call the dentist before noon."),
    ("agent report", "Build finished", """All 214 tests passed in 3m 12s; deployed to staging.

Next steps:
1. Review the database migration
2. Promote to production
3. ! Rotate the staging API key

```
git log --oneline -3
```"""),
]
QR_FOR = {"agent report": "https://github.com/example/repo/pull/42"}

GAP = 36
SCALE = 0.5
CAPTION_H = 52


def pages_for(caption, title, text, theme, paper):
    return layout.render(text, title, paper, QR_FOR.get(caption), theme, when=WHEN)


def main() -> None:
    args = sys.argv[1:]
    paper = args.pop(args.index("--paper") + 1) if "--paper" in args else np_.PAPER
    theme = args.pop(args.index("--theme") + 1) if "--theme" in args else None
    args = [a for a in args if a not in ("--paper", "--theme")]
    out = args[0] if args else (f"preview_{theme}.png" if theme else "preview_themes.png")

    rows = []                                   # list of (row label, [(caption, img)])
    for th in ([theme] if theme else layout.STYLES):
        tiles = []
        for caption, title, text in SAMPLES:
            try:
                pages = pages_for(caption, title, text, th, paper)
            except ValueError as e:
                print(f"{th} / {caption}: {e}")
                continue
            for i, p in enumerate(pages, 1):
                cap = caption if len(pages) == 1 else f"{caption} {i}/{len(pages)}"
                tiles.append((cap, np_.to_bitmap(p).convert("L")))
        rows.append((th, tiles))

    tw = int(layout.W * SCALE)
    cols = max(len(t) for _, t in rows)
    row_h = [max(int(img.height * SCALE) for _, img in t) for _, t in rows]
    sheet = Image.new("L", (GAP + cols * (tw + GAP), GAP + sum(h + CAPTION_H + GAP for h in row_h)), 205)
    d = ImageDraw.Draw(sheet)
    cap_font = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 22)
    bold = ImageFont.truetype(r"C:\Windows\Fonts\seguisb.ttf", 22)

    y = GAP
    for (th, tiles), h in zip(rows, row_h):
        for c, (cap, img) in enumerate(tiles):
            x = GAP + c * (tw + GAP)
            if c == 0:
                d.text((x, y + 4), th.upper(), font=bold, fill=0)
                d.text((x + bold.getlength(th.upper()) + 14, y + 4), cap, font=cap_font, fill=60)
            else:
                d.text((x, y + 4), cap, font=cap_font, fill=60)
            ih = int(img.height * SCALE)
            sheet.paste(img.resize((tw, ih), Image.LANCZOS), (x, y + CAPTION_H))
            d.rectangle((x - 1, y + CAPTION_H - 1, x + tw, y + CAPTION_H + ih), outline=120)
        y += h + CAPTION_H + GAP

    sheet.save(out)
    print(f"wrote {out}: {sum(len(t) for _, t in rows)} pages, paper={paper}")


if __name__ == "__main__":
    main()
