# pl80e-print

Print notes, pictures and a daily task card on a **POLONO PL80E** 4x6" thermal
label printer, over Bluetooth, from a Windows PC. Use it from the command line,
or hand it to an AI agent (Hermes, Claude Desktop, anything that speaks
[MCP](https://modelcontextprotocol.io)) so it can leave you paper.

| A note | The daily-card example |
|---|---|
| ![note](docs/example-note.png) | ![card](docs/example-daily-card.png) |

## Why this exists

The PL80E ships with a Windows driver aimed at shipping labels. Printing from code is
awkward because **the printer forgets its Bluetooth pairing key after every connection**,
so a normal Windows pairing goes stale and the next job pops an "Add a device" prompt.
This project works around that: before each job it removes the stale pairing, pairs again
from code (answering the printer's "confirm" itself), then sends TSPL commands over a
direct RFCOMM socket. No COM port, no driver, no prompt.

## Requirements

- Windows 10/11 with Bluetooth
- Python 3.11+
- A PL80E (other TSPL printers may work with tweaks, but this is only tested on the PL80E)

Windows only: pairing uses the WinRT Bluetooth APIs. Mac/Linux would need a different transport.

## Quickstart

```powershell
git clone https://github.com/yuckier/pl80e-print
cd pl80e-print
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

`setup.ps1` makes a virtual environment, installs packages, renders a test label (no paper),
finds your printer and saves its address, and checks it. Turn the printer on first. If it
isn't listed, add it once under Windows Settings > Bluetooth & devices, then re-run.

Then:

```powershell
.venv\Scripts\python note_printer.py --title "Groceries" "[ ] milk`n[ ] eggs"
.venv\Scripts\python note_printer.py --image photo.jpg --caption "Hello"
.venv\Scripts\python note_printer.py --pdf label.pdf          # one sticker per PDF page
.venv\Scripts\python note_printer.py --check          # is it ready? prints nothing
```

Add `--dry-run out.png` to any print command to see the label without using paper.

**Every print uses a whole 4x6 sticker** (die-cut labels). If you load a continuous roll,
set `PL80E_PAPER=continuous` and notes print only as long as their text.

## Note format

Plain text; the label is laid out from these conventions:

```
Morning:                      section heading (short line ending in a colon)
[ ] task      [x] done        checkbox; done is ticked and struck through
- item                        bullet (indent 2 spaces to nest)
1. item                       numbered
09:00 item   14:30-15:30 item timed entry
! urgent item                 bold, for priorities
---                           divider
```

Code goes in ``` fences. Text prints at about 10 pt. Three looks: `--theme ticket` (default),
`modern`, `notebook`. `python preview_sheet.py` renders them all side by side with no paper.
`--qr LINK` adds a scannable QR code.

## Use it from an AI agent (MCP)

`setup.ps1` prints the exact lines. In short, register `mcp_server.py` using the venv's
python (use forward slashes in YAML/JSON):

```yaml
mcp_servers:
  pl80e-print:
    command: C:/path/to/pl80e-print/.venv/Scripts/python.exe
    args: [C:/path/to/pl80e-print/mcp_server.py]
    timeout: 300
```

Tools: `print_note`, `print_image`, `print_pdf`, `check_printer`. A failed print returns a string starting
with `NOT PRINTED` so the agent can tell you why instead of retrying in a loop.

Since each print costs a sticker, tell your agent to print only when you ask.

## Practical examples

Each lives in [`examples/`](examples) and is meant to be copied and bent to your own use.

| Example | What it does |
|---|---|
| [`shipping-label/`](examples/shipping-label) | Print carrier label PDFs (any 4x6 label, even one tucked in the corner of a Letter page). Includes a fake-label generator and a **watch folder** that prints every PDF you save. |
| [`labels/`](examples/labels) | Freezer date labels, box labels with a QR code, name badges, gift tags, FRAGILE stickers. |
| [`daily-card/`](examples/daily-card) | A daily task card: to-dos, date, weather, schedule. |
| [`agent-recipes.md`](examples/agent-recipes.md) | Copy-paste prompts for an AI agent that can print: shipping, inventory, handoffs, digests. |

![labels](docs/example-labels.png)

### Shipping labels

Every carrier and shipping tool (Pirate Ship, Shippo, EasyPost, Canada Post, UPS, USPS...) gives
you the label as a PDF. `print_pdf` handles the awkward bits: it crops a 4x6 label sitting in
the corner of a Letter/A4 page so it fills the sticker, renders the PDF at print size so barcodes
stay sharp, and prints one sticker per page.

```powershell
.venv\Scripts\python note_printer.py --pdf label.pdf --dry-run preview.png   # look first, no paper
.venv\Scripts\python note_printer.py --pdf label.pdf                          # print it
.venv\Scripts\python examples\shipping-label\watch_folder.py C:\Labels       # print every PDF saved there
```

Always check one printed label scans before you stick it on a parcel (see the note in
[`examples/shipping-label/README.md`](examples/shipping-label/README.md)).

### Daily task card

[`examples/daily-card/`](examples/daily-card) turns a task list into one 4x6 card: sections
on the left, date, weather and schedule on the right, "due soon" along the bottom. It's an
**example of what you can build**, with one person's workflow baked in (Work / Life / Projects
sections, an `ai` label for tasks meant for an agent). Fork `card.py` and change `sort_out()`.

```powershell
cd examples\daily-card
..\..\.venv\Scripts\python daily_card.py --sample --dry-run card.png     # no printer needed
..\..\.venv\Scripts\python daily_card.py --tasks my-tasks.json --print
..\..\.venv\Scripts\python daily_card.py --todoist --dry-run card.png    # needs TODOIST_TOKEN
```

Copy `config.example.json` to `config.json` to add weather (free [Open-Meteo](https://open-meteo.com),
no key). Run it on a schedule with Windows Task Scheduler if you want it waiting each morning.

## How it works

- `layout.py` turns note text into styled 812 px-wide pages (203 dpi).
- `note_printer.py` thresholds them to 1-bit, wraps them in TSPL `BITMAP` commands, handles
  pairing and sending, and reads printer status (lid open, jam, out of paper).
- `mcp_server.py` exposes it to agents.

The printer address lives in `%APPDATA%\pl80e-print\config.json` (written by `--scan`), or set
`PL80E_BT_ADDR`.

## Troubleshooting

- **`pairing failed (AUTHENTICATION_TIMEOUT)`**: printer is off, asleep or out of range. Turn it
  on, stand close, retry.
- **An "Add a device" prompt appears in Windows**: the code pairing step failed; cancel the
  prompt and retry.
- **Only one PC should drive the printer.** Two PCs re-pairing it will keep knocking each other off.
- **Printer reports lid open / out of paper**: nothing is sent; fix it and retry.

## Tests

```powershell
.venv\Scripts\python tests\test_smoke.py
```

Render-only; no printer needed.

## License

MIT
