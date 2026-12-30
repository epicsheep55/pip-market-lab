"""Read-only audit of the two new history panels against the four authorized summaries."""
import csv
from datetime import date
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[6]
PREFIX = "work/pip-lab-v1/progress50/ideas/round"
SOURCES = {
    PREFIX+"41/Accounts.csv": "d968852903bbf4b9ff9064261379e7fa4dc33144e556a1c6d6250304894a7d37",
    PREFIX+"41/Review.md": "fa766534d497d7d4356f848ac85d1a6d18a70aea833efd0fdabb90c460339552",
    PREFIX+"43/Accounts.csv": "7f2dde2ec7673b3551347b85bc39d185ed838e49726738db4da546078e784227",
    PREFIX+"43/Review.md": "729915b1e681215f7fc98967dfacb627790ed4b549c6030dee3cb50eabb9f5f4",
}
PAGE_HASH = "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124"
RULES = {"41": "Lower volatility", "43": "Hold on a repeat signal"}
WINDOWS = {"full": 2025, "restart": 2026}
KEYS = set(product(WINDOWS, ("kucoin", "binance"), ("0", "200")))
MONEY = ("cash", "control", "passive", "no_asset", "no_best", "gross", "cost")
LINKED_LINE = "Each simulated account finished 20.38–44.63¢ behind the daily rule."


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _read():
    documents = {}
    for name, pin in SOURCES.items():
        data = (ROOT/name).read_bytes()
        _need(sha256(data).hexdigest() == pin, "source changed " + name)
        documents[name] = data.decode("utf-8-sig")
    return documents


def _page():
    raw = (ROOT/"outputs/Pip-Strategies/Roadmap.html").read_bytes()
    _need(sha256(raw).hexdigest() == PAGE_HASH, "unexpected roadmap version")
    html = raw.decode("utf-8-sig")
    return json.JSONDecoder().raw_decode(html.split("const model=", 1)[1])[0], html


def _load(raw):
    cases = {}
    for row in csv.DictReader(StringIO(raw, newline=""), strict=True):
        key = row["window"], row["feed"], row["micro"]
        _need(key in KEYS and key not in cases, "unknown or duplicate account")
        _need(not row["problem"] and row["missing"] == row["unresolved"] == "0"
              and D(row["outstanding_debit"]) == 0, "unsettled account")
        x = {k: D(row[k]) for k in MONEY}
        _need(all(v.is_finite() for v in x.values()) and x["cash"] == D(row["remaining_cash"])
              and x["cash"] == 8 + x["gross"] - x["cost"], "cash check failed")
        x.update(sales=int(row["sales"]), top=row["top"], feed=key[1], micro=key[2])
        cases[key] = x
    _need(cases.keys() == KEYS, "incomplete account set")
    return cases


def _amount(x):
    # Preserve which side of $8 a sub-cent difference falls on.
    cents = x.quantize(D("0.01"), rounding=ROUND_HALF_UP)
    return format(x, ".4f") if cents == 8 and x != 8 else format(cents, "f")


def _metrics(rows, window):
    extra = [r for r in rows if r["micro"] == "200"]
    _need(len(rows) == 4 and len(extra) == 2, "wrong case denominators")
    counts = dict(cash=sum(r["cash"] > 8 for r in rows),
                  extra=sum(r["cash"] > 8 for r in extra),
                  no_best=sum(r["no_best"] > 8 for r in rows),
                  no_asset=sum(r["no_asset"] > 8 for r in rows),
                  control=sum(r["cash"] > r["control"] for r in rows),
                  passive=sum(r["cash"] > r["passive"] for r in rows),
                  sales=sum(r["sales"] >= 100 for r in rows))
    ranges = {}
    for k in ("cash", "passive", "no_best", "no_asset", "extra"):
        values = [r["cash"] for r in extra] if k == "extra" else [r[k] for r in rows]
        ranges[k] = [_amount(min(values)), _amount(max(values))]
    return dict(cases=len(rows), days=(date(2026, 12, 1)-date(WINDOWS[window], 8, 1)).days,
                counts=counts, ranges=ranges)


def _compare(panel, expected, at, issues):
    for field in ("cases", "days"):
        if type(panel.get(field)) is not int or panel[field] != expected[field]:
            issues.append(f"{at}.{field} should be {expected[field]}")
    for field in ("counts", "ranges"):
        for key, target in expected[field].items():
            actual = panel.get(field, {}).get(key)
            if type(actual) is not type(target) or actual != target:
                issues.append(f"{at}.{field}.{key} should be {target}")
    if panel.get("daily_cases", 4) != 4:
        issues.append(at + " must use four daily comparisons")


def proof(model, html):
    """The caller provides the approved page and its embedded model. No page scripts run."""
    docs = _read()
    issues, summaries, groups, wins = [], {}, {}, []
    for rule, title in RULES.items():
        cases = _load(docs[PREFIX+rule+"/Accounts.csv"])
        panel = model["history"][rule]
        if panel.get("title") != title or model["order"].count(rule) != 1:
            issues.append(f"Rule {rule} should appear once as {title}")
        if model["links"].get("hist"+rule) != "../../"+PREFIX+rule+"/Review.md":
            issues.append(f"Rule {rule} should link to its own review")
        summaries[rule] = {}
        for window in WINDOWS:
            rows = [r for k, r in cases.items() if k[0] == window]
            groups[rule, window] = rows
            expected = _metrics(rows, window)
            summaries[rule][window] = expected
            _compare(panel[window], expected, rule+"."+window, issues)
            if window == "restart":
                wins.extend((rule, r) for r in rows if r["cash"] > 8)
    _need(len(wins) == 1, "unexpected restart winner count")
    rule, winner = wins[0]
    charged, = [r for r in groups[rule, "restart"] if r["feed"] == winner["feed"] and r["micro"] == "200"]
    _need((rule, winner["feed"], winner["micro"]) == ("41", "binance", "0") and
          charged["cash"] < 8 and winner["no_best"] < 8 and winner["no_asset"] < 8,
          "restart exception not corroborated")
    _need({r["sales"] for r in groups["41","full"]} == {73, 74} and
          all(r["gross"] > 0 and r["cash"] < 8 for r in groups["41","full"]), "sales or costs differ")
    _need(all(r["top"] == "ZEC" and r["no_asset"] < 8 and r["cash"] < r["control"]
              for r in groups["43","full"]) and
          all(r["control"] < r["cash"] < 8 for r in groups["43","restart"]), "repeat verdict differs")
    _need("reduced costs by 4.78–5.62¢" in docs[PREFIX+"43/Review.md"] and
          "The sole positive restart gained 0.40¢" in docs[PREFIX+"41/Review.md"], "summary text changed")
    for fragment in (
        "Smaller price swings left 73 or 74 sales. Each case gained before costs and lost after them.",
        f"One restart reached ${_amount(winner['cash'])}. The same prices with extra costs left ${_amount(charged['cash'])}.",
        "Holding on a repeat signal reduced costs but gave up more in gains. Every case fell below $8 without ZEC.",
        "Every restart beat the daily rule and still lost money.",
        f"Its {(winner['cash']-8)*100:.2f}¢ gain disappeared with higher costs.",
        "key==='extra'?t.cases/2", "Aug 2025 · 487 days", "Aug 2026 · 122 days",
    ):
        if fragment not in html:
            issues.append("Check roadmap wording or logic for " + fragment)
    full_gap = [(r["control"]-r["cash"])*100 for r in groups["43", "full"]]
    restart_lead = [(r["cash"]-r["control"])*100 for r in groups["43", "restart"]]
    _need(LINKED_LINE in docs[PREFIX+"43/Review.md"], "review wording differs")
    replacement = (f"The four full-period accounts finished {min(full_gap):.2f}–{max(full_gap):.2f}¢ behind the daily rule. "
                   f"The four restarts finished {min(restart_lead):.2f}–{max(restart_lead):.2f}¢ ahead of daily, but below $8.")
    return dict(result=dict(accounts=16, panels=summaries, checked_counts=28, checked_ranges=20,
                            restart=dict(rule=rule, feed=winner["feed"], cash=str(winner["cash"]),
                                         gain_cents=str((winner["cash"]-8)*100), extra_cash=str(charged["cash"]),
                                         no_best=str(winner["no_best"]), no_asset=str(winner["no_asset"])),
                            linked_review=dict(source=PREFIX+"43/Review.md", original=LINKED_LINE, replacement=replacement),
                            scope="Two rules, two overlapping starts, two feeds and two fees. Months are checked separately."),
                issues=issues)


if __name__ == "__main__":
    print(json.dumps(proof(*_page()), indent=2))
