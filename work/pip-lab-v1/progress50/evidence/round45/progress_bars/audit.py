"""PIP-385. Inspect the six-step model and the installed rendering formulas offline."""
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[6]
_LAB = "work/pip-lab-v1/progress50/"
_NEXT = _LAB + "steps/Next.json"
_NOTES = _LAB + "steps/NineReview.json"
_SEQUENCE = _LAB + "evidence/round25/Status.json"
_MARKET = _LAB + "evidence/round35/Status.json"
_PRIOR = _LAB + "evidence/round37/Review.md"
_LATEST = _LAB + "evidence/round43/Progress.json"
_QA = _LAB + "steps/QA-1f6c84e55ab7-installed.json"
_PAGE = "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124"
SOURCES = {
    _NEXT: "302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b",
    _NOTES: "10db9c381387e08e4490141db661758b03614452eb08ea84e28eaee1f734219f",
    _SEQUENCE: "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178",
    _MARKET: "19c039dfe1dadff25f3dbbfcafc02d7752933e863b041d2504442e8fe72199b5",
    _PRIOR: "19b734482d335d8574fc69d3fdf2336d35cce4e2f09d26d8e797c7b27091cd0d",
    _LATEST: "197dcb9044fbe551e03942ff6159611358827aa02ce4e695bbc2c3bbef0b3b69",
    _QA: "644098c5bead9364d7c722cba49e1f47d4f3d98eabf8d80d0031a87a8e339543",
}


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _read(key):
    path = _ROOT / key
    _need(path.is_file() and path.resolve() == path, "Missing source")
    raw = path.read_bytes()
    _need(sha256(raw).hexdigest() == SOURCES[key], "Changed source " + key)
    return json.loads(raw) if key.endswith(".json") else raw.decode("utf-8")


def _pct(done, total):
    _need(type(done) is int and type(total) is int and 0 <= done <= total and total > 0,
          "Invalid progress fraction")
    return float((Decimal(100 * done) / total).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _steps(model, docs):
    original = docs[_NEXT]["steps"]
    verified = docs[_SEQUENCE]["steps"]
    notes = docs[_NOTES]["notes"]
    result = []
    _need(len(model["steps"]) == len(original) == len(verified) == len(notes) == 6,
          "Expected six steps")
    for i, (s, plan, evidence, note) in enumerate(zip(model["steps"], original, verified, notes), 1):
        _need(s["observation"] == note and s["near"] == plan["near"], "Step note or state changed")
        for key in ("who", "measure", "gone", "n"):
            _need(s.get(key) == plan.get(key) == evidence[key]
                  and type(s.get(key)) is type(evidence[key]), "Step count or unit changed")
        if i == 6:
            _need(s["near"] == "Your decision" and s.get("n") is None and s.get("gone") is None,
                  "Owner decision acquired a score")
            result.append(dict(step=i, done=None, total=None, percent=None))
        else:
            result.append(dict(step=i, done=s["gone"], total=s["n"], percent=_pct(s["gone"], s["n"])))
    _need([t[0] for t in model["steps"][0]["todo"]] == ["done", "wait", "wait", "wait"],
          "First step markers disagree")
    latest = docs[_LATEST]
    for i, name in ((0, "market"), (3, "paper")):
        _need(latest[name] == {k: result[i][k] for k in ("done", "total")}, "New report disagrees")
    _need(docs[_MARKET]["accepted_index"] is None and docs[_MARKET]["accepted_pairs"] == 0
          and docs[_MARKET]["verified_trades"] == result[3]["done"] == 0
          and latest["approved_markets"] == 0 and latest["diagnostic_only"] is True
          and latest["live_authority"] is False and "903 distinct outcome days" in docs[_PRIOR]
          and "zero new paper trades" in latest["paper_example"], "Fresh credit unsupported")
    return result


def _history(history):
    rules = set(history) - {"0"}
    _need(len(rules) == 9 and "daily" in rules, "Unexpected rule selection")
    checked = 0
    for period in ("full", "restart"):
        all_cases = history["0"][period]
        _need(all_cases["daily_cases"] == 32, "Daily comparator denominator changed")
        for name, study in history.items():
            view = study[period]
            _need(view["cases"] == (36 if name == "0" else 4), "Case denominator changed")
            expected = {"cash", "extra", "no_best", "no_asset", "no_month", "passive", "sales"}
            if name != "daily":
                expected.add("control")
            _need(set(view["counts"]) == expected, "Missing historical criterion")
            _need(("control" in view["counts"]) == (name != "daily"), "Daily self-comparison")
            for key, count in view["counts"].items():
                denom = view["cases"]
                if key == "extra":
                    denom //= 2
                if key == "control":
                    denom = view.get("daily_cases", denom)
                    _need(denom == (32 if name == "0" else 4), "Incorrect daily denominator")
                _pct(count, denom)
                checked += 1
        for key, value in all_cases["counts"].items():
            _need(sum(history[n][period]["counts"].get(key, 0) for n in rules) == value,
                  "Historical subtotal mismatch")
    _need(history["0"]["full"]["counts"]["cash"] == 26
          and history["0"]["restart"]["counts"]["cash"] == 1
          and history["daily"]["full"]["counts"]["cash"] == 4,
          "Profit counts changed")
    return checked


def _render(html):
    for fragment in ('<meter id="bar" min="0" max="100" aria-labelledby="ratio"></meter>',
                     "get('track').hidden=!s.n", "100*s.gone/s.n+'%'", "const pc=100*s.gone/s.n",
                     "txt('pct',pc+'%')", "get('bar').value=pc", "s.gone+' / '+s.n",
                     "s.n===1?(i===1?'No rule qualifies yet':'No full example yet')",
                     "key==='extra'?t.cases/2:key==='control'&&t.daily_cases?t.daily_cases:t.cases",
                     "const n=100*a/b", "+n.toFixed(1)", "bar.style.width=n+'%'",
                     "Step bars count finished checks. Test bars count cases."):
        _need(fragment in html, "Review the changed display formula or text")


def proof(model, html):
    docs = {k: _read(k) for k in SOURCES}
    if isinstance(html, bytes):
        html = html.decode("utf-8")
    _need(docs[_QA]["pin"] == _PAGE and sha256(html.encode("utf-8")).hexdigest() == _PAGE,
          "Unexpected installed page")
    _render(html)
    steps = _steps(model, docs)
    bars = _history(model["history"])
    embedded, _ = json.JSONDecoder().raw_decode(html.split("const model=", 1)[1])
    _need(model == embedded, "Supplied model differs from the page")
    return dict(
        result="All five numerical step meters match. The sixth is an unscored owner decision. "
               "Historical gains add zero verified new trades.",
        steps=steps, historical_meters=bars, verified_trades=steps[3]["done"],
        issues=[
            "The footer says finished checks. Use “Each step shows how many requirements it "
            "has met. Historical bars show the share of cases that passed each test. "
            "Neither predicts profit.”",
            "Step 5 can read like four failures. Use “0 of 4 passed. Testing starts "
            "after 100 verified paper trades and the required reviews.”",
            "Step 2 says two separate histories. Use “Check both price feeds over the "
            "same dates.” The restart reuses dates and cannot supply fresh trades."
        ])
