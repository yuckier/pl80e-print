# make_sample_label - draw a FAKE carrier-style shipping label PDF, to test printing without
# buying postage. A real label (Pirate Ship, Shippo, EasyPost, Canada Post, UPS...) is a PDF
# just like this: a 4x6 label, often in the corner of a Letter/A4 page.
#
#   python make_sample_label.py sample-label.pdf            4x6 page
#   python make_sample_label.py sample-label-letter.pdf --letter    label in the corner of Letter

import argparse
import io
import sys

import pymupdf
import segno

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--letter", action="store_true", help="put the label in the top-left of a Letter page")
a = ap.parse_args()

PT = 72
LW, LH = 4 * PT, 6 * PT
doc = pymupdf.open()
page = doc.new_page(width=8.5 * PT, height=11 * PT) if a.letter else doc.new_page(width=LW, height=LH)
ox, oy = (36, 36) if a.letter else (0, 0)
page.draw_rect(pymupdf.Rect(ox + 4, oy + 4, ox + LW - 4, oy + LH - 4), width=2)


def text(x, y, s, size=10, bold=False):
    page.insert_text((ox + x, oy + y), s, fontsize=size, fontname="hebo" if bold else "helv")


text(14, 28, "SAMPLE - NOT A REAL LABEL", 9, True)
text(14, 50, "FROM:", 8)
for i, ln in enumerate(("Example Shop", "123 Sample Street", "Springfield, ON  A1A 1A1")):
    text(14, 62 + i * 12, ln, 10)
page.draw_line((ox + 4, oy + 108), (ox + LW - 4, oy + 108), width=2)
text(14, 135, "SHIP TO:", 9)
for i, ln in enumerate(("JANE EXAMPLE", "456 Demo Avenue, Unit 7", "Shelbyville, ON  B2B 2B2", "CANADA")):
    text(40, 158 + i * 20, ln, 15, True)
page.draw_line((ox + 4, oy + 260), (ox + LW - 4, oy + 260), width=2)
text(14, 282, "Weight: 0.45 kg    Service: Expedited", 10)
buf = io.BytesIO()
segno.make("SAMPLE-TRACKING-1234567890", error="m").save(buf, kind="png", scale=6, border=1)
page.insert_image(pymupdf.Rect(ox + 14, oy + 295, ox + 134, oy + 415), stream=buf.getvalue())
text(150, 330, "SAMPLE TRACKING", 9, True)
text(150, 345, "1234 5678 90", 14, True)
doc.save(a.out)
print("wrote", a.out, "(Letter page, label in corner)" if a.letter else "(4x6 page)")
