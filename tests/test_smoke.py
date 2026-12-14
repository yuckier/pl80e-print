# Smoke tests: render only, no printer or Bluetooth needed.   python -m pytest   (or run directly)
import asyncio, os, sys, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "examples", "daily-card")]

import note_printer, layout, card, daily_card


def test_note_renders_one_label():
    pages = note_printer.render("Morning:\n[ ] a\n[x] b\n- c", "Title", "label")
    assert len(pages) == 1 and pages[0].size == (layout.W, layout.LABEL_H)


def test_tspl_payload():
    pages = note_printer.render("hello", None, "label")
    assert b"BITMAP" in note_printer.to_tspl(pages, "label")


def test_address_required(monkeypatch=None):
    os.environ.pop("PL80E_BT_ADDR", None)
    old, note_printer.CONFIG_FILE = note_printer.CONFIG_FILE, os.path.join(HERE, "nope.json")
    try:
        note_printer.bt_addr()
        assert False, "expected PrinterError"
    except note_printer.PrinterError as e:
        assert "--scan" in str(e)
    finally:
        note_printer.CONFIG_FILE = old


def test_address_from_env():
    os.environ["PL80E_BT_ADDR"] = "AA:BB:CC:DD:EE:FF"
    try:
        assert note_printer.bt_addr() == "AA:BB:CC:DD:EE:FF"
    finally:
        del os.environ["PL80E_BT_ADDR"]


def test_sample_card():
    today = dt.date.today()
    tasks = daily_card.load_tasks_file(os.path.join(ROOT, "examples", "daily-card", "sample-tasks.json"), today)
    img, info = card.render(tasks, today, wx=None)
    assert info["total"] == 7 and info["dropped"] == 0 and info["events"] == 3


def test_stale_schedule_never_shows_old_times():
    s = card.read_schedule("DATE 2000-01-01\n09:00 Old meeting", dt.date.today())
    assert s["status"] == "stale" and s["events"] == []


def test_mcp_tools():
    import mcp_server
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"print_note", "print_image", "check_printer"}


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
