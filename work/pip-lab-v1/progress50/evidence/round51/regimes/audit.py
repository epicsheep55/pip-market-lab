"""Compare the rejected PIP-395 follow-up to PIP-388 without pooling either study."""
import csv
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[6]
_BASE = "work/pip-lab-v1/progress50/"
_SEAL = _BASE + "steps/Proof-38504e8bc032.json"
PAGE = "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"
SOURCES = {
    _SEAL: "b27fca4a51b8079b7fbceca6bdf2f22d478f528dec1542b0fe9a4a9598cfddc6",
    _BASE + "ideas/round47/Accounts.csv": "d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
    _BASE + "ideas/round47/Review.md": "e88ef621ca7d195bd1f51957ec5d086364c8414a1e86664157eef9f59063f3f2",
    _BASE + "ideas/round47/Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    _BASE + "ideas/round49/Accounts.csv": "71bb81df0d925ed377781decd35fc272d618076bf87e826ddda0b960afa15cc7",
    _BASE + "ideas/round49/Review.md": "31dc677d3eb31ac1cd49bd777f6e3c5b27ef0247e83bd5f645b166ee8d772582",
    _BASE + "ideas/round49/Release.json": "8857b09fbea0ccbab1a55954dfa976aec81869ce709bb0861e47a7b805c4d282",
}
_KEYS = {(w, f, m) for w in ("full", "restart")
         for f in ("kucoin", "binance") for m in ("0", "200")}


def _require(value, reason):
    if not value:
        raise ValueError(reason)


def _read():
    raw = {}
    for name, pin in SOURCES.items():
        path = _ROOT / name
        _require(path == path.resolve() and path.is_relative_to(_ROOT), "Unexpected source")
        data = path.read_bytes()
        _require(sha256(data).hexdigest() == pin, "Changed source " + name)
        raw[name] = data
    seal = json.loads(raw[_SEAL])
    _require(seal["page"] == PAGE, "Incorrect published version")
    for name in SOURCES:
        if "/round47/" in name:
            _require(seal["source"][name] == SOURCES[name], "Tenth rule source mismatch")
        if "/round49/" in name:
            _require(name not in seal["source"], "Follow-up belongs to a separate review")
    return raw


def _accounts(raw, n):
    base = _BASE + f"ideas/round{n}/"
    info = json.loads(raw[base + "Release.json"])
    for item in ("Accounts.csv", "Review.md"):
        _require(info["files"][item] == sha256(raw[base + item]).hexdigest(), "Release mismatch")
    _require(info["cases"] == 8 and info["original_days"] == 487 and info["restart_days"] == 122
             and info["historical"] is info["overlapping"] is True
             and info["new_market_evidence"] == info["new_quote_pairs"] == 0
             and info["passed"] is info["accepted_for_live_use"] is False, "Review scope changed")
    review = raw[base + "Review.md"].decode("utf-8")
    _require(("PIP-388" if n == 47 else "PIP-395") in review.splitlines()[0]
             and "before December 1, 2026 UTC" in review
             and ("August 1 in 2025 and 2026" in review if n == 49 else
                  "August 1, 2025" in review and "August 1, 2026" in review), "Mismatched study dates")
    records = {}
    for row in csv.DictReader(StringIO(raw[base + "Accounts.csv"].decode("ascii")), strict=True):
        key = tuple(row[k] for k in ("window", "feed", "micro"))
        _require(key in _KEYS and key not in records, "Unexpected account")
        _require(row["missing"] == row["unresolved"] == "0" and not row["problem"]
                 and D(row["outstanding_debit"]) == 0
                 and D(row["cash"]) == D(row["remaining_cash"]) == 8 + D(row["gross"]) - D(row["cost"]),
                 "Unsettled or inconsistent account")
        records[key] = row
    _require(records.keys() == _KEYS, "Incomplete account set")
    _require(sum(int(row["sales"]) for row in records.values()) == info["verified"]["Sales"],
             "Unmatched historical sales count")
    return info, records


def _compare(raw):
    _, prior = _accounts(raw, 47)
    release, later = _accounts(raw, 49)
    _require(release["post_hoc_exploratory"] is True and release["qualifying_cases"] == 0,
             "Expected a rejected exploratory study")
    differences = {}
    for key, row in later.items():
        old = prior[key]
        _require(all(D(row[k]) == D(old[k]) for k in ("passive", "control")), "Control mismatch")
        differences["|".join(key)] = str(D(row["cash"]) - D(old["cash"]))
    full = [r for (w, _, _), r in later.items() if w == "full"]
    restart = [r for (w, _, _), r in later.items() if w == "restart"]
    _require(all(D(delta) < 0 for delta in differences.values()) and release["cases_beating_pip388"] == 0,
             "Follow-up no longer trails in every matched case")
    _require(sum(D(r["cash"]) > 8 for r in full) == release["above_cash"] == 2
             and all((D(r["cash"]) > 8) == (r["feed"] == "binance") for r in full)
             and all(int(r["sales"]) == {"kucoin": 28, "binance": 27}[r["feed"]] for r in full)
             and all(D(r["cash"]) < D(r["control"]) for r in full)
             and all(D(r["no_best"]) < 8 and D(r["no_asset"]) < 8 for r in full)
             and all(int(r["sales"]) < 100 for r in full) and release["cleared_full_sales_minimum"] == 0,
             "Unverified full-period result")
    _require(all(max(D(r["passive"]), D(r["control"])) < D(r["cash"]) < 8 for r in restart)
             and sum(int(r["sales"]) for r in restart) == release["restart_reused_sales"] == 6,
             "Unverified restart result")
    _require(all(D(row["cash"]) > 8 and D(row["no_best"]) < 8
                 for (window, _, _), row in prior.items() if window == "restart"),
             "Prior restart comparison changed")
    return dict(study="PIP-395", compared_with="PIP-388", historical=True,
                cases_trailing_tenth=len(differences), cash_minus_tenth_usd=differences,
                full_sales_by_feed={r["feed"]: int(r["sales"]) for r in full},
                full_above_cash=2, full_after_best_sale=0, full_after_top_coin=0, restart_above_cash=0,
                reused_restart_sales=release["restart_reused_sales"],
                new_archive_calculations=release["new_historical_calculations"],
                new_market_evidence=release["new_market_evidence"], qualified=False)


def proof(model, html):
    with localcontext() as ctx:
        ctx.prec = 50
        result = _compare(_read())
    if isinstance(html, bytes):
        html = html.decode("utf-8")
    issues = []
    history = model["history"]
    if "49" in history or "49" in model["order"] or "47" not in history:
        issues.append("Keep PIP-395 separate from the ten-rule comparison.")
    if "47" in history and history["47"]["restart"]["counts"]["cash"] != 4:
        issues.append("All four PIP-388 restarts beat cash. The separate PIP-395 restarts lost.")
    edits = [
        ("See the latest rule →", "See the tenth rule →"),
        ("Compare all rules →", "Compare the ten rules →"),
        ("The newest rule failed this check.", "The tenth rule failed this check."),
    ]
    wording = [dict(original=a, replacement=b) for a, b in edits if a in html]
    return dict(result=result, issues=issues, wording_fixes=wording,
                proposed_note="A separate, stricter follow-up (PIP-395) trailed the tenth rule in all eight comparisons. No full run reached 100 sales. It reused the same historical dates.",
                limit="Account summaries verify the comparisons. The release reports six repeated restart sales. These summaries cannot independently establish individual sale identities or actual fills.")
