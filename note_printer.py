# note_printer - print a text note on the POLONO PL80E.
#
# Text -> Pillow image (812 px wide, 203 dpi) -> TSPL BITMAP -> printer.
# Default transport is Bluetooth (direct RFCOMM socket, re-pairing from code
# before each job). --usb sends a RAW job through the Windows "PL80E" queue.
#
#   python note_printer.py "text of the note" [--title T] [--qr LINK] [--theme modern|ticket|notebook]
#   python note_printer.py --image photo.jpg [--caption C] [--style photo|line]
#   python note_printer.py --pdf label.pdf [--pages 1-2]     one sticker per PDF page
#   both: [--paper label|continuous] [--usb] [--dry-run out.png]     (--help for all)
#   python note_printer.py --scan     find the printer, save its Bluetooth address (once)
#   python note_printer.py --check    is it on, in range and ready? (prints nothing)

import ctypes
import os
import sys
import time
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageOps

import layout
from layout import CONT_MAX_H, LABEL_H, W

QUEUE_NAME = "PL80E"
ROW_BYTES = (W + 7) // 8
GAP_MM = 2
DENSITY = 8               # TSPL 1-15
SPEED = 4                 # TSPL 2-6
MARGIN = 32

# PAPER = "label": 4x6 die-cut labels; every note uses at least one whole label.
# PAPER = "continuous": gapless 4" roll or fanfold; each note is only as long as
# its text. Override with --paper, the paper= argument, or PL80E_PAPER.
PAPER = os.environ.get("PL80E_PAPER", "label")
PHOTO_GAMMA = 0.8         # <1 lightens mid-tones; thermal dots spread and print darker

# Note look: "ticket" (default), "modern" or "notebook" (see layout.py). Override with
# --theme, the theme= argument, or the PL80E_THEME environment variable.
THEMES = tuple(layout.STYLES)
qr_image = layout.qr_image


def render(text: str, title: str | None = None, paper: str | None = None,
           qr: str | None = None, theme: str | None = None) -> list[Image.Image]:
    """Lay a note out as page images (812 px wide, 203 dpi); see layout.py."""
    return layout.render(text, title, _check_paper(paper), qr, theme)


def _check_paper(paper: str | None) -> str:
    paper = paper or PAPER
    if paper not in ("label", "continuous"):
        raise ValueError(f"unknown paper '{paper}' (use 'label' or 'continuous')")
    return paper


# --- images ----------------------------------------------------------------

def render_image(path: str, caption: str | None = None, style: str = "photo",
                 paper: str | None = None) -> list[Image.Image]:
    """One page with a picture, scaled to fill the label, plus an optional caption.

    style="photo": Floyd-Steinberg dithering, for photos and shaded art.
    style="line":  hard black/white, for logos, line drawings, screenshots of text.
    Landscape pictures are turned sideways so they use the whole 4x6 label.
    """
    paper = _check_paper(paper)
    if style not in ("photo", "line"):
        raise ValueError("style must be 'photo' or 'line'")
    with Image.open(path) as f:
        src_img = ImageOps.exif_transpose(f)
        src_img.load()
    if src_img.mode in ("RGBA", "LA", "P", "PA"):
        rgba = src_img.convert("RGBA")
        src_img = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba)
    return _fit_gray(src_img.convert("L"), caption, style, paper)


def _fit_gray(gray: Image.Image, caption: str | None, style: str, paper: str) -> list[Image.Image]:
    """Scale a greyscale picture to fill the label (see render_image)."""
    # label: fixed 4x6 page, laid out sideways for landscape pictures
    landscape = paper == "label" and gray.width > gray.height * 1.15
    page_w, page_h = (LABEL_H, W) if landscape else (W, LABEL_H)

    cap_font = layout.font("bahnschrift.ttf", 38, "SemiBold")
    cap_lines = (sum((layout.wrap(t, cap_font, page_w - 2 * MARGIN) for t in caption.split("\n")), [])
                 if caption else [])
    cap_h = len(cap_lines) * 48 + 20 if cap_lines else 0
    box_w = page_w - 2 * MARGIN
    box_h = (page_h if paper == "label" else CONT_MAX_H) - 2 * MARGIN - cap_h
    scale = min(box_w / gray.width, box_h / gray.height)
    size = (max(1, round(gray.width * scale)), max(1, round(gray.height * scale)))
    gray = gray.resize(size, Image.LANCZOS)
    if paper == "continuous":
        page_h = size[1] + 2 * MARGIN + cap_h

    if style == "photo":
        gray = ImageOps.autocontrast(gray, cutoff=1)
        gray = gray.point(lambda p: round(255 * (p / 255) ** PHOTO_GAMMA))
        pic = gray.convert("1")                        # Floyd-Steinberg by default
    else:
        pic = gray.point(lambda p: 255 if p > 140 else 0).convert("1")

    page = Image.new("1", (page_w, page_h), 1)
    top = MARGIN + (box_h - size[1]) // 2 if paper == "label" else MARGIN
    page.paste(pic, ((page_w - size[0]) // 2, top))
    if cap_lines:
        d = ImageDraw.Draw(page)
        y = page_h - MARGIN - (len(cap_lines) - 1) * 48
        for ln in cap_lines:
            d.text((page_w // 2, y), ln, font=cap_font, fill=0, anchor="ms")
            y += 48
    if landscape:
        page = page.rotate(90, expand=True)
    return [page]


MAX_PDF_PAGES = 10


def _parse_pages(spec: str | None, n: int) -> list[int]:
    """'1', '2-4', '1,3,5-6' (1-based) -> zero-based page indexes. None = every page."""
    if not spec:
        return list(range(n))
    out: list[int] = []
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        lo, _, hi = part.partition("-")
        try:
            a, b = int(lo), int(hi or lo)
        except ValueError:
            raise ValueError(f"bad page list '{spec}' (use e.g. 1 or 1-3 or 1,3,5)") from None
        if a < 1 or b < a or b > n:
            raise ValueError(f"pages '{part}' are outside this {n}-page PDF")
        out += range(a - 1, b)
    return out


def render_pdf(path: str, pages: str | None = None, style: str = "line",
               paper: str | None = None, trim: bool = True) -> list[Image.Image]:
    """One label per PDF page, e.g. a carrier's shipping label.

    trim=True cuts away the white around the content first, so a 4x6 label sitting in the
    corner of a Letter/A4 page still fills the whole sticker. The page is rendered straight
    at label size (not shrunk afterwards) to keep barcodes crisp. style="line" (default)
    suits barcodes and text; "photo" dithers shades.
    """
    import pymupdf
    paper = _check_paper(paper)
    if style not in ("photo", "line"):
        raise ValueError("style must be 'photo' or 'line'")
    out: list[Image.Image] = []
    with pymupdf.open(path) as doc:
        idx = _parse_pages(pages, doc.page_count)
        if not idx:
            raise ValueError("no pages selected")
        if len(idx) > MAX_PDF_PAGES:
            raise ValueError(f"{len(idx)} pages is more than the {MAX_PDF_PAGES}-label limit; "
                             "choose fewer with pages=")
        for i in idx:
            page = doc[i]
            clip = page.rect
            if trim:
                pix = page.get_pixmap(dpi=50, colorspace=pymupdf.csGRAY, alpha=False)
                low = Image.frombytes("L", (pix.width, pix.height), pix.samples)
                box = ImageOps.invert(low).point(lambda p: 255 if p > 30 else 0).getbbox()
                if box:
                    sx, sy = page.rect.width / pix.width, page.rect.height / pix.height
                    pad = 4
                    clip = pymupdf.Rect(page.rect.x0 + box[0] * sx - pad, page.rect.y0 + box[1] * sy - pad,
                                        page.rect.x0 + box[2] * sx + pad, page.rect.y0 + box[3] * sy + pad
                                        ) & page.rect
            landscape = paper == "label" and clip.width > clip.height * 1.15
            box_w = (LABEL_H if landscape else W) - 2 * MARGIN
            box_h = ((W if landscape else LABEL_H) if paper == "label" else CONT_MAX_H) - 2 * MARGIN
            zoom = min(box_w / clip.width, box_h / clip.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip,
                                  colorspace=pymupdf.csGRAY, alpha=False)
            gray = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            out += _fit_gray(gray, None, style, paper)
    return out


def to_tspl(pages: list[Image.Image], paper: str | None = None) -> bytes:
    # Vendor-exact header (see print_card.py). Bit 0 = black dot on this firmware,
    # which is exactly how PIL packs mode "1" (0 = black), so no inversion.
    # Continuous paper = GAP 0 and a SIZE matching each page's own length.
    gap = f"{GAP_MM}.0" if (paper or PAPER) == "label" else "0.0"
    header = (
        "DIRECTION 0,0\r\n"
        "REFERENCE 0,0\r\n"
        "OFFSET 0 mm\r\n"
        "SET PEEL OFF\r\n"
        "SET CUTTER OFF\r\n"
        "SET TEAR ON\r\n"
        "SET RIBBON OFF\r\n"
        f"DENSITY {DENSITY}\r\n"
        f"SPEED {SPEED}\r\n"
    ).encode("ascii")
    out = b""
    for img in pages:
        h = img.height
        raster = to_bitmap(img).tobytes()
        assert len(raster) == ROW_BYTES * h
        mm = -(-h * 254 // 203) / 10          # page length in mm, rounded up to 0.1
        size = f"SIZE 101.6 mm, {mm:.1f} mm\r\nGAP {gap} mm,0 mm\r\n".encode("ascii")
        # full header per page, as the open-source driver does for multi-page jobs
        out += size + header + b"CLS\r\n" + f"BITMAP 0,0,{ROW_BYTES},{h},1,".encode("ascii") + raster
        out += b"\r\nPRINT 1,1\r\n"
    return out


def to_bitmap(img: Image.Image) -> Image.Image:
    """The exact 1-bit image the printer receives.

    Pages that are already 1-bit (dithered pictures) pass through; text pages
    get a hard threshold so letters stay crisp instead of grey-dithered.
    """
    if img.mode == "1":
        return img
    return img.point(lambda p: 255 if p > 150 else 0).convert("1")


# --- spooler ---------------------------------------------------------------

_winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
_winspool.OpenPrinterW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.HANDLE), wintypes.LPVOID]
_winspool.StartDocPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID]
_winspool.StartDocPrinterW.restype = wintypes.DWORD
_winspool.StartPagePrinter.argtypes = [wintypes.HANDLE]
_winspool.EndPagePrinter.argtypes = [wintypes.HANDLE]
_winspool.EndDocPrinter.argtypes = [wintypes.HANDLE]
_winspool.ClosePrinter.argtypes = [wintypes.HANDLE]
_winspool.WritePrinter.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD,
                                   ctypes.POINTER(wintypes.DWORD)]
_winspool.GetJobW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                              wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]


class _DOC_INFO_1W(ctypes.Structure):
    _fields_ = [("pDocName", wintypes.LPCWSTR),
                ("pOutputFile", wintypes.LPCWSTR),
                ("pDatatype", wintypes.LPCWSTR)]


class _JOB_INFO_1W(ctypes.Structure):
    _fields_ = [("JobId", wintypes.DWORD),
                ("pPrinterName", wintypes.LPWSTR), ("pMachineName", wintypes.LPWSTR),
                ("pUserName", wintypes.LPWSTR), ("pDocument", wintypes.LPWSTR),
                ("pDatatype", wintypes.LPWSTR), ("pStatus", wintypes.LPWSTR),
                ("Status", wintypes.DWORD), ("Priority", wintypes.DWORD),
                ("Position", wintypes.DWORD), ("TotalPages", wintypes.DWORD),
                ("PagesPrinted", wintypes.DWORD), ("Submitted", wintypes.WORD * 8)]


_JOB_FLAGS = {0x1: "paused", 0x2: "error", 0x4: "deleting", 0x8: "spooling",
              0x10: "printing", 0x20: "offline", 0x40: "paper out", 0x80: "printed",
              0x100: "deleted", 0x200: "blocked", 0x400: "needs attention",
              0x800: "restarting", 0x1000: "complete", 0x2000: "retained"}


def _job_state(handle, job_id: int) -> str | None:
    """Status text of a queued job, or None once it has left the queue."""
    needed = wintypes.DWORD(0)
    _winspool.GetJobW(handle, job_id, 1, None, 0, ctypes.byref(needed))
    if needed.value == 0:
        return None
    buf = ctypes.create_string_buffer(needed.value)
    if not _winspool.GetJobW(handle, job_id, 1, buf, needed.value, ctypes.byref(needed)):
        return None
    status = ctypes.cast(buf, ctypes.POINTER(_JOB_INFO_1W)).contents.Status
    if status & 0x1080:  # printed / complete, about to be removed
        return None
    return ", ".join(n for bit, n in _JOB_FLAGS.items() if status & bit) or "queued"


def send(payload: bytes, doc_name: str = "note", wait_s: float = 25.0) -> dict:
    """Submit a RAW job and watch it until it leaves the queue (or wait_s passes).

    The job stays in the spooler either way: if the printer is off or unplugged,
    Windows sends it when the printer comes back.
    """
    handle = wintypes.HANDLE()
    if not _winspool.OpenPrinterW(QUEUE_NAME, ctypes.byref(handle), None):
        raise OSError(f"cannot open print queue '{QUEUE_NAME}' (win32 error {ctypes.get_last_error()})")
    try:
        doc = _DOC_INFO_1W(doc_name, None, "RAW")
        job_id = _winspool.StartDocPrinterW(handle, 1, ctypes.byref(doc))
        if not job_id:
            raise OSError(f"StartDocPrinter failed (win32 error {ctypes.get_last_error()})")
        written = wintypes.DWORD(0)
        ok = _winspool.StartPagePrinter(handle) and _winspool.WritePrinter(
            handle, payload, len(payload), ctypes.byref(written))
        err = ctypes.get_last_error()
        _winspool.EndPagePrinter(handle)
        _winspool.EndDocPrinter(handle)
        if not ok or written.value != len(payload):
            raise OSError(f"spooled {written.value} of {len(payload)} bytes (win32 error {err})")

        deadline = time.monotonic() + wait_s
        state = _job_state(handle, job_id)
        while state is not None and time.monotonic() < deadline:
            time.sleep(0.5)
            state = _job_state(handle, job_id)
        return {"job_id": job_id, "bytes": len(payload), "delivered": state is None, "state": state}
    finally:
        _winspool.ClosePrinter(handle)


# --- bluetooth -------------------------------------------------------------
#
# The PL80E forgets its pairing key after every connection, so a normal Windows
# pairing goes stale and the next connect pops an "Add a device" prompt. We
# sidestep that: before each job, drop the stale pairing and pair again from
# code (the printer only asks for a plain "confirm", which we answer here), then
# talk TSPL over a direct RFCOMM socket. No COM port, no driver, no prompt.

CONFIG_FILE = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "pl80e-print", "config.json")


def bt_addr() -> str:
    """The printer's Bluetooth address: PL80E_BT_ADDR, else the saved config (see --scan)."""
    import json
    addr = os.environ.get("PL80E_BT_ADDR", "").strip()
    if not addr and os.path.isfile(CONFIG_FILE):
        with open(CONFIG_FILE, encoding="utf-8-sig") as f:
            addr = str(json.load(f).get("bt_addr", "")).strip()
    if not addr:
        raise PrinterError("no printer address set. Turn the printer on and run: "
                           "python note_printer.py --scan")
    return addr


def save_addr(addr: str) -> None:
    import json
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump({"bt_addr": addr}, f, indent=2)
BT_CHANNEL = 1
BT_ATTEMPTS = (0, 5, 15)            # seconds to wait before each attempt
_STATUS_BITS = {0x01: "lid open", 0x02: "paper jam", 0x04: "out of paper",
                0x08: "out of ribbon", 0x10: "paused"}


class PrinterError(Exception):
    pass


def _bt_lock():
    """One job at a time across all processes (two agents printing at once)."""
    import msvcrt, os, tempfile
    f = open(os.path.join(tempfile.gettempdir(), "pl80e-bt.lock"), "w")
    deadline = time.monotonic() + 180
    while True:
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return f
        except OSError:
            if time.monotonic() > deadline:
                raise PrinterError("another print job has held the printer for 3 minutes")
            time.sleep(0.5)


async def _bt_pair() -> None:
    import asyncio
    from winrt.windows.devices.bluetooth import BluetoothDevice
    from winrt.windows.devices.enumeration import DevicePairingKinds as K, DevicePairingResultStatus as S

    addr = int(bt_addr().replace(":", ""), 16)
    dev = await BluetoothDevice.from_bluetooth_address_async(addr)
    if dev is None:
        raise PrinterError("Windows cannot find the printer by its Bluetooth address")
    pairing = dev.device_information.pairing
    if pairing.is_paired:
        await pairing.unpair_async()
        dev.close()
        await asyncio.sleep(1.5)
        dev = await BluetoothDevice.from_bluetooth_address_async(addr)
        if dev is None:
            raise PrinterError("printer vanished after unpairing")
        pairing = dev.device_information.pairing

    def on_request(_sender, args):
        if args.pairing_kind == K.PROVIDE_PIN:
            args.accept("0000")
        else:
            args.accept()

    custom = pairing.custom
    token = custom.add_pairing_requested(on_request)
    try:
        res = await custom.pair_async(K.CONFIRM_ONLY | K.PROVIDE_PIN | K.CONFIRM_PIN_MATCH)
    finally:
        custom.remove_pairing_requested(token)
        dev.close()
    if res.status not in (S.PAIRED, S.ALREADY_PAIRED):
        raise PrinterError(f"pairing failed ({S(res.status).name}); printer off or out of range?")


def _bt_status(sock) -> int | None:
    """TSPL <ESC>!? status byte, or None if the printer did not answer."""
    import socket
    try:
        sock.settimeout(3)
        sock.send(b"\x1b!?")
        reply = sock.recv(16)
        return reply[-1] if reply else None
    except (socket.timeout, TimeoutError):
        return None


def _bt_problem(status: int | None) -> str | None:
    if not status:
        return None
    return ", ".join(n for bit, n in _STATUS_BITS.items() if status & bit) or None


def _bt_send(payload: bytes, n_pages: int) -> str:
    """Returns '' when the printer reports idle afterwards, else a caveat."""
    import socket
    sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    try:
        sock.settimeout(15)
        sock.connect((bt_addr(), BT_CHANNEL))
        problem = _bt_problem(_bt_status(sock))
        if problem:
            raise PrinterError(f"printer reports: {problem}. Nothing was sent.")
        sock.settimeout(60)
        sock.sendall(payload)
        # keep the link up until the printer is done, then ask how it went
        start = time.monotonic()
        while time.monotonic() - start < 15 + 15 * n_pages:
            time.sleep(1)
            status = _bt_status(sock)
            problem = _bt_problem(status)
            if problem:
                return f"but the printer then reported: {problem}"
            if status == 0 and time.monotonic() - start > 3 * n_pages:
                return ""
        return "but the printer never confirmed it finished"
    finally:
        sock.close()


async def send_bluetooth(payload: bytes, n_pages: int = 1) -> str:
    import asyncio
    lock = await asyncio.to_thread(_bt_lock)
    try:
        last = None
        for delay in BT_ATTEMPTS:
            await asyncio.sleep(delay)
            try:
                await _bt_pair()
                await asyncio.sleep(0.5)
            except (PrinterError, OSError) as e:
                last = e
                continue
            try:
                return await asyncio.to_thread(_bt_send, payload, n_pages)
            except PrinterError:
                raise                       # printer answered and said no: don't retry
            except OSError as e:
                last = e                    # link dropped; safe to try again
        raise PrinterError(f"could not reach the printer over Bluetooth after "
                           f"{len(BT_ATTEMPTS)} attempts ({last}). Is it on and in range?")
    finally:
        lock.close()


async def check_bluetooth() -> str:
    """Pair, connect and ask the printer for its status. Prints nothing."""
    import asyncio
    import socket
    lock = await asyncio.to_thread(_bt_lock)
    try:
        await _bt_pair()
        await asyncio.sleep(0.5)

        def probe():
            s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
            try:
                s.settimeout(15)
                s.connect((bt_addr(), BT_CHANNEL))
                return _bt_status(s)
            finally:
                s.close()
        status = await asyncio.to_thread(probe)
    finally:
        lock.close()
    if status is None:
        return "Connected over Bluetooth, but the printer did not answer the status query."
    problem = _bt_problem(status)
    return f"Printer reachable over Bluetooth but reports: {problem}." if problem else         "Printer ready: paired, connected and idle over Bluetooth."


async def scan_printers() -> list[tuple[str, str]]:
    """Bluetooth devices Windows knows about (paired or recently seen): [(name, address)]."""
    from winrt.windows.devices.bluetooth import BluetoothDevice
    from winrt.windows.devices.enumeration import DeviceInformation
    found = {}
    for paired in (True, False):
        selector = BluetoothDevice.get_device_selector_from_pairing_state(paired)
        for info in await DeviceInformation.find_all_async_aqs_filter(selector):
            addr = info.id.split("-")[-1].upper()          # ...Bluetooth<adapter>-<device address>
            if len(addr) == 17:
                found[addr] = info.name or "(unnamed)"
    return sorted(((n, a) for a, n in found.items()), key=lambda x: ("PL80" not in x[0].upper(), x[0]))


# --- public ----------------------------------------------------------------

async def _deliver(pages: list[Image.Image], paper: str, transport: str, doc: str) -> str:
    import asyncio
    payload = to_tspl(pages, paper)
    unit = "label" if paper == "label" else "strip"
    n = f"{len(pages)} {unit}{'s' if len(pages) > 1 else ''}"
    if paper == "continuous":
        n += f" ({sum(p.height for p in pages) * 25.4 / 203:.0f} mm)"
    if transport == "bluetooth":
        caveat = await send_bluetooth(payload, len(pages))
        return f"Printed {n} over Bluetooth." if not caveat else f"Sent {n} over Bluetooth, {caveat}."
    r = await asyncio.to_thread(send, payload, doc)
    if r["delivered"]:
        return f"Sent to printer: {n} (USB job {r['job_id']}, {r['bytes']:,} bytes)."
    return (f"Queued, not printed yet: {n} (job {r['job_id']}) is waiting in the Windows "
            f"queue with status '{r['state']}'. It will print by itself when the printer "
            f"is on and connected over USB. Do not resend.")


async def print_note_async(text: str, title: str | None = None, transport: str = "bluetooth",
                           paper: str | None = None, qr: str | None = None,
                           theme: str | None = None) -> str:
    if not text or not text.strip():
        raise ValueError("note text is empty")
    paper = _check_paper(paper)
    pages = render(text, title, paper, qr, theme)
    return await _deliver(pages, paper, transport, f"note: {(title or text).strip()[:40]}")


async def print_image_async(path: str, caption: str | None = None, style: str = "photo",
                            transport: str = "bluetooth", paper: str | None = None) -> str:
    paper = _check_paper(paper)
    pages = render_image(path, caption, style, paper)
    return await _deliver(pages, paper, transport, f"image: {os.path.basename(path)[:40]}")


async def print_pdf_async(path: str, pages: str | None = None, style: str = "line",
                          transport: str = "bluetooth", paper: str | None = None) -> str:
    paper = _check_paper(paper)
    labels = render_pdf(path, pages, style, paper)
    return await _deliver(labels, paper, transport, f"pdf: {os.path.basename(path)[:40]}")


def print_note(text: str, title: str | None = None, transport: str = "bluetooth",
               paper: str | None = None, qr: str | None = None, theme: str | None = None) -> str:
    import asyncio
    return asyncio.run(print_note_async(text, title, transport, paper, qr, theme))


def print_image(path: str, caption: str | None = None, style: str = "photo",
                transport: str = "bluetooth", paper: str | None = None) -> str:
    import asyncio
    return asyncio.run(print_image_async(path, caption, style, transport, paper))


def print_pdf(path: str, pages: str | None = None, style: str = "line",
              transport: str = "bluetooth", paper: str | None = None) -> str:
    import asyncio
    return asyncio.run(print_pdf_async(path, pages, style, transport, paper))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Print a note or a picture on the PL80E.")
    ap.add_argument("text", nargs="*", help="note text (read from stdin if omitted)")
    ap.add_argument("--title")
    ap.add_argument("--qr", help="link or text to add as a QR code")
    ap.add_argument("--theme", choices=THEMES, help="note look (default: PL80E_THEME or ticket)")
    ap.add_argument("--image", help="print this picture instead of a note")
    ap.add_argument("--pdf", help="print this PDF, one label per page (shipping labels etc.)")
    ap.add_argument("--pages", help="with --pdf: which pages, e.g. 1 or 1-2 or 1,3 (default all)")
    ap.add_argument("--caption", help="caption under the picture")
    ap.add_argument("--style", choices=("photo", "line"), help="images: photo (default) or line; PDFs default to line")
    ap.add_argument("--paper", choices=("label", "continuous"))
    ap.add_argument("--usb", action="store_true", help="send through the Windows queue over USB")
    ap.add_argument("--dry-run", metavar="OUT.png", help="save what would print; print nothing")
    ap.add_argument("--scan", action="store_true",
                    help="find the printer over Bluetooth and save its address")
    ap.add_argument("--check", action="store_true",
                    help="connect over Bluetooth and report printer status; prints nothing")
    a = ap.parse_args()
    if a.scan:
        import asyncio
        devices = asyncio.run(scan_printers())
        if not devices:
            sys.exit("No Bluetooth devices found. Turn the printer on, add it once in Windows "
                     "Settings > Bluetooth & devices > Add device, then run --scan again.")
        for i, (name, addr) in enumerate(devices, 1):
            print(f"{i}. {name}  {addr}")
        pick = 1 if len(devices) == 1 or "PL80" in devices[0][0].upper() else None
        if pick is None:
            pick = int(input("Which one is the printer? number: "))
        save_addr(devices[pick - 1][1])
        print(f"Saved {devices[pick - 1][1]} to {CONFIG_FILE}")
        sys.exit(0)
    if a.check:
        import asyncio
        try:
            print(asyncio.run(check_bluetooth()))
        except (PrinterError, OSError) as e:
            sys.exit(f"NOT REACHABLE: {e}")
        sys.exit(0)
    try:
        paper = _check_paper(a.paper)
        if a.pdf:
            pages = render_pdf(a.pdf, a.pages, a.style or "line", paper)
        elif a.image:
            pages = render_image(a.image, a.caption, a.style or "photo", paper)
        else:
            body = " ".join(a.text) if a.text else sys.stdin.read()
            if not body.strip():
                raise ValueError("note text is empty")
            pages = render(body, a.title, paper, a.qr, a.theme)
        if a.dry_run:
            for i, p in enumerate(pages, 1):
                path = a.dry_run if len(pages) == 1 else a.dry_run.replace(".png", f"-{i}.png")
                to_bitmap(p).save(path)
                print("wrote", path)
        else:
            import asyncio
            print(asyncio.run(_deliver(pages, paper, "usb" if a.usb else "bluetooth", "cli")))
    except (PrinterError, OSError, ValueError) as e:
        sys.exit(f"NOT PRINTED: {e}")
