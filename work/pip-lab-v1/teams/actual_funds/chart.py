"""Build the two-panel explanatory chart from derived output only."""
import json
from pathlib import Path
from xml.sax.saxutils import escape

folder = Path(__file__).resolve().parent
result = json.loads((folder / "Results.json").read_text(encoding="utf-8"))["outcomes"]["base"]
funds = ("SPMO", "MTUM", "IVV")
night, muted, teal, pale, rust = "#102e3b", "#435f69", "#006e68", "#dce6e8", "#9c4419"
out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="670" viewBox="0 0 1080 670" role="img" aria-labelledby="t d">',
       '<title id="t">Saving and spending from the same $40,000 start</title>',
       '<desc id="d">SPMO reached $206,915 after ten years against $520,000. In separate payment tests starting after five years, SPMO funded 19 of 60 bills, MTUM 16 to 17 and IVV 16.</desc>',
       '<rect width="1080" height="670" fill="#fafbf9"/>']


def rect(x, y, w, h, color, roundness=0):
    out.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" fill="{color}" rx="{roundness}"/>')


def label(x, y, phrase, size=20, weight=400, ink=night, anchor="start"):
    out.append(f'<text x="{x}" y="{y}" fill="{ink}" font-family="Arial, sans-serif" font-weight="{weight}" font-size="{size}" text-anchor="{anchor}">{escape(phrase)}</text>')


label(44, 53, "If all gains stayed invested for ten years", 33, 700)
label(44, 90, "$40,000 invested in January 2016, valued after sale costs in December 2025", 21, 400, muted)
label(1032, 135, "$520,000 target", 20, 700, rust, "end")
for j, name in enumerate(funds):
    y = 150 + j * 46
    width = result[name]["at120"] / 520000 * 864
    label(44, y + 21, name, 22, 700)
    rect(165, y, 864, 26, pale, 3)
    rect(165, y, width, 26, teal if j < 2 else "#42677f", 3)
    label(round(181 + width), y + 21, f'${result[name]["at120"]:,.0f}', 21, 700)
rect(1028, 143, 3, 133, rust)
rect(44, 304, 988, 1, "#abc2c7")
label(44, 356, "If payments began after five years instead", 33, 700)
label(44, 392, "Each December, reserve up to twelve $4,000 payments from wealth above $40,000.", 21, 400, muted)
for j in range(5):
    label(230 + j * 155, 440, str(2021 + j), 19, 700, muted, "middle")
label(1032, 440, "Funded", 19, 700, muted, "end")
for j, name in enumerate(funds):
    y = 459 + j * 44
    label(44, y + 19, name, 21, 700)
    for yr, filled in enumerate(result[name]["spending"]["funded_by_year"]):
        for month in range(12):
            color = teal if month < filled else pale
            if name == "MTUM" and yr == 4 and month == 2:
                color = rust
            rect(160 + yr * 155 + month * 12, y, 10, 24, color, 2)
    value = "16–17" if name == "MTUM" else str(result[name]["spending"]["bills"])
    label(1032, y + 19, f"{value} / 60", 20, 700, night, "end")
for x, text, color in ((44, "Funded", teal), (206, "Missed", pale), (360, "One bill depends on rounded fund returns", rust)):
    rect(x, 610, 14, 21, color, 2)
    label(x + 24, 628, text, 19, 400, muted)
out.append("</svg>")
(folder / "Outcomes.svg").write_text("\n".join(out) + "\n", encoding="utf-8")
