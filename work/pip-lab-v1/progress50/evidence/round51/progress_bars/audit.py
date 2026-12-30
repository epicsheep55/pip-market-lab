"""PIP-405. Static review of the expanded outcome view, without opening trade records."""
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[6]
_BASE = "work/pip-lab-v1/progress50/"
_MANIFEST = _BASE + "steps/Proof-38504e8bc032.json"
_PAGE = "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"
_TEMPLATE = _BASE + "steps/Outcomes.html"
_SUMMARY = _BASE + "ops/Eleventh.json"
_PERIODS = _BASE + "ops/Periods.json"
_NOTES = _BASE + "steps/OutcomeReview.json"
_NEXT = _BASE + "steps/Next.json"
SOURCES = {
    _TEMPLATE: "3f14c1ecfc81cd7df54e8c96a7e46883bdcee03e5906767e08cf7340f146875e",
    _SUMMARY: "d7e0ba85ccd2f012c28afc1df33abfdd38bd67e60cf4a7ab86e8bc35601b955a",
    _PERIODS: "55e53a98c1e67c6b6149d05d490b5f3b177cadbb2898bd4139c2c39e80a4c8ca",
    _NOTES: "f3546dc849202a885986fc56e68b4b68f98b3f3982ba6e51c6fe9af2b117b914",
    _NEXT: "302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b",
}


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _read(path, digest):
    source = _ROOT / path
    _need(source.resolve() == source and source.is_file(), "Missing static report")
    data = source.read_bytes()
    _need(sha256(data).hexdigest() == digest, "Changed static report")
    return json.loads(data) if path.endswith(".json") else data.decode("utf-8")


def _pct(n, total):
    _need(type(n) is int and type(total) is int and 0 <= n <= total and total > 0, "Invalid fraction")
    return float((D(100*n)/total).quantize(D(".1"), rounding=ROUND_HALF_UP))


def _steps(steps, reference, notes):
    _need(len(steps) == len(reference) == len(notes) == 6, "Missing step")
    percentages = []
    for step, base, note in zip(steps, reference, notes):
        _need(step["observation"] == note, "Printed note changed")
        for key in ("gone", "n", "measure", "near"):
            _need(step.get(key) == base.get(key) and type(step.get(key)) is type(base.get(key)),
                  "Published step measure changed")
        percentages.append(_pct(step["gone"], step["n"]) if step.get("n") else None)
    _need(percentages == [25, 0, 0, 0, 0, None], "Changed step percentages")
    _need("Untested until 100 verified paper trades" in steps[4]["what"]
          and "repeat sales" in steps[3]["observation"], "Missing fresh-data qualification")
    return percentages


def _views(model):
    order = model["order"]
    _need(len(set(order)) == len(order) == 11 and order[:2] == ["0", "47"]
          and "daily" in order, "Unexpected aggregate or rule selection")
    tally = dict(criteria=0, overlaps=0, periods=0)
    for key in order:
        total = 40 if key == "0" else 4
        for period in ("full", "restart"):
            history = model["history"][key][period]
            overlap = model["cross"][key][period]
            series = model["periods"][key][period]
            _need(history["cases"] == overlap["n"] == total, "Window denominator mismatch")
            counts = history["counts"]
            _need(("control" in counts) == (key != "daily"), "Daily cannot compare with itself")
            if key == "0":
                _need(history["daily_cases"] == total-4, "Exclude all four daily cases")
            for criterion, count in counts.items():
                denominator = (total//2 if criterion == "extra" else
                               history.get("daily_cases", total) if criterion == "control" else total)
                _pct(count, denominator)
                tally["criteria"] += 1
            parts = [overlap[k] for k in ("both", "sale_only", "month_only", "neither")]
            for n in parts + [overlap["free"]]:
                _pct(n, total)
            both, sale, month, _ = parts
            _need(sum(parts) == total and both+sale == counts["no_best"]
                  and both+month == counts["no_month"], "Misleading overlap total")
            tally["overlaps"] += 1
            bars = series["bars"]
            _need(len(bars) == (4 if period == "full" else 1), "Date label mismatch")
            _pct(series["always"], total)
            for bar in bars:
                _need(bar["total"] == total, "Period denominator mismatch")
                gain, loss = bar["gain"], bar["loss"]
                for n in (gain, loss, total-gain-loss):
                    _pct(n, total)
                low, high = D(bar["minimum"]), D(bar["maximum"])
                _need(low <= high and (low < 0) == bool(loss) and (high > 0) == bool(gain),
                      "Range sign disagrees with printed count")
                _need(series["always"] <= gain, "All-period claims exceed gains")
                tally["periods"] += 1
            if period == "restart":
                _need(series["always"] == bars[0]["gain"] == counts["cash"],
                      "Restart balance inconsistent with the single period")
    return tally


def _labels(html):
    for text in (
        "Steps show requirements met. Historical bars show cases passing each test.",
        "get('track').hidden=!s.n", "const pc=100*s.gone/s.n", "get('bar').value=pc",
        "s.gone+' / '+s.n", "Ten rules", "t.cases/2:key==='control'&&t.daily_cases?t.daily_cases:t.cases",
        "const n=100*a/b", "a+' / '+b+' · '+(+n.toFixed(1))+'%'", "bar.style.width=n+'%'",
        "s.gain+' / '+s.total+' ahead'", "s.total-s.gain-s.loss", "seg.hidden=!n",
        "s.loss+' behind · '+vals[2]+' flat", "const total=v.n", "100*n/total",
        "v.both+' of '+total", "percent(v.both)", "bar.hidden=v[key]===0",
        "Each test starts from the original result.", "The short period repeats dates",
        "30 of 40 grew after costs.", "Five of 40 finished ahead.", "All 96 sales already appear"):
        _need(text in html, "Review outcome labels or display formulas")


def proof(model, html):
    manifest = _read(_MANIFEST, "b27fca4a51b8079b7fbceca6bdf2f22d478f528dec1542b0fe9a4a9598cfddc6")
    _need(manifest["page"] == _PAGE and all(manifest["source"][k] == v for k, v in SOURCES.items()),
          "Unapproved source")
    docs = {key: _read(key, value) for key, value in SOURCES.items()}
    if type(html) is bytes:
        html = html.decode("utf-8")
    _need(sha256(html.encode("utf-8")).hexdigest() == _PAGE, "Wrong page")
    _labels(html)
    percentages = _steps(model["steps"], docs[_NEXT]["steps"], docs[_NOTES]["notes"])
    counts = _views(model)
    summary = docs[_SUMMARY]
    _need(summary["verified_trades"] == summary["step_credit"] == 0
          and summary["live_authority"] is False, "No new credit expected")
    _need(model["history"] == summary["stats"] and model["cross"] == summary["detail"]
          and model["periods"] == docs[_PERIODS], "Displayed cases differ from signed-off summaries")
    _need(docs[_TEMPLATE].replace("@@MODEL@@", json.dumps(model, ensure_ascii=False)) == html,
          "Model or template differs from reviewed page")
    return dict(result="No numerical discrepancy. The expanded view uses 40 cases, 20 at extra "
                       "cost and 36 against daily. Separate removals passed in 24 of 40 (60%) "
                       "full cases and 0 of 40 restarts. No fresh trade credit.",
                issues=[
                    "Step 3 calls the balance a real $8 order. Use “A 50¢ practice quote may "
                    "differ from the order size allowed by an $8 balance.”",
                    "The no-cost card infers losses from the count above $8. A strict pass "
                    "count cannot exclude ties. Use “The remaining cases did not exceed $8.”"
                ], step_percentages=percentages, checked=counts)
