"""PIP-417. Reconcile the existing historical panel without executing its script."""
from hashlib import sha256
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[6]
LAB = "work/pip-lab-v1/progress50/"
SEAL = LAB + "steps/Proof-648852dd22d3.json"
PRIOR = LAB + "steps/Previous-38504e8bc032.txt"
TEN = LAB + "ops/Eleventh.json"
PERIODS = LAB + "ops/Periods.json"
SOURCES = {
    SEAL: "83f63af6f49b6f22b0089b1ab9ae30af3d0b9838f620f701d3aa3b77988c95b7",
    PRIOR: "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109",
    TEN: "d7e0ba85ccd2f012c28afc1df33abfdd38bd67e60cf4a7ab86e8bc35601b955a",
    PERIODS: "55e53a98c1e67c6b6149d05d490b5f3b177cadbb2898bd4139c2c39e80a4c8ca",
}


def _read(name):
    data = (ROOT / name).read_bytes()
    if sha256(data).hexdigest() != SOURCES[name]:
        raise ValueError("source changed " + name)
    return data.decode("utf-8").replace("\r\n", "\n")


def _unique(pairs):
    output = dict(pairs)
    if len(output) != len(pairs):
        raise ValueError("duplicate model field")
    return output


def _model(page):
    if page.count("const model=") != 1:
        raise ValueError("expected one roadmap model")
    return json.JSONDecoder(object_pairs_hook=_unique).raw_decode(page.split("const model=")[1])[0]


def _section(page, start, end):
    a = page.index(start)
    return page[a:page.index(end, a)]


def _totals(history, detail, periods, window):
    # Count the ten individual rows, never count the aggregate as an eleventh rule.
    rules = {k: v[window] for k, v in history.items() if k != "0"}
    whole = history["0"][window]
    n = sum(row["cases"] for row in rules.values())
    daily = sum(row["cases"] for row in rules.values() if "control" in row["counts"])
    if (len(rules), n, daily) != (10, 40, 36) or any(
        row["cases"] != 4 or ("control" in row["counts"]) != (key != "daily")
        for key, row in rules.items()
    ):
        raise ValueError("wrong feed, cost or comparator coverage")
    counts = {k: sum(row["counts"].get(k, 0) for row in rules.values()) for k in whole["counts"]}
    if (n, daily, counts) != (whole["cases"], whole["daily_cases"], whole["counts"]):
        raise ValueError("summary differs from per-rule totals")
    cross = detail["0"][window]
    if any(sum(detail[key][window][k] for key in rules) != v for k, v in cross.items()):
        raise ValueError("overlap totals differ")
    if (cross["n"] != n or cross["both"] + cross["sale_only"] != counts["no_best"]
            or cross["both"] + cross["month_only"] != counts["no_month"]
            or sum(cross[k] for k in ("both", "sale_only", "month_only", "neither")) != n):
        raise ValueError("separate tests do not partition the cases")
    blocks = periods["0"][window]
    if len(blocks["bars"]) != (4 if window == "full" else 1) or any(
        bar["total"] != n or any(bar[k] != sum(periods[key][window]["bars"][i][k] for key in rules)
                                 for k in ("gain", "loss", "total"))
        for i, bar in enumerate(blocks["bars"])
    ):
        raise ValueError("period bars do not add up")
    return dict(days=whole["days"], counts=counts,
                denominators={k: {"control": daily, "extra": n//2}.get(k, n) for k in counts},
                both=cross["both"], gains=[x["gain"] for x in blocks["bars"]])


def proof(roadmap_html: str, scan_html: str):
    """The caller supplies the two archived pages. Never fetch an installed page."""
    issues, result = [], {}
    try:
        pins = json.loads(_read(SEAL))
        if pins["prior"] != SOURCES[PRIOR] or any(
            pins["source"][k] != v for k, v in SOURCES.items() if k != SEAL
        ):
            raise ValueError("publication receipt does not pin these inputs")
        previous, summary, periods = _read(PRIOR), json.loads(_read(TEN)), json.loads(_read(PERIODS))
        history, detail = summary["stats"], summary["detail"]
        result = {w: _totals(history, detail, periods, w) for w in ("full", "restart")}
        current = roadmap_html.replace("\r\n", "\n")
        prior, model = _model(previous), _model(current)
        for key, expected in (("history", history), ("cross", detail), ("periods", periods),
                              ("order", prior["order"])):
            want = json.dumps(expected, sort_keys=True)
            if any(json.dumps(page[key], sort_keys=True) != want for page in (prior, model)):
                issues.append("changed historical " + key)
        # The two intentional wording edits keep the original filters and counting logic.
        for start, end, old, new in (
            ("const labels=", "for(const el of ['rule'", "Five of 40 finished ahead.",
             "Five of 40 August–November 2026 restarts finished ahead."),
            ('<div id="history"', '<ul id="jobs"', "See how the cases overlap", "Read the ten-rule overview")
        ):
            expected = _section(previous, start, end).replace(old, new)
            if new not in expected or _section(current, start, end) != expected:
                issues.append("check historical wording or denominator logic at " + start)
        for phrase in ("Compare ten rules", "Only two of 40 full cases stayed above $8 without their best coin.",
                       "In the August–November 2026 restarts, none of 40 stayed above $8 after removing the biggest sale.",
                       "Separate follow-up. Start with $8"):
            if phrase not in current:
                issues.append("missing scope or qualifier " + phrase)
        if re.search(r"\b(?:ten[- ]rules?|40 cases|40 restarts)\b", scan_html, re.I):
            issues.append("unexpected historical comparison on scan page")
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError) as exc:
        issues.append(str(exc))
    return {"result": result, "issues": issues}
