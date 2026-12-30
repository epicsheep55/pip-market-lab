"""PIP-165. Standalone, deterministic SVG from raw UTC marks with actual time gaps."""

import json
import runpy
import sys
from datetime import datetime
from html import escape
from pathlib import Path
from xml.etree import ElementTree as XML

HERE = Path(__file__).resolve().parent
P = runpy.run_path(str(HERE / "peaks.py"))
check = P["require"]
SVG = "{http://www.w3.org/2000/svg}"
LEFT, RIGHT, HEIGHT = 274, 1038, 105
SCALES = {"boozy": (150, 400), "bizzy": (275, 355), "breezy": (310, 380), "total": (750, 1100)}
INK, MUTED, GREEN, RED = "#142d3e", "#425e6b", "#007357", "#a13637"


def xt(slot):
    return LEFT + (RIGHT - LEFT) * slot / 720


def yt(cents, low, high, top):
    return top + HEIGHT * (high-cents/100) / (high-low)


def label(x, y, raw, size, color=INK, weight=400, anchor="start"):
    return (f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(raw))}</text>')


def money(x):
    return f"${x/100:,.2f}"


def line(x1, y1, x2, y2, color, dash=""):
    dotted = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}"{dotted}/>'


def groups(rows):
    slot = {d: i for i, d in enumerate(P["GRID"])}
    parts, prev = [], -1
    for r in rows:
        i = slot[r["hour_utc"]]
        if not parts or i != prev+1:
            parts.append([])
        parts[-1].append((i, r))
        prev = i
    return parts


def generate():
    rows = P["parse"](P["raw_source"]())
    blocks = groups(rows)
    report = json.loads((HERE / "Summary.json").read_bytes())
    profiles = {r["series"]: r for r in report["peaks"]}
    ticks = [(0, "25 Sep"), (127, "1 Oct"), (295, "8 Oct"), (463, "15 Oct"), (631, "22 Oct"), (720, "25 Oct")]
    gaps = [(a[-1][0]+1, b[0][0]-1) for a, b in zip(blocks, blocks[1:])]
    check([j-i+1 for i, j in gaps] == [14, 75], "Unexpected gap size")
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1240" height="806" viewBox="0 0 1240 806" '
           'role="img" aria-labelledby="title description" font-family="Segoe UI, Arial, sans-serif">',
           '<title id="title">The three bees peaked on different dates</title>',
           '<desc id="description">Four hourly equity series with a separate dollar scale for each. '
           'Boozy and the total peaked on September 26, Bizzy on September 27 and Breezy on October 8. '
           'All four ended below their starting amounts. The shaded gaps omit 14 and 75 readings.</desc>',
           '<rect width="1240" height="806" fill="#fbfcfa"/>',
           '<rect x="36" y="27" width="26" height="4" fill="#007357"/>',
           label(74, 34, "BEEBOTS     /     25 SEP – 25 OCT 2026     /     UTC", 14, GREEN, 700),
           label(1204, 34, "632 recorded readings    ·    89 missing", 15, MUTED, 600, "end"),
           label(34, 77, "The three bees peaked on different dates", 33, INK, 700),
           label(36, 111, "RECORDED HIGH", 13, MUTED, 700),
           label(1080, 111, "LAST READING", 13, MUTED, 700),
           line(LEFT, 106, LEFT+26, 106, "#68808b", "5 4"),
           label(LEFT+34, 111, "Original allocation", 14, MUTED),
           '<circle cx="466" cy="106" r="5" fill="#007357"/>',
           label(479, 111, "High", 14, MUTED),
           '<rect x="551" y="98" width="22" height="14" fill="#f6dfac"/>',
           label(582, 111, "Missing readings", 14, MUTED),
           label(RIGHT, 111, "Separate dollar scale per row", 14, MUTED, 600, "end")]
    for panel, (key, (floor, ceiling)) in enumerate(SCALES.items()):
        r = profiles[key]
        top = 145 + panel * 146
        base_y = yt(r["base"], floor, ceiling, top)
        title = "Combined" if key == "total" else key.capitalize()
        out.extend([f'<g id="{key}">', line(36, top-20, 1204, top-20, "#d6e0df"),
                    label(36, top+17, title, 23, INK, 700),
                    label(36, top+46, money(r["peak"]), 21, GREEN, 700),
                    label(36, top+68, f'+{float(r["peak_pct"]):.2f}%', 16, GREEN, 600)])
        stamp = datetime.fromisoformat(r["peak_utc"])
        month = "Sep" if stamp.month == 9 else "Oct"
        out.extend([label(36, top+96, f"{stamp.day} {month}   {stamp.hour:02d}:00", 16, MUTED),
                    label(1080, top+29, money(r["last"]), 21, INK, 700),
                    label(1080, top+53, f'−{abs(float(r["final_pct"])):.2f}%', 16, RED, 600),
                    label(1080, top+82, "Down " + money(r["giveback"]), 15, MUTED),
                    label(1080, top+101, "from high", 15, MUTED)])
        for k in (ceiling*100, r["base"], floor*100):
            height = yt(k, floor, ceiling, top)
            original = k == r["base"]
            out.append(label(LEFT-12, height+5, f"${k//100:,}", 14, INK if original else MUTED,
                             600 if original else 400, "end"))
        for n, _ in ticks:
            out.append(line(xt(n), top, xt(n), top+HEIGHT, "#d8e1e1"))
        for a, b in gaps:
            out.append(f'<rect class="gap" x="{xt(a-.5):.2f}" y="{top}" width="{xt(b+.5)-xt(a-.5):.2f}" '
                       f'height="{HEIGHT}" fill="#f9e9c5"><title>{b-a+1} missing readings</title></rect>')
        out.append(line(LEFT, base_y, RIGHT, base_y, "#718892", "5 4"))
        out.append(f'<clipPath id="{key}-above"><rect x="{LEFT-2}" y="{top}" width="{RIGHT-LEFT+4}" '
                   f'height="{base_y-top:.2f}"/></clipPath>')
        for j, block in enumerate(blocks):
            points = " ".join(f'{xt(i):.2f},{yt(row[key],floor,ceiling,top):.2f}' for i, row in block)
            out.append(f'<polyline id="{key}-{j}" points="{points}" fill="none" stroke="#24506a" '
                       'stroke-width="2.1" stroke-linejoin="round" stroke-linecap="round"/>')
            out.append(f'<polyline points="{points}" fill="none" stroke="{GREEN}" stroke-width="2.5" '
                       f'stroke-linejoin="round" clip-path="url(#{key}-above)"/>')
        peak_x, peak_y = xt(P["GRID"].index(r["peak_utc"])), yt(r["peak"], floor, ceiling, top)
        out.append(f'<circle id="{key}-high" cx="{peak_x:.2f}" cy="{peak_y:.2f}" r="6" stroke="#fff" '
                   f'stroke-width="2" fill="{GREEN}"><title>{escape(title)} high {money(r["peak"])} at '
                   f'{r["peak_utc"]}</title></circle>')
        out.append(f'<circle id="{key}-end" cx="{RIGHT}" cy="{yt(r["last"], floor, ceiling, top):.2f}" '
                   f'r="4.6" fill="{RED}" stroke="#fff" stroke-width="1.5"/></g>')
    out.extend(label(xt(slot), 718, title, 14, MUTED, 600, "middle") for slot, title in ticks)
    out.extend([line(36, 739, 1204, 739, "#d6e0df"),
                label(36, 764, "Percentages compare with $333 per bee and $999 combined. The last reading is 25 Oct at 17:00 UTC.", 15, MUTED),
                label(36, 787, "Source  ·  Creator Magic hourly account export. Missing readings on 1–2 Oct and 22–25 Oct are left blank.", 14, MUTED),
                "</svg>"])
    data = ("\n".join(out) + "\n").encode()
    return data, validate(data, rows)


def validate(data, rows):
    """Recover timestamps and prices from plotted coordinates, separate from the encoder."""
    tree = XML.fromstring(data)
    check(not any(tag.tag in (SVG+"script", SVG+"image", SVG+"foreignObject") for tag in tree.iter()), "Active SVG")
    by_time = {r["hour_utc"]: r for r in rows}
    result = {}
    for panel, (key, (low, high)) in enumerate(SCALES.items()):
        layer = tree.find(f"./{SVG}g[@id='{key}']")
        parts = [x for x in layer.findall(SVG+"polyline") if x.get("id")]
        check(len(parts) == 3 and len(layer.findall(SVG+"rect[@class='gap']")) == 2, "Gap count")
        seen, sizes = [], []
        for part in parts:
            previous = None
            points = part.get("points").split()
            sizes.append(len(points))
            for xy in points:
                x, y = map(float, xy.split(","))
                index = round((x-LEFT) * 720 / (RIGHT-LEFT))
                stamp = P["GRID"][index]
                check(stamp in by_time and (previous is None or index == previous+1), "Gap incorrectly bridged")
                previous = index
                recovered = high - (y-145-panel*146)/HEIGHT*(high-low)
                check(low < recovered < high, "Clipped point")
                check(abs(recovered - by_time[stamp][key]/100) <= .0051/HEIGHT*(high-low), "Wrong vertical scale")
                seen.append(stamp)
        check(seen == list(by_time), "Duplicated or dropped observation")
        marker = layer.find(SVG+"circle[@id='"+key+"-high']")
        x = float(marker.get("cx"))
        timestamp = P["GRID"][round((x-LEFT)*720/(RIGHT-LEFT))]
        check(by_time[timestamp][key] == max(r[key] for r in rows), "Misplaced high")
        result[key] = {"points": len(seen), "segments": sizes, "high": timestamp}
    return result


if __name__ == "__main__":
    check(sys.argv[1:] in (["record"], ["check"]), "Choose check or record")
    blob, result = generate()
    path = HERE / "Highs.svg"
    if sys.argv[1:] == ["record"] and not path.exists():
        with path.open("xb") as f:
            f.write(blob)
    check(path.read_bytes() == blob, "Plot changed")
    print(json.dumps(result))
