# watch_folder - print every PDF that lands in a folder, then file it away.
#
# The "hands-free shipping" setup: point your browser's download folder (or the place your
# shipping site saves labels) at one folder, run this, and each label PDF you save comes out
# of the printer on its own.
#
#   python watch_folder.py C:\Labels            watch C:\Labels (Ctrl+C to stop)
#   python watch_folder.py C:\Labels --dry-run  show what it would print, print nothing
#
# Printed files move to <folder>\printed, files that keep failing to <folder>\failed.
# Safety: only PDFs, only in that one folder (not subfolders), a file is never printed twice,
# and a failing file is tried 3 times at most, so a dead printer cannot burn through stickers.

import argparse
import asyncio
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import note_printer                                         # noqa: E402

MAX_TRIES = 3


def settled(path: str) -> bool:
    """True once the file stopped growing (the browser finished downloading it)."""
    try:
        a = os.path.getsize(path)
        time.sleep(1.5)
        return a > 0 and a == os.path.getsize(path)
    except OSError:
        return False


def move(path: str, sub: str) -> None:
    dest = os.path.join(os.path.dirname(path), sub)
    os.makedirs(dest, exist_ok=True)
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.path.basename(path)}"
    shutil.move(path, os.path.join(dest, name))


def main() -> None:
    ap = argparse.ArgumentParser(description="Print every PDF dropped in a folder.")
    ap.add_argument("folder")
    ap.add_argument("--dry-run", action="store_true", help="list what would print, print nothing")
    ap.add_argument("--every", type=float, default=3, help="seconds between folder checks")
    ap.add_argument("--once", action="store_true", help="handle what is there now, then exit")
    a = ap.parse_args()
    folder = os.path.abspath(a.folder)
    os.makedirs(folder, exist_ok=True)
    tries: dict[str, int] = {}
    print(f"watching {folder} for PDFs{' (dry run)' if a.dry_run else ''}. Ctrl+C to stop.")
    while True:
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if not (name.lower().endswith(".pdf") and os.path.isfile(path)) or not settled(path):
                continue
            if a.dry_run:
                print("would print", name)
                move(path, "dry-run-seen")
                continue
            try:
                result = asyncio.run(note_printer.print_pdf_async(path))
                print(f"{time.strftime('%H:%M:%S')}  {name}: {result}")
                move(path, "printed")        # "Printed" or "Sent ..., but <caveat>": either way it went out
            except (note_printer.PrinterError, OSError, ValueError) as e:
                tries[path] = tries.get(path, 0) + 1
                print(f"{time.strftime('%H:%M:%S')}  {name}: NOT PRINTED ({tries[path]}/{MAX_TRIES}): {e}")
                if tries[path] >= MAX_TRIES:
                    move(path, "failed")
                    print(f"  giving up on {name}; moved to the failed folder")
                else:
                    time.sleep(30)
        if a.once:
            return
        time.sleep(a.every)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("stopped")
