# MCP server (stdio) exposing the PL80E as a note printer for any MCP client (Hermes, Claude Desktop...).
#   python mcp_server.py

import os

try:
    from mcp.server.mcpserver import MCPServer      # mcp 2.x
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer  # mcp 1.x

import note_printer

mcp = MCPServer("pl80e-print")

_ERRORS = (ValueError, OSError, note_printer.PrinterError)
_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}


@mcp.tool()
async def print_note(text: str, title: str | None = None, qr: str | None = None) -> str:
    """Print a short note on the user's physical 4x6" thermal sticker label (Bluetooth).

    Each call uses a whole 4x6 sticky label, so only print things worth that, and
    call it once per note. Takes about 10 seconds. The label is laid out from
    plain-text conventions (no other markdown):
      "Morning:" or "# Morning"   section heading (short line ending in a colon)
      "[ ] task" / "[x] task"     checkbox, open / ticked and struck through
      "- item"                    bullet; indent 2 spaces to nest
      "1. item"                   numbered
      "09:00 item", "14:30-15:30 item"   timed entry
      "! " before any item        bold, for priorities
      "---"                       divider;  ``` fences   code, never reflowed
    Text is small (about 10 pt), so a whole day's to-do list fits on one label.
    `title` is an optional large heading, shown with today's date. `qr` is an optional link or short
    text printed as a scannable QR code in the bottom-right corner (keep it under
    ~150 characters). If the result starts with "NOT PRINTED", nothing came out:
    tell the user why instead of retrying in a loop.
    """
    try:
        return await note_printer.print_note_async(text, title, qr=qr)
    except _ERRORS as e:
        return f"NOT PRINTED: {e}"


@mcp.tool()
async def print_image(path: str, caption: str | None = None, style: str = "photo") -> str:
    """Print a picture from a local file on the user's 4x6" thermal sticker label (Bluetooth).

    The printer is black-and-white only (no grey), 203 dpi. `path` is an absolute
    path to a PNG/JPEG/GIF/BMP/WebP/TIFF on this machine. `style="photo"` dithers
    shades into dots (photos, shaded art); `style="line"` makes everything pure
    black or white (logos, line drawings, diagrams, text screenshots). Landscape
    pictures print sideways to fill the label. `caption` is optional text under
    the picture. Uses one whole label per call. If the result starts with
    "NOT PRINTED", nothing came out: tell the user why instead of retrying.
    """
    if os.path.splitext(path)[1].lower() not in _IMAGE_EXT:
        return f"NOT PRINTED: '{path}' is not a supported image file"
    if not os.path.isfile(path):
        return f"NOT PRINTED: no file at '{path}'"
    try:
        return await note_printer.print_image_async(path, caption, style)
    except _ERRORS as e:
        return f"NOT PRINTED: {e}"


@mcp.tool()
async def print_pdf(path: str, pages: str | None = None) -> str:
    """Print a PDF on the user's 4x6" thermal sticker label printer, one label per page.

    Made for shipping labels (Pirate Ship, Shippo, EasyPost, Canada Post, UPS, USPS...):
    pass the downloaded label PDF. A 4x6 label sitting in the corner of a Letter/A4 page is
    cropped automatically so it fills the whole sticker, and barcodes stay sharp. `path` is an
    absolute path to a PDF on this machine. `pages` is optional ("1", "1-2", "1,3"); default is
    every page, at most 10. Each page uses a whole label and cannot be un-printed, so for
    anything that cost money (postage) confirm with the user before printing, and never
    re-send because a reply was slow. If the result starts with "NOT PRINTED", nothing came
    out: tell the user why instead of retrying in a loop.
    """
    if os.path.splitext(path)[1].lower() != ".pdf":
        return f"NOT PRINTED: '{path}' is not a PDF"
    if not os.path.isfile(path):
        return f"NOT PRINTED: no file at '{path}'"
    try:
        return await note_printer.print_pdf_async(path, pages)
    except _ERRORS as e:
        return f"NOT PRINTED: {e}"


@mcp.tool()
async def check_printer() -> str:
    """Check the label printer is on, in range and ready, without printing anything."""
    try:
        return await note_printer.check_bluetooth()
    except _ERRORS as e:
        return f"NOT REACHABLE: {e}"


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    mcp.run()
