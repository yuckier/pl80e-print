# Agent recipes

Prompts you can give an AI agent that has the `pl80e-print` MCP tools (`print_note`, `print_image`,
`print_pdf`, `check_printer`). Each sticker is a whole 4x6 label, so the agent should print once, and
only when it makes sense. A good line to put in your agent's standing instructions:

> The label printer prints on real stickers. Only print when I ask or when a recipe says to. Call
> `check_printer` first if you're unsure it's on. If a print returns "NOT PRINTED", tell me why; don't retry.

## Shipping

> I saved a shipping label at `C:\Labels\order-1042.pdf`. Show me what's on it and wait for my OK, then print it.

(The agent can read the PDF itself to confirm the address matches the order, then call `print_pdf`.)

> For each paid order in this export (`orders.csv`), get its label PDF from the folder `C:\Labels`
> by order number. List which orders have a label and which are missing. Don't print yet.

> Print all the labels in `C:\Labels\today` in order number order, then tell me which ones went out.

## Packing and inventory

> I'm packing the garage into box 3: winter tires, jumper cables, tarp, 2 bungee cords. Print a
> box label with that list and a QR code that links to `https://example.com/boxes/garage-3`.

> Print a freezer label: "Chili", use by 90 days from today.

(An agent with only the MCP tools can do this with `print_note`. An agent that can run commands can use the big-text
version: `examples/labels/make_label.py freezer "Chili" --days 90`.)

## Handoffs and reminders

> Print a one-page handoff for tomorrow: the three most important things I haven't finished today
> from this chat, as a checklist. Title it "Tomorrow".

> It's 6:30. Print my day: today's calendar and open tasks.

(Via `print_note`, or the full card in `examples/daily-card` if the agent can run commands.)

> Print a note I can stick on the fridge: "Dentist Thursday 3:15 pm, bring insurance card", with a QR
> code to the clinic's booking page.

## Paper forms (agent asks, you tick with a pen)

> Print a checklist of the five options we discussed for the kitchen, with a checkbox beside each.
> I'll tick one on paper and tell you which.

## Digests

> At the end of each work session, print one sticker summarising what you did and what's left. Max 8
> lines. (One per session, not per task, so you don't use up stickers.)

## Tips

- Put the weekly sticker budget in the prompt ("at most 3 stickers a day") if you let an agent
  decide when to print.
- `preview` first: the CLI's `--dry-run out.png` shows exactly what would print, no paper.
- Agents can write notes in the format in the main README (`[ ] task`, `09:00 item`, `! urgent`).
