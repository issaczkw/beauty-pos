"""Checkout labels and browser print layouts for small thermal printers."""

from html import escape
from pathlib import Path
from tempfile import mkdtemp
import webbrowser


from i18n import tr
from myanmar_text import MY


def localize_receipt(body):
    output = []
    for line in body.splitlines():
        if "  × " in line or " × " in line:
            output.append(line[:-3] + MY["MMK"] if line.endswith(" MMK") else line)
            continue
        line = line.replace("  Myanmar time", "  " + MY["Myanmar time"])
        if line.endswith(" /  BEAUTY POS"):
            line = line[:-len("BEAUTY POS")] + MY["Beauty POS"]
        if " MMK" in line:
            line = line.replace(" MMK", " " + MY["MMK"], 1)
        if line.startswith("Condition: "):
            condition = line[len("Condition: "):]
            line = "Condition: " + tr(condition, burmese=True)
        if line.startswith("Recorded by: "):
            operator = line[len("Recorded by: "):]
            line = "Recorded by: " + tr(operator.title(), burmese=True)
        if line.startswith("Refund ") and line.endswith(" · Cash"):
            line = line[:-len("Cash")] + MY["Cash"]
        for prefix in ("Original sale", "Replacement sale", "Recorded by", "Reference", "Customer",
                       "Discount", "Condition", "Received", "Change", "Reason", "Refund", "Total", "Sale"):
            if line.startswith(prefix + ":") or line.startswith(prefix + " "):
                line = MY[prefix] + line[len(prefix):]
                break
        if line.startswith("Cash  ·"):
            line = MY["Cash"] + line[len("Cash"):]
        for status in ("Confirmed", "Pending"):
            if line.endswith("  ·  " + status):
                line = line[:-len(status)] + MY[status]
        output.append(line)
    return "\n".join(output) + "\n"


def thermal_html(body, width, burmese=False):
    if width not in (58, 80):
        raise ValueError("Choose 58 mm or 80 mm.")
    lang = "my" if burmese else "en"
    title = tr("Beauty POS receipt · {width} mm", burmese=burmese, width=width)
    button = tr("Print receipt", burmese=burmese)
    guidance = tr("Choose {width} mm paper on your thermal printer. Turn off browser headers and footers.",
                  burmese=burmese, width=width)
    return f"""<!doctype html>
<html lang="{lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{escape(title)}</title>
<style>
@page {{ margin: 2mm; }}
body {{ margin: 0; }}
pre {{ width: {width - 7}mm; margin: 0; overflow-wrap: anywhere; white-space: pre-wrap;
font: 10pt/1.4 'Noto Sans Myanmar', 'Myanmar Sangam MN', 'Pyidaungsu', system-ui, sans-serif; }}
aside {{ font: 14px system-ui; margin-bottom: 14px; padding: 12px; background: #f5f3ee; }}
@media print {{ aside {{ display: none; }} }}
</style>
<aside><button onclick="print()">{escape(button)}</button> {escape(guidance)}</aside>
<pre>{escape(body)}</pre></html>
"""


def open_thermal_print(body, width, burmese=False):
    folder = Path(mkdtemp(prefix="beauty-receipt-"))
    path = folder / "receipt.html"
    path.write_text(thermal_html(body, width, burmese), encoding="utf-8")
    if not webbrowser.open(path.as_uri()):
        raise OSError("Could not open the print preview in your browser.")
