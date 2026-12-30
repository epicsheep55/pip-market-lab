"""Read-only comparison of the tenth roadmap rule and its sealed study summaries."""
import csv
from datetime import date
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[6]
BASE = "work/pip-lab-v1/progress50/"
STUDY = BASE + "ideas/round47/"
MANIFEST = BASE + "steps/Proof-38504e8bc032.json"
PAGE = "outputs/Pip-Strategies/Roadmap.html"
PAGE_HASH = "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"
PROOF_HASH = "b27fca4a51b8079b7fbceca6bdf2f22d478f528dec1542b0fe9a4a9598cfddc6"
SOURCES = {
    STUDY+"Accounts.csv": "d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
    STUDY+"Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    STUDY+"Review.md": "e88ef621ca7d195bd1f51957ec5d086364c8414a1e86664157eef9f59063f3f2",
}
WINDOWS = {"full": 2025, "restart": 2026}
KEYS = set(product(WINDOWS, ("kucoin","binance"), ("0","200")))
DECIMALS = ("gross", "cost", "cash", "control", "passive", "no_best", "no_asset")


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _read(name, pin):
    raw = (ROOT/name).read_bytes()
    _need(sha256(raw).hexdigest() == pin, "changed file " + name)
    return raw.decode("utf-8-sig")


def _page():
    html = _read(PAGE, PAGE_HASH)
    model = json.JSONDecoder().raw_decode(html.split("const model=", 1)[1])[0]
    return model, html


def _inputs():
    manifest = json.loads(_read(MANIFEST, PROOF_HASH))
    _need(manifest["page"] == PAGE_HASH and all(manifest["source"][k] == v for k,v in SOURCES.items()),
          "roadmap source pin mismatch")
    docs = {k.removeprefix(STUDY): _read(k, v) for k,v in SOURCES.items()}
    release = json.loads(docs["Release.json"])
    _need(all(release["files"][n] == SOURCES[STUDY+n] for n in ("Accounts.csv", "Review.md"))
          and release["files"]["Agreement.json"] == release["agreement"], "release pin mismatch")
    return docs["Accounts.csv"], docs["Review.md"], release


def _accounts(raw, review):
    cases = {}
    for row in csv.DictReader(StringIO(raw, newline=""), strict=True):
        k = row["window"], row["feed"], row["micro"]
        _need(k in KEYS and k not in cases, "shifted or duplicated account key")
        x = {name: D(row[name]) for name in DECIMALS}
        _need(all(v.is_finite() for v in x.values()) and not row["problem"]
              and row["missing"] == row["unresolved"] == "0" and D(row["outstanding_debit"]) == 0
              and D(row["remaining_cash"]) == x["cash"] == 8+x["gross"]-x["cost"], "unsettled account")
        x.update(sales=int(row["sales"]), top=row["top"], micro=k[2], feed=k[1])
        cases[k] = x
    _need(cases.keys() == KEYS, "incomplete account set")
    # Cross-reference the displayed rows by feed, period and fee, never by file order.
    seen = set()
    for line in review.splitlines():
        if not line.startswith(("| Full |", "| Restart |")):
            continue
        period, feed, fee, sales, *amounts = (s.strip() for s in line.strip("|").split("|"))
        k = period.lower(), feed.lower(), {"Base":"0", "Extra":"200"}.get(fee)
        _need(k in cases and k not in seen and len(amounts) == 8, "invalid released account key")
        seen.add(k)
        x = cases[k]
        _need(int(sales) == x["sales"] and all(format(x[n], ".4f") == v for n,v in zip(DECIMALS, amounts)),
              "account values shifted across released keys")
        # This field is only published to four places in the authorized review.
        x["no_month"] = D(amounts[-1])
        _need(abs(x["no_month"] - 8) > D("0.00005"), "rounded month result is ambiguous")
    _need(seen == KEYS, "missing released account")
    return cases


def _format(x):
    rounded = x.quantize(D("0.01"), rounding=ROUND_HALF_UP)
    return format(x, ".4f") if rounded == 8 and x != 8 else format(rounded, "f")


def _summarize(items, year):
    extra = [x for x in items if x["micro"] == "200"]
    _need(len(items) == 4 and len(extra) == 2, "incorrect denominators")
    counts = {name: sum(x[name] > 8 for x in items) for name in ("cash","no_best","no_asset","no_month")}
    counts.update(passive=sum(x["cash"] > x["passive"] for x in items),
                  control=sum(x["cash"] > x["control"] for x in items),
                  extra=sum(x["cash"] > 8 for x in extra), sales=sum(x["sales"] >= 100 for x in items))
    ranges = {}
    for name in ("cash","no_best","no_asset","passive","extra","no_month"):
        values = [x["cash"] for x in extra] if name == "extra" else [x[name] for x in items]
        ranges[name] = [_format(min(values)), _format(max(values))]
    return dict(days=(date(2026,12,1)-date(year,8,1)).days, cases=len(items), counts=counts, ranges=ranges)


def _verify(cases, release):
    rows = {w:[x for k,x in cases.items() if k[0] == w] for w in WINDOWS}
    panels = {w:_summarize(rows[w], year) for w,year in WINDOWS.items()}
    full, restart = (panels[w] for w in WINDOWS)
    _need(release["key"] == ["window","feed","micro"] and release["cases"] == 8
          and (release["original_days"],release["restart_days"]) == (full["days"],restart["days"])
          and release["historical"] is release["overlapping"] is True and release["passed"] is False
          and release["new_market_evidence"] == release["new_quote_pairs"] == 0, "scope mismatch")
    for label, field in (("above_cash","cash"), ("above_passive","passive"),
                         ("above_cash_without_best_month","no_month")):
        _need(sum(p["counts"][field] for p in panels.values()) == release[label], "release count "+field)
    _need(full["counts"]["sales"] == release["cleared_full_sales_minimum"]
          and full["counts"]["control"] == release["full_beat_daily"]
          and sum(x["sales"] for x in rows["restart"]) == release["restart_reused_sales"]
          and release["verified"] == dict(Accounts=len(cases),Sales=sum(x["sales"] for x in cases.values()),
                                         Reviews=sum(p["days"] * 4 * p["cases"] for p in panels.values())),
          "release totals disagree")
    _need(all(x["top"] == "ZEC" and (x["no_asset"] > 8) == (x["feed"] == "binance")
              for x in rows["full"]), "unexpected full-period coin removal")
    _need(all(x["top"] == "XRP" and (x["no_asset"] > 8) == (x["feed"] == "kucoin" and x["micro"] == "0")
              for x in rows["restart"]), "unexpected restart coin removal")
    trailing = [(x["control"]-x["cash"])*100 for x in rows["full"]]
    gains = [(x["cash"]-8)*100 for x in rows["restart"]]
    return panels, f"{min(trailing):.0f}–{max(trailing):.0f}¢", f"{min(gains):.1f}–{max(gains):.1f}¢"


def proof(model, html):
    raw, review, release = _inputs()
    cases = _accounts(raw, review)
    panels, behind, gain = _verify(cases, release)
    issues = []
    displayed = model["history"]["47"]
    if displayed["title"] != "Strength during weak hours" or model["order"].count("47") != 1:
        issues.append("Tenth strategy title or selector mismatch")
    if model["links"].get("hist47") != "../../"+STUDY+"Review.md":
        issues.append("Tenth strategy link mismatch")
    for period, expected in panels.items():
        actual = displayed[period]
        for field in ("days","cases"):
            if type(actual.get(field)) is not int or actual[field] != expected[field]:
                issues.append(f"{period}.{field} should equal {expected[field]}")
        for field in ("counts", "ranges"):
            for key, target in expected[field].items():
                value = actual[field].get(key)
                if type(value) is not type(target) or value != target:
                    issues.append(f"{period}.{field}.{key} should equal {target}")
        if actual.get("daily_cases",4) != 4:
            issues.append(f"{period} should use all four matched daily accounts")
    _need("All four best restart sales were XRP" in review and "Subtracting August 2026’s settled gains" in review,
          "missing attribution in released review")
    for fragment in (
        "key==='extra'?t.cases/2", "key==='control'&&t.daily_cases?t.daily_cases:t.cases",
        "Aug 2025 · 487 days", "Aug 2026 · 122 days", "The extra charge is $0.0002 each way.",
        "txt('ending',range(t.ranges.cash));txt('absent',range(t.ranges.no_asset))",
        f"All four trailed the original daily rule by {behind}.",
        "Without ZEC, both Binance cases held up and both KuCoin cases fell below $8.",
        f"A gain of {gain} in each case. Without the best XRP sale, each ended below $8.",
        f"The same happened without August’s gains. All {release['restart_reused_sales']} sales already appear in the long history.",
    ):
        if fragment not in html:
            issues.append("Check tenth-rule page wording or logic for "+fragment)
    if f"The tenth rule gained {gain}" not in model["steps"][1]["observation"]:
        issues.append("Tenth-rule restart range in the overview disagrees")
    return dict(result=dict(rule="47", accounts=len(cases), full=panels["full"], restart=panels["restart"],
                            full_behind_daily=behind, restart_gain=gain, reused_restart_sales=release["restart_reused_sales"],
                            no_asset_exact={"|".join(k):str(x["no_asset"]) for k,x in sorted(cases.items())},
                            scope="The month column uses the four-place review table. Reused sales and their attribution "
                                  "come from published summaries. No underlying price or sales records were read."),
                issues=issues)


if __name__ == "__main__":
    print(json.dumps(proof(*_page()), indent=2))
