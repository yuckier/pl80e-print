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


def _sample_pdf(tmp, letter):
    import subprocess
    out = os.path.join(tmp, "l.pdf" if letter else "s.pdf")
    cmd = [sys.executable, os.path.join(ROOT, "examples", "shipping-label", "make_sample_label.py"), out]
    subprocess.run(cmd + (["--letter"] if letter else []), check=True, capture_output=True)
    return out


def test_pdf_label_native_and_letter_corner():
    import tempfile
    from PIL import ImageChops
    with tempfile.TemporaryDirectory() as tmp:
        a = note_printer.render_pdf(_sample_pdf(tmp, False))
        b = note_printer.render_pdf(_sample_pdf(tmp, True))
    assert len(a) == len(b) == 1 and a[0].size == b[0].size == (layout.W, layout.LABEL_H)
    # the label cropped out of a Letter page must fill the sticker like the native 4x6 one
    assert a[0].convert("L").getbbox()[2] > layout.W * 0.9 and b[0].convert("L").getbbox()[2] > layout.W * 0.9


def test_pdf_bad_pages():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        pdf = _sample_pdf(tmp, False)
        for bad in ("2", "0", "x", "3-1"):
            try:
                note_printer.render_pdf(pdf, bad)
                assert False, bad
            except ValueError:
                pass


def test_label_maker_fits_long_text():
    sys.path.insert(0, os.path.join(ROOT, "examples", "labels"))
    import make_label
    img = make_label.centered("Grandma's slow cooker beef and barley soup with extra carrots", "USE BY X")
    assert img.size == (layout.W, layout.LABEL_H)


def test_mcp_tools():
    import mcp_server
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"print_note", "print_image", "print_pdf", "check_printer"}


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
