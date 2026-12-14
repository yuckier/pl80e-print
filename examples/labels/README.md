# Label maker

Big, glanceable stickers. Text is sized to fill the label; long text wraps without splitting words.

```powershell
cd pl80e-print\examples\labels
..\..\.venv\Scripts\python make_label.py freezer "Chili" --days 90
..\..\.venv\Scripts\python make_label.py box "Garage box 3" "winter tires" "jumper cables" --qr https://example.com/boxes/garage-3
..\..\.venv\Scripts\python make_label.py badge "Alex Rivera" --sub "Guest"
..\..\.venv\Scripts\python make_label.py tag "Happy birthday, Sam!" --sub "from Alex"
..\..\.venv\Scripts\python make_label.py big "FRAGILE"
```

Put `--dry-run out.png` **before** the command (`make_label.py --dry-run out.png big "FRAGILE"`) to
save the image instead of printing. Each label uses one whole 4x6 sticker.

![labels](../../docs/example-labels.png)

Easy to extend: each look is just a few lines in `make_label.py` using the same fonts and helpers as
the notes. Add a pantry label, a cable label, a return address, whatever you stick things on.
