"""Read-only paper evidence. Only status() may feed the published counters."""
import hashlib
import json
from pathlib import Path
import re

from calculator import chronology
from common import digest, example_row
from controls import identity
from fees import proof
from months import calendar_report
from outliers import marks
from progress_bars import gates
from regimes import versions
from status import ledger
import sample

ROOT = Path(__file__).resolve().parents[2]
REVIEWED = {
    "steps/Next.json": "302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b",
    "steps/Eligibility.md": "68b2ec99ca799f6d9775de40f7e8d18b9c6c9cb64deba23bf52be495f68e5963",
    "evidence/round23/Review.md": "52a11b11baae628dcd5ad1b26f423d35e0040626176e90779e1741e4cce93cac",
    "evidence/round23/check.py": "7fdc2b724b9352c060cb9724f3009452ca27dbcab1687e6009fc37a065f884e5",
}
FIELDS = set(example_row())
CASE = {"rule", "rows", "history", "receipts", "as_of", "reviews",
        "market", "candidate_rule", "challenges"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reviewed():
    records = {}
    for name, expected in REVIEWED.items():
        raw = (ROOT / name).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == expected, "Review required for " + name)
        if name == "steps/Next.json":
            records = json.loads(raw)["steps"]
    return records


def result(steps, record, market, candidate, challenges, synthetic):
    facts = dict(market=market, rule=candidate, challenges=challenges,
                 completed=record["completed"], open=record["open"],
                 audited=all(m["reviewed"] for m in record["marks"] if m["reached"]))
    return dict(steps=gates.evaluate(steps, facts), record=record, synthetic=synthetic,
                verified_trades=0 if synthetic else record["completed"],
                owner_decision="Reserved for the owner", live_authority=False)


def status():
    """No caller-supplied flags, trades or filenames. Force a review for changed inputs."""
    steps = reviewed()
    record = dict(ledger.summarize([]), marks=marks.report([], []), calendar=None,
                  cash_unit="millionths of a simulated dollar", started=False)
    observed, additional = sample.inspect(ROOT)
    market = [True, observed["confirmed"], False, False]
    report = result(steps, record, market, [False]*4, [False]*4, False)
    report.update(reviewed={**REVIEWED, **additional}, sample=observed,
                  evidence=("Market requirement and one dated example" if market[1]
                            else "Market requirement only"))
    return report


def exercise(case):
    """Evaluate invented records only. Structural checks cannot authenticate a source."""
    require(type(case) is dict and set(case) == CASE, "Unexpected case fields")
    rows, rule, history = case["rows"], case["rule"], case["history"]
    require(type(rows) is list and type(history) is list and type(case["reviews"]) is list
            and type(case["receipts"]) is dict, "Malformed test record")
    versions.validate(rule, rows, history)
    prior = [r for run in history for r in run["rows"]]
    identity.validate(rows, prior)
    refs = set()
    for row in rows:
        require(type(row) is dict and set(row) == FIELDS, "Unexpected row fields")
        chronology.validate(row, rule, case["as_of"])
        require(type(row["signal_ref"]) is str and re.fullmatch("[a-f0-9]{64}", row["signal_ref"]),
                "Missing signal evidence")
        if row["status"] == "missed":
            require(row["entry_ref"] is None and row["exit_ref"] is None, "Missed case has a price")
        if row["status"] != "closed":
            require(type(row["reason"]) is str and row["reason"].strip(), "Reason missing")
        else:
            require(row["reason"] is None, "Ambiguous closure")
        proof.validate(row, case["receipts"])
        refs.update(row[k] for k in ("costs_ref", "review_ref") if row[k] is not None)
    require(refs == set(case["receipts"]), "Unexpected unassigned receipts")
    record = ledger.summarize(rows)
    record["calendar"] = calendar_report.report(rows, rule, case["as_of"])
    record["marks"] = marks.report(rows, case["reviews"])
    record["cash_unit"] = "millionths of a simulated dollar"
    record["started"] = True
    for k, label in (("completed", "closed"), ("open", "open"), ("missed", "missed")):
        require(record[k] == record["calendar"][label], "Calendar and ledger disagree")
    report = result(reviewed(), record, case["market"], case["candidate_rule"],
                    case["challenges"], True)
    report["steps"][3]["measure"] = "synthetic closures"
    if any(case["challenges"]):
        require(report["steps"][3]["state"] == "complete" and record["cash"] > 8000000,
                "Challenge claim unsupported by this count or cash")
    if case["challenges"][2]:
        # A necessary consistency check only. The independent challenge remains required.
        surplus = record["cash"] - 8000000
        require(all(r["after"]-r["before"] < surplus for r in rows if r["status"] == "closed"),
                "A single reported gain equals or exceeds the entire surplus")
    if case["challenges"][3]:
        require(sum(r["after"] > r["before"] for r in rows if r["status"] == "closed") >= 2,
                "A single positive sale cannot survive removal of its coin")
    report["rule_hash"] = rule["hash"]
    report["archived"] = [run["digest"] for run in history]
    report["test_record"] = digest(case)
    return report


def rollback(case, failed_index):
    """A reviewed failed challenge withdraws qualification. Preserve failed evidence."""
    before = exercise(case)
    require(type(failed_index) is int and 1 <= failed_index <= 4
            and before["steps"][3]["state"] == "complete"
            and not case["challenges"][failed_index-1], "No completed test with that failure")
    after = exercise(dict(case, candidate_rule=[False]*4, challenges=[False]*4))
    after["withdrawn"] = dict(failed_challenge=failed_index, prior_steps=before["steps"],
                              original_record=before["test_record"])
    return after
