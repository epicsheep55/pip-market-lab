"""Static period reconciliation. The final four months recur in a separate $8 account."""
from datetime import date
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import io
import json

ROOT = Path(__file__).resolve().parents[6]
BASE = "work/pip-lab-v1/progress50/"
PAGE = "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"
SOURCES = {BASE + f: h for f, h in {
    "ops/Periods.json": "55e53a98c1e67c6b6149d05d490b5f3b177cadbb2898bd4139c2c39e80a4c8ca",
    "ops/Eleventh.json": "d7e0ba85ccd2f012c28afc1df33abfdd38bd67e60cf4a7ab86e8bc35601b955a",
    "ops/Eleventh.md": "cdab59cc4e4d3a91bddbdc03342a4336166a61c4030cbcb6649e331b0129ae5e",
    "robustness/round47/Blocks.csv": "9b39452c3be68f31a54551426d205113c8500a81df902fe77bdfc83500de89e8",
    "ideas/round47/Accounts.csv": "d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
    "ideas/round47/Review.md": "e88ef621ca7d195bd1f51957ec5d086364c8414a1e86664157eef9f59063f3f2",
    "steps/FirstPeriodCheck.md": "b169c425bca0bd47f64717de9d330aff85fa1bb5bf27a774781ac97525e6727a",
}.items()}
RULES = ("daily", "25", "27", "29", "31", "35", "37", "41", "43", "47")
TERMS = tuple(product(("kucoin", "binance"), ("0", "200")))
ANCHORS = ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-12-01")
SPANS = dict(zip("ABCD", zip(ANCHORS, ANCHORS[1:])))
SPANS["R"] = SPANS["D"]


def _require(ok, label):
    if not ok:
        raise ValueError(label)


def _read():
    data = {}
    for path, pin in SOURCES.items():
        file = ROOT / path
        _require(file.resolve() == file and file.is_file(), "Missing or redirected period evidence")
        raw = file.read_bytes()
        _require(sha256(raw).hexdigest() == pin, "Period source changed")
        value = raw.decode("utf-8-sig")
        if path.endswith(".json"):
            value = json.loads(value)
        if path.endswith(".csv"):
            value = list(csv.DictReader(io.StringIO(value), strict=True))
        data[file.name] = value
    return data


def _cells(data):
    summary = data["Eleventh.json"]
    for path in ("robustness/round47/Blocks.csv", "ideas/round47/Accounts.csv"):
        _require(summary["inputs"][path] == SOURCES[BASE+path], "Summary input mismatch")
    rows = {}
    cells = {}
    for row in data["Blocks.csv"]:
        rule, feed, fee, b = row["rule"].removeprefix("r"), row["feed"], row["micro"], row["block"]
        key = rule, feed, fee, b
        _require(key not in rows and b in SPANS, "Duplicate or invalid block")
        begin, end = SPANS[b]
        _require((row["start"], row["end_exclusive"]) == (begin, end) and
                 int(row["days"]) == (date.fromisoformat(end)-date.fromisoformat(begin)).days, "Wrong UTC block")
        net = D(row["net"])
        _require(net == D(row["settled_close"])-D(row["settled_open"]) ==
                 D(row["inherited"])+D(row["within"]), "Sale-date net mismatch")
        _require(D(row["free_change"]) == D(row["free_close"])-D(row["free_open"]) ==
                 net+D(row["outstanding_in"])-D(row["outstanding_out"]), "Held debit mismatch")
        cells[key], rows[key] = net, row
    previous = [(rule, feed, fee) for rule in RULES[:-1] for feed, fee in TERMS]
    _require(set(rows) == {(*k, b) for k in previous for b in "ABCDR"}, "Missing rule, feed or fee")
    for key in previous:
        for b in "AR":
            first = rows[*key, b]
            _require(D(first["settled_open"]) == D(first["free_open"]) == 8 and
                     D(first["outstanding_in"]) == 0, "Wrong opening or reset")
        for a, b in zip("ABC", "BCD"):
            left, right = rows[*key, a], rows[*key, b]
            for close, opening in (("settled_close", "settled_open"), ("free_close", "free_open"),
                                   ("outstanding_out", "outstanding_in")):
                _require(D(left[close]) == D(right[opening]), "Broken continuing balance")
    _require("August 1, 2025" in data["Review.md"] and "August 1, 2026" in data["Review.md"] and
             "before December 1, 2026 UTC" in data["Review.md"], "New-rule dates disagree")
    keys = {"|".join((window, feed, fee)) for window in ("full", "restart") for feed, fee in TERMS}
    _require(set(summary["new_rule"]) == keys, "Wrong new-rule account keys")
    restarts = 0
    for row in data["Accounts.csv"]:
        span, feed, fee = row["window"], row["feed"], row["micro"]
        name = "|".join((span, feed, fee))
        _require(name in keys, "Repeated or unrecognized new account")
        keys.remove(name)
        account = summary["new_rule"][name]
        values = [D(x) for x in account["blocks"]]
        blocks = "ABCD" if span == "full" else "R"
        _require(8+sum(values) == D(row["cash"]) == D(account["cash"]) and
                 int(row["sales"]) == account["sales"] and row["missing"] == row["unresolved"] == "0"
                 and D(row["outstanding_debit"]) == 0, "New-rule closing totals disagree")
        for b, value in zip(blocks, values, strict=True):
            cells["47", feed, fee, b] = value
        if span == "restart":
            restarts += account["sales"]
    _require(not keys and restarts == 96 and "All 96 sales in these four variants" in data["Eleventh.md"],
             "Unverified new-rule restart count")
    return cells, rows


def _panel(cells):
    panels = {}
    for rule in ("0", *RULES):
        applicable = RULES if rule == "0" else (rule,)
        cases = [(r, f, fee) for r in applicable for f, fee in TERMS]
        panels[rule] = {}
        for mode, blocks in (("full", "ABCD"), ("restart", "R")):
            bars = []
            for b in blocks:
                nets = [cells[*key, b] for key in cases]
                bars.append(dict(total=len(nets), gain=sum(v > 0 for v in nets), loss=sum(v < 0 for v in nets),
                                 minimum=str(min(nets)), maximum=str(max(nets))))
            always = sum(all(cells[*key, b] > 0 for b in blocks) for key in cases)
            panels[rule][mode] = dict(always=always, bars=bars)
    return panels


def _check(model, html, data):
    cells, prior = _cells(data)
    panel = _panel(cells)
    _require(panel == data["Periods.json"] == model["periods"], "Displayed period counts or extremes disagree")
    for rule, spans in panel.items():
        for mode, part in spans.items():
            item = model["history"][rule][mode]
            _require(item["cases"] == part["bars"][0]["total"] and item["days"] == (487 if mode == "full" else 122),
                     "Incorrect period denominator")
    captions = "['Aug – Nov 2026']:['Aug – Nov 2025','Dec 2025 – Mar 2026','Apr – Jul 2026','Aug – Nov 2026']"
    _require(all(t in html for t in (captions, "Profits and losses by sale date. The account carries over",
             "Started again with $8 on August 1.", "const series=model.periods[ix][k]",
             "#shortcuts:not([hidden])", "get('shortcuts').hidden=i!==0", "latest?'47':'0'",
             "latest?'restart':'full'")) and "both the container and the button" in data["FirstPeriodCheck.md"],
             "Changed calendar labels or shortcut handling")
    differing = {r: sum(cells[r, f, c, "D"] != cells[r, f, c, "R"] for f,c in TERMS) for r in RULES}
    inherited = sum(D(row["outstanding_in"]) > 0 for key, row in prior.items() if key[-1] == "D")
    _require({k:v for k,v in differing.items() if v} == {"25": 4, "31": 4, "43": 4}
             and inherited == 4, "Continuing versus restart comparison changed")
    _require(model["history"]["0"]["restart"]["counts"]["no_best"] ==
             data["Eleventh.json"]["stats"]["0"]["restart"]["counts"]["no_best"] == 0,
             "Removal check is not supported for the restart")
    issues = []
    if "For the latest four months" in model["steps"][4]["observation"]:
        issues.append("Step 5. Replace ‘For the latest four months’ with ‘In the August–November 2026 "
                      "restarts from $8’ so the removal check is tied to the correct accounts.")
    return dict(result="All 200 calendar records match 55 bars. Five of 40 gained in August–November "
                       "2026 in each view. Twelve paired nets differed. The newest rule matched in all four.",
                issues=issues, continuing_gains=[bar["gain"] for bar in panel["0"]["full"]["bars"]],
                restart_gains=panel["0"]["restart"]["always"], gained_all_four=panel["0"]["full"]["always"],
                different_final_nets={k:v for k,v in differing.items() if v}, prior_cases_entering_august_with_lot=inherited,
                limit="The 20 newest cells come from the sealed summary. Account totals corroborate them. "
                      "The earlier block file covers nine rules. Shortcut checks are static.")


def proof(model, html):
    if isinstance(html, bytes):
        html = html.decode("utf-8")
    _require(sha256(html.encode("utf-8")).hexdigest() == PAGE, "Unapproved roadmap")
    _require(json.JSONDecoder().raw_decode(html.split("const model=", 1)[1])[0] == model, "Model differs from page")
    return _check(model, html, _read())
