# Shipping labels

Print carrier labels (and any other PDF that is a 4x6 label) on the PL80E.

| File | What it is |
|---|---|
| `make_sample_label.py` | Draws a **fake** carrier-style label PDF so you can test without buying postage. `--letter` puts it in the corner of a Letter page, like most carriers' "print" PDFs. |
| `watch_folder.py` | Prints every PDF that lands in a folder, then moves it to `printed\`. |

## One label

```powershell
cd pl80e-print
.venv\Scripts\python examples\shipping-label\make_sample_label.py sample.pdf --letter
.venv\Scripts\python note_printer.py --pdf sample.pdf --dry-run preview.png    # see it, no paper
.venv\Scripts\python note_printer.py --pdf sample.pdf                          # print
```

Multi-page PDF (one label per page): `--pdf batch.pdf --pages 1-3`. At most 10 pages per print.

## Hands-free: print whatever you save

```powershell
.venv\Scripts\python examples\shipping-label\watch_folder.py C:\Labels
```

Set your shipping site's download location (or your browser's) to `C:\Labels`. Each PDF you save
prints once and moves to `C:\Labels\printed`. After 3 failed tries a file moves to `failed` so a dead
printer cannot eat your stickers. Try `--dry-run` first.

## From an AI agent

With the MCP server registered, an agent can call `print_pdf(path)`. A typical flow: the agent
buys or fetches the label through your shipping provider's API or website, saves the PDF, asks you
to confirm, then prints. See [`../agent-recipes.md`](../agent-recipes.md).

## Before you trust it with real parcels

- **Print one real label and scan the barcode with your phone, and ideally with the carrier's
  app or at a drop-off counter, before relying on it.** Thermal paper, 203 dpi and a rescaled
  label can all hurt scannability. Carriers' 4x6 labels are designed for 203 dpi printers like this
  one, so the native size usually scans fine.
- A label you scale up or down from a different size may not scan; stick to true 4x6 labels.
- Printed postage cannot be un-printed. Let the agent print only after you confirm.
- Check the sticker paper is the size your printer expects (4x6 die-cut, 2 mm gap).
