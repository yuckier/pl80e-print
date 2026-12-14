# layout - turn note text into styled 4x6 label pages for the PL80E.
#
# Pages are 812 px wide at 203 dpi, drawn in greyscale and thresholded to
# 1-bit by note_printer.to_bitmap. Text is parsed into typed lines, each of
# which a Style draws its own way:
#
#   # Heading   or   Short line ending in a colon:     section heading
#   [ ] task    - [ ] task    [x] done task             checkbox (done = ticked, struck)
#   - item    * item    • item                          bullet (indent 2 spaces to nest)
#   1. item                                             numbered
#   07:30 item    09:00-10:30 item                      timed
#   ```code```   or a paragraph indented 4 spaces       code, never reflowed
#   ---                                                 divider
#   ! at the start of any item                          bold (priority)

import datetime as dt
import functools
import os
import re
from dataclasses import dataclass
from typing import Callable

from PIL import Image, ImageDraw, ImageFont

W = 812
LABEL_H = 1218
CONT_MIN_H = 240          # continuous paper: shortest strip (~30 mm)
CONT_MAX_H = 2400         # printer raster limit per strip (~300 mm)
MAX_PAGES = 4
FONT_DIR = r"C:\Windows\Fonts"
STYLE = os.environ.get("PL80E_THEME", "ticket")

QR_MAX = 260              # QR box on a note, px (~33 mm)
QR_MIN_MODULE = 4         # smallest QR dot in px (0.5 mm), still easy for a phone to scan


@functools.lru_cache(maxsize=512)
def font(name: str, size: int, variation: str | None = None) -> ImageFont.FreeTypeFont:
    try:
        f = ImageFont.truetype(os.path.join(FONT_DIR, name), size)
    except OSError:
        return ImageFont.truetype(os.path.join(FONT_DIR, "arial.ttf"), size)
    if variation:
        try:
            f.set_variation_by_name(variation)
        except (OSError, ValueError):
            pass
    return f


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """Greedy word wrap by pixel width; over-long words are split."""
    words = text.split(" ")
    lines, cur = [], ""
    for w in words:
        trial = w if not cur else f"{cur} {w}"
        if f.getlength(trial) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        while f.getlength(w) > width:              # split a word longer than the line
            cut = max(1, next((i for i in range(len(w), 0, -1)
                               if f.getlength(w[:i]) <= width), 1))
            lines.append(w[:cut])
            w = w[cut:]
        cur = w
    lines.append(cur)
    return lines


def spaced(d: ImageDraw.ImageDraw | None, xy, text: str, f, tracking: float, fill=0) -> int:
    """Draw letter-spaced text (baseline anchored); returns its width."""
    x, y = xy
    for ch in text:
        if d is not None:
            d.text((x, y), ch, font=f, fill=fill, anchor="ls")
        x += f.getlength(ch) + tracking
    return int(x - xy[0] - tracking) if text else 0


def qr_image(data: str, max_px: int = QR_MAX) -> Image.Image:
    """A crisp 1-bit QR code no larger than max_px, with whole-pixel modules."""
    import segno
    q = segno.make(data, error="m", micro=False)
    n = q.symbol_size(scale=1, border=2)[0]
    scale = max_px // n
    if scale < QR_MIN_MODULE:
        raise ValueError(f"QR data is too long to print scannably ({len(data)} chars); "
                         f"use a shorter link")
    rows = list(q.matrix_iter(scale=scale, border=2))
    img = Image.new("1", (len(rows[0]), len(rows)), 1)
    img.putdata([0 if v else 1 for row in rows for v in row])
    return img


# --- parsing ---------------------------------------------------------------

@dataclass
class Item:
    kind: str                 # para bullet todo num time head code rule blank
    text: str = ""
    mark: str = ""            # the number or time
    done: bool = False
    level: int = 0            # nesting, from indentation
    strong: bool = False      # "!" priority


_TODO = re.compile(r"^(\s*)(?:[-*+•]\s+)?\[([ xX])\]\s*(.*)$")
_TIME = re.compile(r"^(\s*)(\d{1,2}:\d{2}(?:\s*[-–]\s*\d{1,2}:\d{2})?)\s+(.*)$")
_NUM = re.compile(r"^(\s*)(\d{1,3})[.)]\s+(.*)$")
_BUL = re.compile(r"^(\s*)[-*+•]\s+(.*)$")
_HEAD = re.compile(r"^\s*#{1,3}\s+(.*)$")
_RULE = re.compile(r"^\s*([-_=*])(?:\s*\1){2,}\s*$")
_LIST = re.compile(r"^\s*([-*+•]|\[[ xX]\]|\d{1,3}[.)]|\d{1,2}:\d{2})\s")


def _level(ws: str) -> int:
    return min(3, len(ws.expandtabs(4)) // 2)


def _strong(text: str) -> tuple[str, bool]:
    t = text.strip()
    return (t[1:].strip(), True) if t.startswith("!") else (t, False)


def parse(text: str) -> list[Item]:
    raw = text.replace("\r\n", "\n").expandtabs(4).strip("\n").split("\n")
    items: list[Item] = []

    # code paragraphs: a blank-line-separated block with a non-list line indented 4+
    code_lines: set[int] = set()
    start = 0
    for i in range(len(raw) + 1):
        if i == len(raw) or not raw[i].strip():
            block = range(start, i)
            if any(len(raw[j]) - len(raw[j].lstrip()) >= 4 and not _LIST.match(raw[j])
                   for j in block):
                code_lines.update(block)
            start = i + 1

    fence = False
    for i, line in enumerate(raw):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if fence or i in code_lines:
            items.append(Item("code", line.rstrip()))
            continue
        s = line.rstrip()
        if not s.strip():
            if items and items[-1].kind != "blank":
                items.append(Item("blank"))
            continue
        if _RULE.match(s):
            items.append(Item("rule"))
        elif m := _HEAD.match(s):
            items.append(Item("head", m.group(1).strip()))
        elif m := _TODO.match(s):
            t, strong = _strong(m.group(3))
            items.append(Item("todo", t, done=m.group(2) in "xX", level=_level(m.group(1)), strong=strong))
        elif m := _TIME.match(s):
            t, strong = _strong(m.group(3))
            items.append(Item("time", t, mark=re.sub(r"\s*[-–]\s*", "–", m.group(2)),
                              level=_level(m.group(1)), strong=strong))
        elif m := _NUM.match(s):
            t, strong = _strong(m.group(3))
            items.append(Item("num", t, mark=m.group(2), level=_level(m.group(1)), strong=strong))
        elif m := _BUL.match(s):
            t, strong = _strong(m.group(2))
            items.append(Item("bullet", t, level=_level(m.group(1)), strong=strong))
        elif s.endswith(":") and len(s) <= 40 and s == s.lstrip():
            items.append(Item("head", s[:-1].strip()))
        else:
            t, strong = _strong(s)
            items.append(Item("para", t, strong=strong))
    while items and items[-1].kind == "blank":
        items.pop()
    return items


# --- styles ----------------------------------------------------------------

Draw = Callable[[ImageDraw.ImageDraw, int, int, int], None]   # (d, x, y, width)


@dataclass
class Row:
    h: int
    draw: Draw


def _noop(d, x, y, w):
    pass


class Style:
    """Base style: subclasses set fonts and override the drawing hooks."""
    name = "base"
    size = 30                 # body text px (30 px = 3.75 mm em, about 10.5 pt)
    min_size = 24
    leading = 1.36
    margin = 30
    body = ("segoeui.ttf", None)
    bold = ("seguisb.ttf", None)
    code = ("consola.ttf", None)

    @property
    def time_font(self):
        return self.bold

    def f(self, spec, size):
        return font(spec[0], size, spec[1])

    # -- page furniture --------------------------------------------------
    def header(self, d, title, when: dt.datetime, page: int, pages: int) -> int:
        return 0

    def footer_h(self) -> int:
        return 36

    def footer(self, d, page_h: int, when, page: int, pages: int, qr_w: int) -> None:
        if pages > 1:
            f = self.f(self.body, 20)
            d.text((W - self.margin - qr_w, page_h - self.margin), f"{page}/{pages}",
                   font=f, fill=0, anchor="rs")

    def body_x(self) -> tuple[int, int]:
        """(left x, width) of the text column."""
        return self.margin, W - 2 * self.margin

    def page_decor(self, d, top: int, bottom: int) -> None:
        pass

    # -- line hooks -------------------------------------------------------
    def lh(self, s: int) -> int:
        return int(s * self.leading)

    def base(self, s: int) -> int:
        """Baseline offset inside a row."""
        return int(self.lh(s) * 0.74)

    def row_decor(self, d, x, y, w, s) -> None:
        pass

    def marker_w(self, item: Item, s: int) -> int:
        if item.kind == "todo":
            return int(s * 1.45)
        if item.kind == "bullet":
            return int(s * 1.0)
        if item.kind == "num":
            return int(self.f(self.bold, s).getlength("00.") + s * 0.35)
        if item.kind == "time":       # one column for every time in the note
            return int(getattr(self, "_time_w", self.f(self.bold, s).getlength(item.mark)) + s * 0.6)
        return 0

    def checkbox(self, d, x, yb, s, done):
        b = int(s * 0.64)
        top = yb - b - int(s * 0.04)
        sw = max(3, s // 10)
        d.rounded_rectangle((x, top, x + b, top + b), radius=max(2, b // 5),
                            outline=0, width=sw, fill=0 if done else 255)
        if done:
            pts = [(x + b * .22, top + b * .52), (x + b * .43, top + b * .74), (x + b * .80, top + b * .28)]
            d.line(pts, fill=255, width=max(2, s // 9), joint="curve")

    def bullet(self, d, x, yb, s, level):
        r = s * (0.13 if level == 0 else 0.11)
        cx, cy = x + s * 0.28, yb - s * 0.34
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=0 if level == 0 else 255,
                  outline=0, width=max(2, s // 14))

    def number(self, d, x, yb, s, item, mw):
        f = self.f(self.bold, s)
        d.text((x + mw - s * 0.35, yb), f"{item.mark}.", font=f, fill=0, anchor="rs")

    def time(self, d, x, yb, s, item, mw):
        d.text((x, yb), item.mark, font=self.f(self.bold, s), fill=0, anchor="ls")

    def strike(self, d, x, yb, s, w):
        d.line((x - 2, yb - s * 0.3, x + w + 2, yb - s * 0.3), fill=0, width=max(2, s // 12))

    def heading(self, s, text, width) -> list[Row]:
        f = self.f(self.bold, int(s * 1.1))
        lines = wrap(text, f, width)
        lh = self.lh(s)

        def draw_line(t, first):
            def fn(d, x, y, w):
                d.text((x, y + int(lh * (0.98 if first else 0.74))), t, font=f, fill=0, anchor="ls")
            return fn
        return [Row(lh + (int(lh * 0.3) if i == 0 else 0), draw_line(t, i == 0))
                for i, t in enumerate(lines)]

    def rule(self, d, x, y, w):
        d.line((x, y, x + w, y), fill=0, width=2)

    def code_rows(self, s, text, width) -> list[Row]:
        cs = max(18, int(s * 0.82))
        f = self.f(self.code, cs)
        pad = int(s * 0.5)
        while cs > 18 and f.getlength(text) > width - pad:
            cs -= 1
            f = self.f(self.code, cs)
        lines = wrap(text, f, width - pad) if f.getlength(text) > width - pad else [text]
        lh = int(cs * 1.3)
        lead = len(text) - len(text.lstrip())
        rows = []
        for i, t in enumerate(lines):
            t = t if i == 0 else " " * (lead + 2) + t.lstrip()

            def fn(d, x, y, w, t=t):
                self.code_bar(d, x, y, lh)
                d.text((x + pad, y + int(lh * 0.76)), t, font=f, fill=0, anchor="ls")
            rows.append(Row(lh, fn))
        return rows

    def code_bar(self, d, x, y, h):
        d.rectangle((x, y, x + 3, y + h), fill=0)

    # -- item -> rows --------------------------------------------------------
    def rows(self, item: Item, width: int, s: int) -> list[Row]:
        lh = self.lh(s)
        if item.kind == "blank":
            return [Row(int(lh * 0.45), _noop)]
        if item.kind == "rule":
            return [Row(int(lh * 0.8), lambda d, x, y, w: self.rule(d, x, y + int(lh * 0.4), w))]
        if item.kind == "head":
            return self.heading(s, item.text, width)
        if item.kind == "code":
            return self.code_rows(s, item.text, width)

        indent = item.level * int(s * 1.1)
        mw = self.marker_w(item, s)
        tf = self.f(self.bold if item.strong else self.body, s)
        tx = indent + mw
        lines = wrap(item.text, tf, width - tx)
        yb = self.base(s)
        rows = []
        for i, t in enumerate(lines):
            def fn(d, x, y, w, t=t, first=(i == 0)):
                self.row_decor(d, x, y, w, s)
                if first:
                    mx = x + indent
                    if item.kind == "todo":
                        self.checkbox(d, mx, y + yb, s, item.done)
                    elif item.kind == "bullet":
                        self.bullet(d, mx, y + yb, s, item.level)
                    elif item.kind == "num":
                        self.number(d, mx, y + yb, s, item, mw)
                    elif item.kind == "time":
                        self.time(d, mx, y + yb, s, item, mw)
                d.text((x + tx, y + yb), t, font=tf, fill=0, anchor="ls")
                if item.done:
                    self.strike(d, x + tx, y + yb, s, int(tf.getlength(t)))
            rows.append(Row(lh, fn))
        return rows


# Modern: Bahnschrift headings, Segoe UI body, big date block -------------------

class Modern(Style):
    name = "modern"
    body = ("segoeui.ttf", None)
    bold = ("seguisb.ttf", None)
    display = ("bahnschrift.ttf", "Bold SemiCondensed")
    caps = ("bahnschrift.ttf", "SemiBold")

    def header(self, d, title, when, page, pages):
        m = self.margin
        y = m
        caps = self.f(self.caps, 22)
        if not title or page > 1:
            left = (f"{title}  ·  continued" if title else when.strftime("%A")).upper()
            right = when.strftime("%d %b  %H:%M").upper() if not title else f"{page}/{pages}"
            if d:
                spaced(d, (m, y + 22), left, caps, 2.5)
                rw = spaced(None, (0, 0), right, caps, 2.5)
                spaced(d, (W - m - rw, y + 22), right, caps, 2.5)
                d.rectangle((m, y + 36, W - m, y + 39), fill=0)
            return 39 + 26

        # date block on the right: big day number, weekday/month stacked beside it
        num = self.f(self.display, 78)
        day = when.strftime("%d").lstrip("0")
        nw = int(num.getlength(day))
        small = self.f(self.caps, 22)
        sw = max(spaced(None, (0, 0), t, small, 2) for t in
                 (when.strftime("%a").upper(), when.strftime("%b").upper()))
        block_w = nw + 10 + sw
        tw = W - 2 * m - block_w - 30
        for ts in (66, 58, 50, 44, 38):
            tf = self.f(self.display, ts)
            lines = wrap(title, tf, tw)
            if len(lines) <= 2:
                break
        lh = int(ts * 1.08)
        title_h = lh * len(lines)
        h = max(title_h, 74)
        if d:
            ty = y + (h - title_h) // 2
            for i, t in enumerate(lines):
                d.text((m, ty + int(lh * 0.84) + i * lh), t, font=tf, fill=0, anchor="ls")
            bx = W - m - block_w
            d.line((bx - 16, y + 4, bx - 16, y + h - 4), fill=0, width=2)
            d.text((bx, y + h // 2 + 30), day, font=num, fill=0, anchor="ls")
            spaced(d, (bx + nw + 10, y + h // 2 - 4), when.strftime("%a").upper(), small, 2)
            spaced(d, (bx + nw + 10, y + h // 2 + 26), when.strftime("%b").upper(), small, 2)
            d.rectangle((m, y + h + 14, W - m, y + h + 19), fill=0)
        return h + 19 + 26

    def footer(self, d, page_h, when, page, pages, qr_w):
        caps = self.f(self.caps, 18)
        y = page_h - self.margin
        spaced(d, (self.margin, y), when.strftime("%H:%M"), caps, 2)
        if pages > 1:
            t = f"{page} / {pages}"
            spaced(d, (W - self.margin - qr_w - spaced(None, (0, 0), t, caps, 2), y), t, caps, 2)

    def heading(self, s, text, width):
        f = self.f(self.caps, int(s * 0.8))
        lh = self.lh(s)
        t = text.upper()

        def fn(d, x, y, w):
            yb = y + int(lh * 1.05)
            tw = spaced(d, (x, yb), t, f, s * 0.09)
            d.line((x + tw + 14, yb - s * 0.28, x + w, yb - s * 0.28), fill=0, width=2)
        return [Row(int(lh * 1.3), fn)]


# Ticket: black band, monospace, receipt-like ------------------------------------

class Ticket(Style):
    name = "ticket"
    size = 28
    min_size = 22
    body = ("consola.ttf", None)
    bold = ("consolab.ttf", None)
    band = ("bahnschrift.ttf", "Bold Condensed")
    caps = ("bahnschrift.ttf", "SemiBold Condensed")

    def header(self, d, title, when, page, pages):
        m = self.margin
        label = (title or "NOTE").upper()
        if page > 1:
            label = f"{label} / {page}"
        for ts in (64, 56, 48, 42, 36):
            tf = self.f(self.band, ts)
            lines = wrap(label, tf, W - 2 * m - 40)
            if len(lines) <= 2:
                break
        lh = int(ts * 1.02)
        band_h = len(lines) * lh + 34
        mono = self.f(self.body, 22)
        if d:
            d.rectangle((m - 8, m - 8, W - m + 8, m + band_h), fill=0)
            for i, t in enumerate(lines):
                d.text((m + 12, m + 14 + int(lh * 0.86) + i * lh), t, font=tf, fill=255, anchor="ls")
            y = m + band_h + 34
            d.text((m, y), when.strftime("%a %d %b %Y").upper(), font=mono, fill=0, anchor="ls")
            d.text((W - m, y), when.strftime("%H:%M"), font=mono, fill=0, anchor="rs")
            self.rule(d, m, y + 18, W - 2 * m)
        return band_h + 34 + 18 + 24

    def footer_h(self):
        return 40

    def footer(self, d, page_h, when, page, pages, qr_w):
        # torn-ticket zigzag along the bottom
        y = page_h - self.margin - 6
        right = W - self.margin - qr_w - (20 if qr_w else 0)
        pts, x, up = [], self.margin, True
        while x <= right:
            pts.append((x, y - (10 if up else 0)))
            x += 12
            up = not up
        if len(pts) > 1:
            d.line(pts, fill=0, width=2)

    def rule(self, d, x, y, w):
        for dx in range(0, w, 14):
            d.line((x + dx, y, x + min(dx + 7, w), y), fill=0, width=2)

    def checkbox(self, d, x, yb, s, done):
        b = int(s * 0.66)
        top = yb - b
        d.rectangle((x, top, x + b, top + b), outline=0, width=3)
        if done:
            d.line((x + 5, top + 5, x + b - 5, top + b - 5), fill=0, width=3)
            d.line((x + 5, top + b - 5, x + b - 5, top + 5), fill=0, width=3)

    def bullet(self, d, x, yb, s, level):
        r = s * 0.13
        cx, cy = x + s * 0.28, yb - s * 0.32
        d.rectangle((cx - r, cy - r, cx + r, cy + r), fill=0 if level == 0 else 255, outline=0, width=2)

    def number(self, d, x, yb, s, item, mw):
        d.text((x, yb), item.mark.zfill(2), font=self.f(self.bold, s), fill=0, anchor="ls")

    def heading(self, s, text, width):
        f = self.f(self.caps, int(s * 0.95))
        lh = self.lh(s)
        t = text.upper()

        def fn(d, x, y, w):
            yb = y + int(lh * 1.08)
            tw = spaced(None, (0, 0), t, f, 2)
            d.rectangle((x, yb - s * 0.95, x + tw + 20, yb + s * 0.25), fill=0)
            spaced(d, (x + 10, yb), t, f, 2, fill=255)
        return [Row(int(lh * 1.45), fn)]

    def code_bar(self, d, x, y, h):
        d.line((x + 1, y, x + 1, y + h), fill=0, width=2)


# Notebook: handwritten title, serif body, ruled lines and a margin --------------

class Notebook(Style):
    name = "notebook"
    size = 29
    min_size = 23
    leading = 1.5
    body = ("georgia.ttf", None)
    bold = ("georgiab.ttf", None)
    italic = ("georgiai.ttf", None)
    hand = ("Inkfree.ttf", None)
    gutter = 64

    def body_x(self):
        return self.margin + self.gutter, W - 2 * self.margin - self.gutter

    def header(self, d, title, when, page, pages):
        m = self.margin
        datef = self.f(self.italic, 22)
        date = when.strftime("%A, %d %B").replace(" 0", " ")
        if not title or page > 1:
            t = f"{title} (cont.)" if title else ""
            if d:
                d.text((m, m + 26), t, font=self.f(self.italic, 26), fill=0, anchor="ls")
                d.text((W - m, m + 26), date, font=datef, fill=0, anchor="rs")
            return 26 + 30
        for ts in (72, 62, 54, 46, 40):
            tf = self.f(self.hand, ts)
            lines = wrap(title, tf, W - 2 * m - 10)
            if len(lines) <= 2:
                break
        lh = int(ts * 1.1)
        if d:
            d.text((W - m, m + 20), date, font=datef, fill=0, anchor="rs")
            for i, t in enumerate(lines):
                d.text((m, m + 34 + int(lh * 0.8) + i * lh), t, font=tf, fill=0, anchor="ls")
        return 34 + len(lines) * lh + 22

    def page_decor(self, d, top, bottom):
        x = self.margin + self.gutter - 18
        d.line((x, top, x, bottom), fill=0, width=2)
        d.line((x - 6, top, x - 6, bottom), fill=0, width=2)

    def row_decor(self, d, x, y, w, s):
        yy = y + self.lh(s) - 7
        for dx in range(-self.gutter + 6, w, 7):
            d.point((x + dx, yy), fill=0)
            d.point((x + dx + 1, yy), fill=0)

    def base(self, s):
        return self.lh(s) - 14

    def checkbox(self, d, x, yb, s, done):
        r = s * 0.32
        cx, cy = x + r + 2, yb - s * 0.32
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=0, width=3)
        if done:
            d.line([(cx - r * .7, cy - r * .1), (cx - r * .1, cy + r * .7), (cx + r * 1.5, cy - r * 1.3)],
                   fill=0, width=max(3, s // 8), joint="curve")

    def bullet(self, d, x, yb, s, level):
        y = yb - s * 0.3
        d.line((x + s * 0.05, y, x + s * 0.45, y), fill=0, width=3)

    def number(self, d, x, yb, s, item, mw):
        d.text((x + mw - s * 0.35, yb), f"{item.mark}.", font=self.f(self.italic, s), fill=0, anchor="rs")

    @property
    def time_font(self):
        return self.italic

    def time(self, d, x, yb, s, item, mw):
        d.text((x, yb), item.mark, font=self.f(self.italic, s), fill=0, anchor="ls")

    def heading(self, s, text, width):
        f = self.f(("georgiaz.ttf", None), int(s * 1.05))
        lh = self.lh(s)

        def fn(d, x, y, w):
            self.row_decor(d, x, y, w, s)
            yb = y + self.base(s)
            d.text((x, yb), text, font=f, fill=0, anchor="ls")
            d.line((x, yb + 4, x + f.getlength(text), yb + 4), fill=0, width=2)
        return [Row(lh, fn)]

    def code_bar(self, d, x, y, h):
        pass

    def footer(self, d, page_h, when, page, pages, qr_w):
        if pages > 1:
            d.text((W - self.margin - qr_w, page_h - self.margin), f"— {page} —",
                   font=self.f(self.italic, 20), fill=0, anchor="rs")


STYLES = {s.name: s for s in (Modern, Ticket, Notebook)}


# --- render ----------------------------------------------------------------

def render(text: str, title: str | None = None, paper: str = "label",
           qr: str | None = None, style: str | None = None,
           when: dt.datetime | None = None, shrink: bool = True) -> list[Image.Image]:
    """Lay a note out as one or more greyscale pages, 812 px wide.

    shrink: reduce the text size (down to the style's minimum) to stay on one
    label. False keeps the normal size and spills onto more labels instead.
    """
    name = style or STYLE
    if name not in STYLES:
        raise ValueError(f"unknown style '{name}' (use one of: {', '.join(STYLES)})")
    st = STYLES[name]()
    when = when or dt.datetime.now()
    title = title.strip() if title and title.strip() else None
    items = parse(text)
    qr_img = qr_image(qr) if qr else None
    qr_w = qr_img.width - 8 if qr_img else 0
    foot = max(st.footer_h(), qr_img.height - 8 if qr_img else 0)
    x0, width = st.body_x()
    page_h = LABEL_H if paper == "label" else CONT_MAX_H

    def head_h(page, pages):
        return st.header(None, title, when, page, pages)

    def body_room(page):
        return page_h - 2 * st.margin - head_h(page, 2) - foot - 10

    def build(s):
        marks = [it.mark for it in items if it.kind == "time"]
        if marks:
            st._time_w = max(st.f(st.time_font, s).getlength(m) for m in marks)
        return [st.rows(it, width, s) for it in items]

    def paginate(groups, keep_whole):
        pages: list[list[Row]] = [[]]
        used = 0
        for g in groups:
            g = list(g)
            while g:
                room = body_room(len(pages)) - used
                gh = sum(r.h for r in g)
                if gh <= room:
                    pages[-1] += g
                    used += gh
                    break
                if keep_whole and pages[-1] and gh <= body_room(2):
                    pages.append([])
                    used = 0
                    continue
                k, acc = 0, 0
                while k < len(g) and acc + g[k].h <= room:
                    acc += g[k].h
                    k += 1
                k = max(k, 1) if not pages[-1] else k
                pages[-1] += g[:k]
                g = g[k:]
                pages.append([])
                used = 0
        if not pages[-1] and len(pages) > 1:
            pages.pop()
        while pages and pages[-1] and pages[-1][-1].draw is _noop:
            pages[-1].pop()
        return pages

    # smallest size that keeps it on one label; else paginate at the minimum size
    s = st.size
    groups = build(s)
    if paper == "label" and shrink:
        while sum(r.h for g in groups for r in g) > body_room(1) and s > st.min_size:
            s -= 1
            groups = build(s)
    chunks = paginate(groups, True)
    loose = paginate(groups, False)
    if len(loose) < len(chunks):
        chunks = loose
    if len(chunks) > MAX_PAGES:
        unit = "labels" if paper == "label" else "strips"
        raise ValueError(f"note needs {len(chunks)} {unit}; the limit is {MAX_PAGES}. Shorten it.")

    out = []
    n = len(chunks)
    for i, rows in enumerate(chunks, 1):
        hh = head_h(i, n)
        if paper == "label":
            h = LABEL_H
        else:
            h = min(CONT_MAX_H, max(CONT_MIN_H, 2 * st.margin + hh + sum(r.h for r in rows) + foot + 10))
        img = Image.new("L", (W, h), 255)
        d = ImageDraw.Draw(img)
        st.header(d, title, when, i, n)
        y = st.margin + hh
        st.page_decor(d, y - 6, h - st.margin - foot - 4)
        for r in rows:
            r.draw(d, x0, y, width)
            y += r.h
        if i == n and qr_img is not None:
            img.paste(qr_img.convert("L"), (W - st.margin - qr_img.width + 8,
                                            h - st.margin - qr_img.height + 8))
        st.footer(d, h, when, i, n, qr_w + 20 if (qr_img is not None and i == n) else 0)
        out.append(img)
    return out
