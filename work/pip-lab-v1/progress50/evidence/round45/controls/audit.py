"""Static review of historical counts and denominators. No account calculations."""
from hashlib import sha256
import json
from pathlib import Path


_BASE = "work/pip-lab-v1/progress50/"
SOURCES = {
    _BASE+"evidence/round39/Comparison.json": "3f029535e3c3e99138835f498c26ff2620c9cc02b6dbf2d31ed9cfcbeeb4f770",
    _BASE+"evidence/round39/Review.md": "f14408652f61c79ca3da265f0f9d583f7c320a5416bdc36b114c428b5fdd26ad",
    _BASE+"evidence/round41/Review.md": "39b6afe01a6daf22b1a4bf574fd7df4a534a5ed639c256821092caa402ff9918",
    _BASE+"robustness/round43/Review.md": "b0a053ab77000c9cd827377d03c0fb7af80965690dadc5e1cad704704b7d7210",
    _BASE+"ops/Ninth.json": "9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9",
    _BASE+"ops/Ninth.md": "910ddd1c80134dc1ac5ad2b653d911d70d8424d2316ad588e7c84d12f245fdd8",
    _BASE+"steps/NineReview.json": "10db9c381387e08e4490141db661758b03614452eb08ea84e28eaee1f734219f",
}
_EARLIER = ("25", "27", "29", "31", "35", "37")
_ALL = (*_EARLIER, "41", "43", "daily")
_SPANS = ("full", "restart")
_METRICS = ("cash", "extra", "no_best", "no_month", "no_asset", "control", "passive", "sales")
_DAILY = ("cash", "passive", "no_best", "no_asset", "sales", "extra")
_DENOMS = {k: 18 if k == "extra" else 32 if k == "control" else 36 for k in _METRICS}


def _read():
    root = Path(__file__).resolve().parents[6]
    data = {}
    for name, expected in SOURCES.items():
        raw = (root/name).read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError("Changed historical source " + name)
        data[name.removeprefix(_BASE)] = json.loads(raw) if name.endswith(".json") else raw.decode()
    return data


def _table(md):
    return [list(map(str.strip, line.strip("|").split("|")))
            for line in md.splitlines() if line.startswith("| ")]


def _expected(data):
    summary = data["ops/Ninth.json"]
    expected = summary["stats"]
    prior = data["evidence/round39/Comparison.json"]
    if set(prior) != set(_EARLIER) or summary["verified_trades"] != 0 or summary["live_authority"] is not False:
        raise ValueError("Unexpected review scope")
    for name in _EARLIER:
        for span in _SPANS:
            counts = expected[name][span]["counts"]
            if prior[name][span] != {k: v for k, v in counts.items() if k != "no_month"}:
                raise ValueError("Earlier comparison disagrees")
    if "Every restart ended below $8" not in data["evidence/round39/Review.md"]:
        raise ValueError("Missing overlap review")
    daily = _table(data["evidence/round41/Review.md"])[1:]
    for name, row in zip(_DAILY, daily, strict=True):
        for span, ratio in zip(_SPANS, row[1:], strict=True):
            n = expected["daily"][span]["counts"][name]
            if ratio != f"{n}/{2 if name == 'extra' else 4}":
                raise ValueError("Daily summary disagrees")
    if ("Daily beat all 28 full-history alternatives." not in data["robustness/round43/Review.md"]
            or "behind the original." not in data["ops/Ninth.md"]):
        raise ValueError("Missing evidence for a strict daily lead")
    for row in _table(data["robustness/round43/Review.md"])[1:9]:
        name = "daily" if row[0] == "Original daily" else row[0].split()[0]
        if row[-2:] != [str(expected[name][s]["counts"]["no_month"]) for s in _SPANS]:
            raise ValueError("Month removal count disagrees")
    # first-table-attempt.txt also picked up an earlier table of market checks.
    totals = [row for row in _table(data["ops/Ninth.md"]) if len(row) == 3 and " / " in row[1]]
    for key, row in zip(_METRICS, totals, strict=True):
        for span, ratio in zip(_SPANS, row[1:], strict=True):
            total = sum(expected[m][span]["counts"].get(key, 0) for m in _ALL)
            if ratio != f"{total} / {_DENOMS[key]}" or expected["0"][span]["counts"][key] != total:
                raise ValueError("Nine-rule summary disagrees")
    return expected


def proof(model, html):
    data = _read()
    expected = _expected(data)
    history, steps = model["history"], model["steps"]
    if set(history) != set(("0", *_ALL)) or sorted(model["order"]) != sorted(history):
        raise ValueError("Wrong historical selections")
    if type(html) is not str:
        raise ValueError("Expected decoded page")
    for name, record in history.items():
        if record["title"] != expected[name]["title"]:
            raise ValueError("Method name changed")
        for span in _SPANS:
            cell = record[span]
            counts = cell["counts"]
            if any(type(n) is not int for n in counts.values()) or counts != expected[name][span]["counts"]:
                raise ValueError("Historical count changed")
            if (name == "daily") != ("control" not in counts):
                raise ValueError("Incorrect self-comparison")
            if (cell["cases"], cell["days"], cell.get("daily_cases")) != (
                    36 if name == "0" else 4, 487 if span == "full" else 122,
                    32 if name == "0" else None):
                raise ValueError("Wrong denominator or period")
    for index, target in ((1, 1), (2, 1), (3, 100), (4, 4)):
        if (type(steps[index]["gone"]) is not int or steps[index]["gone"] != 0
                or type(steps[index]["n"]) is not int or steps[index]["n"] != target):
            raise ValueError("Unsupported transfer of historical credit")
    for i in (1, 4):
        if steps[i]["observation"] != data["steps/NineReview.json"]["notes"][i]:
            raise ValueError("Changed historical observation")
    for literal in ("if(!(key in t.counts))continue;",
                    "b=key==='extra'?t.cases/2:key==='control'&&t.daily_cases?t.daily_cases:t.cases;",
                    "Comparisons with the daily rule omit the daily rule itself.",
                    "The short period repeats dates from the long one.", "Historical tests only"):
        if literal not in html:
            raise ValueError("Check historical display logic")
    checks = {s: history["0"][s]["counts"].copy() for s in _SPANS}
    wording = [
        {"original": "The daily rule led every comparison, but all four cases fell below $8 without ZEC.",
         "suggestion": "Daily beat all 32 matched alternatives over the full period. "
                       "All four daily balances fell below $8 without ZEC."},
        {"original": "Nine rules, two price histories and two cost levels gave 36 long cases.",
         "suggestion": "Nine rules on the same dates, with two price feeds and two cost levels, "
                       "gave 36 overlapping cases."},
    ]
    return dict(result="Historical counts agree", issues=[], counts=checks,
                wording=[w for w in wording if w["original"] in html],
                denominators=_DENOMS.copy(), earlier_counts_checked=84,
                daily_counts_checked=12, historical_credit=0,
                note="The daily rule contributes four cases per start and never compares to itself. "
                     "The restart reuses 122 days of the long period.")
