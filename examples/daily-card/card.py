# card.py - the daily card layout: WORK / LIFE / PROJECTS on the left, the day on the right.
#
# THIS IS AN EXAMPLE of what the printer can do. The rules below are one person's
# workflow; edit sort_out() and render() to suit yours.
#
# Input is a list of tasks in one normalised shape:
#   {id, content, priority (Todoist API 4 = app p1), due {date|datetime}, labels, project, description}
# Rules:
#   * Sections: WORK = project "Work"; PROJECTS = project "Projects"; LIFE = everything
#     else (a "Life" project and the unsorted Inbox).
#   * PROJECTS lists only tasks waiting on you; tasks labelled "ai" (work for an AI agent)
#     are counted on one line.
#   * A project's tag is its 3-letter label (abc, web, app ...), printed in capitals.
#   * Group headers ("* Title") never print as to-dos, only in DUE SOON if they have a date.
#   * A task labelled "schedule" feeds the SCHEDULE box. Its description is
#       DATE 2026-01-31
#       09:30-09:45 Standup
#       14:00 1:1
#       ALL DAY Offsite          (or NONE)
#     If DATE is not today the card says "Not updated today" instead of showing old times.
#   * Order in a section: late, due today, then priority. Space runs out bottom-up, so
#     PROJECTS is cut first, then LIFE; each cut leaves a "+N more" line.
#   * Tasks due on a later date are left off the list; the nearest go in DUE SOON.

import datetime as dt
import json
import os
import urllib.request

from PIL import Image, ImageDraw, ImageFont

W, H, M = 812, 1218, 28                        # 4x6 label at 203 dpi; 28 px = 10 pt
SB = 236                                       # sidebar width
RH, HEAD, GAP = 46, 36, 20                     # row, section heading, gap between sections
FONT = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "bahnschrift.ttf")
WEATHER_AT = None                              # set by daily_card.py from config.json (lat, lon)
DUE_SOON_DAYS = 14
SCHEDULE_LABEL = "schedule"
WHO = ("human", "ai")

_fonts: dict = {}


def F(size: int, var: str = "SemiCondensed") -> ImageFont.FreeTypeFont:
    key = (size, var)
    if key not in _fonts:
        try:
            f = ImageFont.truetype(FONT, size)
            f.set_variation_by_name(var)
        except (OSError, ValueError):
            f = ImageFont.truetype("arialbd.ttf" if "Bold" in var else "arial.ttf", size)
        _fonts[key] = f
    return _fonts[key]


# --- data ------------------------------------------------------------------------

def read_schedule(description: str, today: dt.date) -> dict:
    """Parse the schedule task's description.

    Returns {"status": "ok" | "stale" | "missing", "date": str|None, "events": [(time, title)]}.
    "stale" means the description is for another day: show "not updated", never old times.
    """
    lines = [l.strip() for l in (description or "").splitlines() if l.strip()]
    if not lines or not lines[0].startswith("DATE "):
        return {"status": "missing", "date": None, "events": []}
    day = lines[0][5:].strip()
    if day != today.isoformat():
        return {"status": "stale", "date": day, "events": []}
    events = []
    for l in lines[1:]:
        if l == "NONE":
            continue
        if l.startswith("ALL DAY "):
            events.append(("ALL DAY", l[8:].strip()))
            continue
        when, _, title = l.partition(" ")
        events.append((when, title.strip()))
    return {"status": "ok", "date": day, "events": events}


def _due(task: dict) -> tuple[dt.date | None, dt.datetime | None]:
    due = task.get("due") or {}
    raw = due.get("datetime") or due.get("date") or ""
    if not raw:
        return None, None
    if "T" not in raw:
        return dt.date.fromisoformat(raw[:10]), None
    when = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if when.tzinfo is not None:
        when = when.astimezone().replace(tzinfo=None)
    return when.date(), when


def tag_of(labels) -> str | None:
    """The project tag: the first 3-letter label (otf, row, bkt ...), in capitals."""
    for l in labels or []:
        if len(l) == 3 and l.isalpha() and l not in WHO:
            return l.upper()
    return None


def sort_out(tasks: list[dict], today: dt.date) -> dict:
    """Split tasks into what each part of the card shows."""
    work, life, proj = [], [], []
    timed, due_soon = [], []
    ai = 0
    schedule = {"status": "missing", "date": None, "events": []}
    for i, t in enumerate(tasks):
        labels = t.get("labels") or []
        content = " ".join(str(t.get("content") or "").split())
        if SCHEDULE_LABEL in labels:
            schedule = read_schedule(t.get("description") or "", today)
            continue
        header = content.startswith("* ")
        day, when = _due(t)
        if day and day > today:
            if (day - today).days <= DUE_SOON_DAYS:
                due_soon.append((day, content[2:] if header else content))
            continue
        if header or not content:
            continue
        if when and day == today:
            timed.append((f"{when:%H:%M}", content))
            continue
        row = {"t": content, "prio": t.get("priority", 1), "tag": tag_of(labels),
               "late": (today - day).days if day and day < today else 0,
               "today": day == today, "i": i}
        project = (t.get("project") or "").strip().lower()
        if project == "work":
            row["tag"] = None
            work.append(row)
        elif project == "projects":
            if "ai" in labels:
                ai += 1
            else:
                proj.append(row)
        else:
            life.append(row)
    key = lambda r: (0 if r["late"] else 1 if r["today"] else 2, -r["late"], -r["prio"], r["i"])
    for rows in (work, life, proj):
        rows.sort(key=key)
    events = list(schedule["events"]) + timed
    events.sort(key=lambda e: (e[0] != "ALL DAY", e[0]))
    due_soon.sort()
    return {"work": work, "life": life, "proj": proj, "ai": ai, "events": events,
            "schedule": schedule["status"], "due_soon": due_soon[:2]}


def weather(today: dt.date) -> dict | None:
    """Today's forecast for WEATHER_AT from Open-Meteo (free, no key). None if unreachable."""
    if not WEATHER_AT:
        return None
    lat, lon = WEATHER_AT
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
           f"&hourly=weather_code&timezone=auto&start_date={today}&end_date={today}")
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            d = json.load(r)
        dl, hr = d["daily"], d["hourly"]
        wet = [int(t[11:13]) for t, c in zip(hr["time"], hr["weather_code"])
               if c is not None and c >= 51 and 7 <= int(t[11:13]) <= 21]
        code = dl["weather_code"][0]
        word = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog"}.get(
            code, "Snow" if 71 <= code <= 86 else "Rain" if code >= 51 else "Cloudy")
        if wet:
            last = max(wet) + 1
            line = f"{word} till {last % 12 or 12}{'pm' if last >= 12 else 'am'}" if last < 21 else f"{word} all day"
        else:
            line = word
        return {"hi": round(dl["temperature_2m_max"][0]), "lo": round(dl["temperature_2m_min"][0]),
                "pop": dl["precipitation_probability_max"][0], "line": line,
                "wet": bool(wet), "snow": 71 <= code <= 86}
    except Exception:
        return None


# --- drawing ---------------------------------------------------------------------

def _fit(d, text, f, w):
    if d.textlength(text, font=f) <= w:
        return text
    while text and d.textlength(text + "…", font=f) > w:
        text = text[:-1]
    return text.rstrip(" ,:") + "…"


def _hdots(d, x0, x1, y, step=8):
    for x in range(int(x0), int(x1), step):
        d.line((x, y, min(x + step // 2, x1), y), fill=0, width=2)


def _vdots(d, x, y0, y1, step=8):
    for y in range(int(y0), int(y1), step):
        d.line((x, y, x, min(y + step // 2, y1)), fill=0, width=2)


def _pill(d, x, yc, tag, w=50, h=27):
    d.rounded_rectangle((x, yc - h // 2, x + w, yc + h // 2), radius=5, fill=0)
    d.text((x + w / 2, yc + 1), tag, font=F(20, "Bold Condensed"), fill=255, anchor="mm")


def _section(d, x0, x1, y, name, count):
    f = F(22, "Bold Condensed")
    d.text((x0, y), name, font=f, fill=0, anchor="ls")
    d.text((x1, y), str(count), font=f, fill=0, anchor="rs")
    _hdots(d, x0 + d.textlength(name, font=f) + 10, x1 - d.textlength(str(count), font=f) - 10, y - 7)


def _row(d, x0, x1, yc, r):
    s = 22
    d.rectangle((x0, yc - s // 2, x0 + s, yc + s // 2), outline=0, width=3)
    x = x0 + 34
    if r["tag"]:
        _pill(d, x, yc, r["tag"])
        x += 60
    right = x1
    if r["late"]:
        lab = f"{r['late']}D LATE"
        f = F(19, "Bold Condensed")
        lw = d.textlength(lab, font=f) + 14
        d.rounded_rectangle((x1 - lw, yc - 13, x1, yc + 13), radius=4, outline=0, width=2)
        d.text((x1 - lw / 2, yc + 1), lab, font=f, fill=0, anchor="mm")
        right = x1 - lw - 10
    bold = r["prio"] == 4 or r["late"] or r["today"]
    f = F(28, "Bold SemiCondensed" if bold else "SemiCondensed")
    d.text((x, yc + 1), _fit(d, r["t"], f, right - x), font=f, fill=0, anchor="lm")


def _cloud(d, x, y, wet, snow):
    d.ellipse((x + 6, y + 18, x + 46, y + 58), fill=0)
    d.ellipse((x + 30, y + 4, x + 82, y + 56), fill=0)
    d.ellipse((x + 64, y + 22, x + 98, y + 58), fill=0)
    d.rectangle((x + 26, y + 38, x + 80, y + 58), fill=0)
    for i in range(4 if wet else 0):
        dx = x + 18 + i * 20
        if snow:
            d.ellipse((dx, y + 70, dx + 9, y + 79), fill=0)
        else:
            d.line((dx + 8, y + 68, dx, y + 86), fill=0, width=4)


def plan(parts: list[tuple[str, list, str]], top: int, limit: int) -> list[dict]:
    """Decide how many rows each section shows. parts: (name, rows, extra note or "")."""
    out, y = [], top
    for name, rows, extra in parts:
        if not rows and not extra:
            continue
        if y + HEAD + RH > limit:              # no room for a heading and one line:
            break                              # leave it off (the sidebar still counts it)
        y += HEAD
        room = max(0, int((limit - y) // RH))
        k = len(rows)
        if k + (1 if extra else 0) > room:
            k = max(0, room - 1)
        more = len(rows) - k
        note = " · ".join(x for x in (f"+{more} more" + (" for you" if extra else "") if more else "", extra) if x)
        out.append({"name": name, "rows": rows[:k], "count": len(rows), "note": note})
        y += k * RH + (RH if note else 0) + GAP
    return out


def render(tasks: list[dict], today: dt.date | None = None, when: dt.datetime | None = None,
           wx="auto") -> tuple[Image.Image, dict]:
    """The card as a greyscale 812x1218 image, plus counts {total, shown, dropped}.

    wx: "auto" fetches the forecast, None leaves the weather out, or pass a dict.
    """
    today = today or dt.date.today()
    when = when or dt.datetime.now()
    s = sort_out(tasks, today)
    if wx == "auto":
        wx = weather(today)

    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    lx0, lx1 = M, W - M - SB - 24
    sx0, sx1 = W - M - SB + 4, W - M

    # footer: DUE SOON
    limit = H - M
    if s["due_soon"]:
        y = H - M - 4
        for day, what in reversed(s["due_soon"]):
            left = (day - today).days
            d.text((M, y), f"{day:%a} {day.day} {day:%b}".upper(), font=F(28, "Bold SemiCondensed"), fill=0, anchor="ls")
            d.text((M + 150, y), _fit(d, what, F(28), W - 2 * M - 270), font=F(28), fill=0, anchor="ls")
            d.text((W - M, y), "tomorrow" if left == 1 else f"{left} days", font=F(28, "Bold SemiCondensed"), fill=0, anchor="rs")
            y -= 40
        f = F(22, "Bold Condensed")
        d.text((M, y), "DUE SOON", font=f, fill=0, anchor="ls")
        _hdots(d, M + d.textlength("DUE SOON", font=f) + 10, W - M, y - 7)
        rule = y - 34
        d.rectangle((M, rule - 3, W - M, rule), fill=0)
        limit = rule - 22
    _vdots(d, W - M - SB - 11, M, limit)

    # sidebar: date, weather, schedule, counts
    y = M + 30
    d.text((sx0, y), f"{when:%A}".upper(), font=F(28, "Bold Condensed"), fill=0, anchor="ls")
    y += 128
    d.text((sx0 - 6, y), str(when.day), font=F(150, "Bold"), fill=0, anchor="ls")
    d.text((sx1, y - 70), f"{when:%b}".upper(), font=F(30, "Bold Condensed"), fill=0, anchor="rs")
    d.text((sx1, y - 38), f"{when:%Y}", font=F(24), fill=0, anchor="rs")
    y += 24
    _hdots(d, sx0, sx1, y)
    if wx:
        y += 22
        _cloud(d, sx0, y, wx["wet"], wx.get("snow"))
        d.text((sx1, y + 44), f"{wx['hi']}°", font=F(56, "Bold"), fill=0, anchor="rs")
        d.text((sx1, y + 80), f"low {wx['lo']}°", font=F(26), fill=0, anchor="rs")
        y += 124
        f = F(26, "SemiBold SemiCondensed")
        d.text((sx0, y), _fit(d, wx["line"], f, SB), font=f, fill=0, anchor="ls")
        y += 32
        d.text((sx0, y), f"{wx['pop']}% chance of {'snow' if wx.get('snow') else 'rain'}", font=F(24), fill=0, anchor="ls")
        y += 26
        _hdots(d, sx0, sx1, y)
    counts_h = 3 * 46 + 30
    if s["events"] or s["schedule"] == "stale":
        y += 40
        d.text((sx0, y), "SCHEDULE", font=F(22, "Bold Condensed"), fill=0, anchor="ls")
        y += 40
        if s["schedule"] == "stale":
            d.text((sx0, y), "Not updated today", font=F(26), fill=0, anchor="ls")
            y += 40
        evs = s["events"]
        fits = max(0, int((limit - counts_h - y) // 72))
        if len(evs) > fits:
            fits = max(0, fits - 1)
        for tm, what in evs[:fits]:
            d.text((sx0, y), tm, font=F(26, "Bold SemiCondensed"), fill=0, anchor="ls")
            d.text((sx0, y + 32), _fit(d, what, F(26), SB), font=F(26), fill=0, anchor="ls")
            y += 72
        if len(evs) > fits:
            d.text((sx0, y), f"+{len(evs) - fits} more", font=F(24), fill=0, anchor="ls")
            y += 36
        y += 4
        _hdots(d, sx0, sx1, y)
    y += 46
    for n, lab in ((len(s["work"]), "work"), (len(s["life"]), "life"), (len(s["proj"]), "projects")):
        d.text((sx0, y), str(n), font=F(40, "Bold"), fill=0, anchor="ls")
        d.text((sx0 + 62, y), lab, font=F(28), fill=0, anchor="ls")
        y += 46
    side_end = y - 46

    # list
    ai_note = f"{s['ai']} for AI" if s["ai"] else ""
    secs = plan([("WORK", s["work"], ""), ("LIFE", s["life"], ""), ("PROJECTS · YOURS", s["proj"], ai_note)],
                M + 30, limit)
    y = M + 30
    for sec in secs:
        _section(d, lx0, lx1, y, sec["name"], sec["count"])
        y += HEAD
        for r in sec["rows"]:
            _row(d, lx0, lx1, y, r)
            y += RH
        if sec["note"]:
            d.text((lx0 + 34, y + 2), sec["note"], font=F(24), fill=0, anchor="lm")
            y += RH
        y += GAP

    total = len(s["work"]) + len(s["life"]) + len(s["proj"])
    shown = sum(len(sec["rows"]) for sec in secs)
    return img, {"total": total, "shown": shown, "dropped": total - shown, "events": len(s["events"]),
                 "list_end": y - GAP, "side_end": side_end, "limit": limit, "weather": bool(wx)}
