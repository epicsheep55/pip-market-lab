"""Build the offline, script-free publication from checked tables only."""
import csv
import sys
from decimal import Decimal as D
from html import escape
from pathlib import Path

BASE = Path(__file__).resolve().parent
HINTS = {
    "2016": "The 2015 searches did not establish the full top five by the cutoff.",
    "2017": "S&P had moved Computer Sciences to its mid-cap index. Each share converted to one DXC share in April 2017.",
    "2018": "First Solar had left the index. It remains in the article test.",
    "2019": "Tripadvisor stayed in the basket after its index exit. Its return includes a special dividend. Abiomed’s later acquisition cannot repair its 2019 loss.",
    "2020": "The leading three names were all exposed to semiconductors. Lam’s December dividend was payable in January 2021.",
    "2021": "Carrier’s ranking included only a partial listing year. NVIDIA’s four-for-one split is already included.",
    "2022": "Signature Bank’s loss includes all four dividends. Its 2023 failure came after the modeled exit.",
    "2023": "The 2022 searches found three clear ranks, with no reliable way to identify fourth and fifth place.",
    "2024": "The printed percentages for NVIDIA and AMD look inconsistent with prices on the publication date. The five printed choices remain unchanged.",
    "2025": "The ranking included GE Vernova’s partial listing year. It traded for all of the following year.",
}


def rows(path):
    with (BASE / path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def money(x, signed=False):
    if x is None or x == "":
        return "—"
    num = D(x)
    sign = "−" if num < 0 else ("+" if signed and num > 0 else "")
    return f"{sign}&#36;{abs(num):,.0f}"


def tone(x):
    return "down" if D(x) < 0 else "up"


def link(url, text):
    assert url.startswith("https://")
    return f'<a href="{escape(url)}" rel="noreferrer">{escape(text)}</a>'


def coordinate(x):
    n = (D(x) - 28000) / 600
    assert 0 <= n <= 100
    return n


def detail(row, stocks, positions):
    year = row["year"]
    listed = row["priced"] == "5"
    index = money(row["index"])
    benefit = row["annual_gain"]
    controls = stocks[0]
    assert len(stocks) == len(positions) == 5
    base = D(20)
    ix = coordinate(row["index"])
    content = [f'<details data-year="{year}"><summary><time>{year}</time>',
               '<div class="track" aria-hidden="true">']
    if listed:
        tip = coordinate(row["basket"])
        content.append(f'<i class="bar {tone(benefit)}" style="--left:{min(base,tip):.5f}%;--size:{abs(tip-base):.5f}%"></i>')
        sign = tone(benefit)
    else:
        content.append("<small>No list</small>")
        sign = "muted"
    content.append(f'<i class="dot" style="--x:{ix:.5f}%"></i></div>'
                   f'<strong>{money(row["basket"])}</strong>'
                   f'<span class="profit {sign}">{money(benefit, True)}</span></summary>'
                   '<div class="detail">')
    block = controls["block"]
    content.append(f'<p>{escape(HINTS[year])} <a href="{block}/README.md">Evidence</a></p>')
    if listed:
        article = link(controls["article"], "Article from " + controls["published"])
        content.append(f'<p>{article} · {controls["entry"]} to {controls["exit"]} · Index {index}</p>'
                       '<table><thead><tr><th scope="col">Stock</th><th scope="col">Gross</th>'
                       '<th scope="col">Net gain</th><th scope="col">End</th></tr></thead><tbody>')
        for member, lot in zip(stocks, positions, strict=True):
            assert (member["ticker"], member["rank"]) == (lot["ticker"], lot["rank"])
            company = link(member["outcome"], member["ticker"])
            name = escape(member["issuer"])
            rate = D(member["pct"])
            content.append(f'<tr><th scope="row">{company} <span class="sym"> {name}</span></th>'
                           f'<td>{rate:+.2f}%</td><td class="{tone(lot["gain"])}">{money(lot["gain"],True)}</td>'
                           f'<td>{money(lot["net"])}</td></tr>')
        content.append('</tbody></table>'
                       f'<p>Net change <strong>{money(benefit,True)}</strong> after {money(row["fees"])} in charges. '
                       f'Leaving {row["omitted"]}’s fifth in cash would have ended at <strong>{money(row["without_best"])}</strong>.</p>')
    else:
        content.append(f'<p>Index {index}. No stock result enters the annual count. Reinvestment stops at this gap.</p>')
    return "".join(content) + "</div></details>"


def annual(cost, fresh, register, positions):
    selected = [r for r in fresh if r["cost"] == cost]
    full = [r for r in selected if r["priced"] == "5"]
    assert len(selected) == 10 and len(full) == 8
    assert sum(D(r["basket"]) > D(r["index"]) for r in full) == 7
    assert sum(D(r["basket"]) >= 88000 for r in full) == 0
    best = max(full, key=lambda r: D(r["basket"]))
    assert best["year"] == "2024"
    chart = []
    for row in selected:
        stocks = [r for r in register if r["year"] == row["year"]]
        lots = [r for r in positions if r["year"] == row["year"] and r["cost"] == cost]
        chart.append(detail(row, stocks, lots))
    return f'''<section class="view v{cost} panel">
<h2>One year from $40,000</h2>
<p>The highest finish was <strong>{money(best["basket"])}</strong> in 2024, averaging {money(best["annual_average"])} in net gains per month. Open a year to see the selections and sources.</p>
<div class="legend"><span><i></i>Stock gain</span><span><i class="loss"></i>Stock loss</span><span><i class="benchmark"></i>S&amp;P 500</span><span><i class="cash"></i>Cash</span></div>
<div class="chart">
<div class="axis"><span>Year</span><div class="scale"><em style="left:20%">$40k</em><em class="mid" style="left:53.333%">$60k</em><em>$88k goal</em></div><span>End</span><span>Net gain</span></div>
{"".join(chart)}</div></section>'''


def overall(cost, carried, attribution):
    rows_by_year = {int(r["year"]): r for r in carried if r["cost"] == cost}
    check = next(r for r in attribution if r["cost"] == cost and r["year"] == "2021")
    assert check["top"] == "NVDA"
    assert [y for y, row in rows_by_year.items() if row["annual_gain"] and D(row["annual_gain"]) >= 48000] == [2021]
    cards = []
    for end, start in ((2022, 2017), (2025, 2024)):
        t = rows_by_year[end]
        assert int(t["span_begin"]) == start
        cards.append(f'''<div class="panel"><h3>{start}–{end}</h3>
<table><tbody>
<tr><th scope="row">Five stocks</th><td>{money(t["basket"])}</td></tr>
<tr><th scope="row">Index</th><td>{money(t["index"])}</td></tr>
<tr><th scope="row">Best stock left out each year</th><td>{money(t["without_best"])}</td></tr>
<tr><th scope="row">Balance needed for the goal</th><td>{money(t["goal"])}</td></tr>
</tbody></table><p>Average gain per month <strong>{money(t["cumulative_average"])}</strong></p></div>''')
    return f'''<section class="view v{cost}">
<div class="runs">{"".join(cards)}</div>
<p class="hint">When the top stock is left out, its 20% stays in cash. The strongest name is only known afterward.</p>
<div class="call"><h3>One year cleared $48,000 on accumulated money</h3>
<p>In 2021 the account began at <strong>{money(check["opening"])}</strong> and gained <strong>{money(check["gain"])}</strong>.
NVIDIA alone contributed {money(check["top_net_gain"])}. Holding just that year’s NVIDIA share in cash would have left a gain of {money(check["gain_without_top_this_year"])}.
The full account lost {money(abs(D(rows_by_year[2022]["annual_gain"])))} in 2022. Neither period maintained the $4,000 monthly average.</p></div></section>'''


def build():
    costs = ("standard", "higher")
    page = (BASE / "Exhibit.template").read_text(encoding="utf-8-sig")
    page = page.replace("@@ANNUAL@@", "\n".join(
        annual(c, rows("Fresh.csv"), rows("Register.csv"), rows("Positions.csv")) for c in costs))
    page = page.replace("@@GROWTH@@", "\n".join(
        overall(c, rows("Carry.csv"), rows("Attribution.csv")) for c in costs))
    assert "@@" not in page and page.count("<details ") == 20 and "<script" not in page
    assert page.count("No list") == 4
    content = (page.rstrip() + "\n").encode()
    target = BASE / "Leaders.html"
    if not target.exists():
        with target.open("xb") as out:
            out.write(content)
    assert target.read_bytes() == content
    print("Reconstructed both fee views, 20 annual panels and four continuing examples.")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use unoptimized Python 3.12")
    build()
