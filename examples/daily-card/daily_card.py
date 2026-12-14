# daily_card - EXAMPLE: print a daily task card on one 4x6 label (layout in card.py).
#
#   python daily_card.py --sample --dry-run card.png     render sample tasks, print nothing
#   python daily_card.py --tasks my-tasks.json --dry-run card.png
#   python daily_card.py --todoist --dry-run card.png    fetch from Todoist (needs a token)
#   python daily_card.py --todoist --print               ...and print it
#
# Task file format: see sample-tasks.json (the same fields Todoist uses, simplified).
# Todoist token: the TODOIST_TOKEN variable, or a file named in config.json.
# Weather: put your coordinates in config.json (copy config.example.json); omit it for no weather.
# No tasks means nothing is printed, so no label is wasted.

import argparse
import asyncio
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))          # note_printer.py, layout.py
sys.path.insert(0, HERE)

import card                                                 # noqa: E402
import note_printer                                         # noqa: E402

API = "https://api.todoist.com/api/v1"
_PRIO = {"p1": 4, "p2": 3, "p3": 2, "p4": 1}                # Todoist app p1 = API priority 4


def load_config() -> dict:
    path = os.path.join(HERE, "config.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    return {}


def load_tasks_file(path: str, today: dt.date) -> list[dict]:
    """Read a task file; {TODAY}, {YESTERDAY} and {IN_9_DAYS} in it are filled in (for the sample)."""
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    for key, days in (("{TODAY}", 0), ("{YESTERDAY}", -1), ("{IN_9_DAYS}", 9)):
        text = text.replace(key, (today + dt.timedelta(days=days)).isoformat())
    tasks = json.loads(text)
    for t in tasks:                                         # allow "p1".."p4" strings
        if isinstance(t.get("priority"), str):
            t["priority"] = _PRIO.get(t["priority"].lower(), 1)
    return tasks


def _get_all(path: str, tok: str) -> list[dict]:
    out, cursor = [], None
    for _ in range(50):
        q = {"limit": 200, **({"cursor": cursor} if cursor else {})}
        req = urllib.request.Request(f"{API}{path}?{urllib.parse.urlencode(q)}",
                                     headers={"Authorization": f"Bearer {tok}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                body = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit("Todoist rejected the token (401/403).")
            raise
        out += body.get("results", [])
        cursor = body.get("next_cursor")
        if not cursor:
            break
    return out


def fetch_todoist(cfg: dict) -> list[dict]:
    tok = os.environ.get("TODOIST_TOKEN", "").strip()
    if not tok and cfg.get("todoist_token_file"):
        with open(os.path.expanduser(cfg["todoist_token_file"]), encoding="utf-8-sig") as f:
            tok = f.read().strip()
    if not tok:
        sys.exit("No Todoist token: set TODOIST_TOKEN or todoist_token_file in config.json "
                 "(Todoist > Settings > Integrations > Developer).")
    names = {p["id"]: p.get("name", "") for p in _get_all("/projects", tok)}
    tasks = _get_all("/tasks", tok)
    for t in tasks:
        t["project"] = names.get(t.get("project_id"), "")
    return tasks


def main() -> None:
    ap = argparse.ArgumentParser(description="Print a daily task card on one label.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--sample", action="store_true", help="use sample-tasks.json")
    src.add_argument("--tasks", metavar="FILE.json", help="read tasks from a JSON file")
    src.add_argument("--todoist", action="store_true", help="fetch tasks from Todoist")
    ap.add_argument("--print", action="store_true", help="send the card to the printer")
    ap.add_argument("--dry-run", metavar="OUT.png", help="save the card image, print nothing")
    a = ap.parse_args()
    if not (a.print or a.dry_run):
        ap.error("choose --print and/or --dry-run OUT.png")

    cfg = load_config()
    w = cfg.get("weather")
    card.WEATHER_AT = (w["lat"], w["lon"]) if w else None
    today = dt.date.today()
    if a.sample:
        tasks = load_tasks_file(os.path.join(HERE, "sample-tasks.json"), today)
    elif a.tasks:
        tasks = load_tasks_file(a.tasks, today)
    else:
        tasks = fetch_todoist(cfg)

    img, info = card.render(tasks)
    print(f"{info['shown']} of {info['total']} to-dos fit"
          + (f", {info['dropped']} left off" if info["dropped"] else "")
          + ("" if info["weather"] else " (no weather)"))
    if a.dry_run:
        note_printer.to_bitmap(img).save(a.dry_run)
        print("wrote", a.dry_run)
    if a.print:
        if info["total"] == 0 and info["events"] == 0:
            sys.exit("Nothing to show, so no label was printed.")
        try:
            print(asyncio.run(note_printer._deliver([img], "label", "bluetooth", "daily card")))
        except (note_printer.PrinterError, OSError) as e:
            sys.exit(f"NOT PRINTED: {e}")


if __name__ == "__main__":
    main()
