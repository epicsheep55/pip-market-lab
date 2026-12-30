"""Offline ballot diagnostics. No application imports, credentials, requests or order path."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
import json
from math import sqrt
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1]
BASE_DIGEST = "bcd9d8768d5fdee66c7cda12746e76dacfac03dc86c05e25925743393e351ba8"
VETO = frozenset({"RUG_GUARD", "MACRO_CHIEF"})
REQUIRED = VETO | {"DEV_WATCHER", "MIGRATION", "LIQUIDITY_WARDEN",
                   "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
HISTORY = frozenset({"TG_SCANNER", "X_SENTIMENT"})
FLOW = frozenset({"WHALE_TRACKER", "VOLUME_ANALYST"})
ROSTER = REQUIRED | HISTORY | FLOW


@dataclass(frozen=True)
class Row:
    token: str
    yes: frozenset[str | int]
    watch: bool
    passed: bool
    quote: bool


def parse(source):
    projected = re.fullmatch(r"replay-[1-9][0-9]?", source) is not None
    if source != "baseline" and not projected:
        raise ValueError("Specify baseline or replay-N")
    raw = (STUDY / (source + ".json")).read_bytes()
    digest = sha256(raw).hexdigest()
    if not projected and digest != BASE_DIGEST:
        raise ValueError("Expected the original frozen baseline")
    skipped = Counter()
    rows = []
    seen = set()
    for r in json.loads(raw)["rows"]:
        if projected:
            if not r["good"]:
                skipped["bad_rows"] += 1
                continue
            if "votes" not in r:
                skipped["unvoted_followup"] += 1
                continue
            votes, token, watch = r["votes"], r["token"], r["watch"]
            passed, both = r["approved"], r["both"]
        else:
            votes, token, watch = r["yes"], r["tag"], r["ref"]
            passed, both = r["passed"], r["guards"]
        yes = frozenset(votes)
        key = (token, r["cycle"])
        if (key in seen or not isinstance(votes, list) or len(yes) != len(votes)
                or not yes <= ROSTER or not re.fullmatch("[0-9a-f]{64}", token)
                or any(type(val) is not bool for val in (watch, passed, both, r["quoted"]))
                or both != (VETO <= yes)
                or (passed and (len(yes) < 10 or not REQUIRED <= yes or (watch and not projected)))):
            raise ValueError("Unexpected ballot, missing proof or duplicate observation")
        seen.add(key)
        rows.append(Row(token, yes, watch, passed, r["quoted"]))
    return rows, digest, dict(skipped), projected


def pair(rows, a, b):
    n = len(rows)
    na = sum(a in r.yes for r in rows)
    nb = sum(b in r.yes for r in rows)
    both = sum(a in r.yes and b in r.yes for r in rows)
    denominator = sqrt(na * (n - na) * nb * (n - nb))
    return {"left": a, "right": b, "n_left": na, "n_right": nb, "n_both": both,
            "phi": round((n * both - na * nb) / denominator, 6) if denominator else None}


def breadth(rows):
    rows = list(rows)
    return {"reviews": len(rows), "mints": len({r.token for r in rows})}


def supports(rows):
    base = [r for r in rows if r.passed]
    return {
        "all": breadth(rows),
        "guards": breadth(r for r in rows if VETO <= r.yes),
        "required": breadth(r for r in rows if REQUIRED <= r.yes),
        "required_and_10": breadth(r for r in rows if REQUIRED <= r.yes and len(r.yes) >= 10),
        "passed": breadth(base),
        # Remove credit only. The original denominator, two vetoes, eight required
        # YES votes, and every prerequisite for an actual pass remain in force.
        "passed_without_history_credit": breadth(r for r in base if len(r.yes - HISTORY) >= 10),
        "passed_without_flow_credit": breadth(r for r in base if len(r.yes - FLOW) >= 10),
        "passed_with_both_families": breadth(r for r in base if r.yes & HISTORY and r.yes & FLOW),
        "family_support": dict(sorted(Counter(
            f"history{len(r.yes & HISTORY)}_flow{len(r.yes & FLOW)}" for r in rows).items())),
        "yes_counts": {a: sum(a in r.yes for r in rows) for a in sorted(ROSTER)},
        "pairs": [pair(rows, a, b) for a, b in combinations(sorted(ROSTER), 2)]
    }


def run(source):
    rows, digest, skipped, projected = parse(source)
    eligible = rows if projected else [r for r in rows if not r.watch]
    first = {}
    for r in eligible:
        first.setdefault(r.token, r)
    groups = {
        "primary": eligible,
        "first_per_mint": list(first.values()),
        "both_vetoes_yes": [r for r in eligible if VETO <= r.yes],
        "quote_flag": [r for r in eligible if r.quote],
        "required_yes": [r for r in eligible if REQUIRED <= r.yes],
        "passed": [r for r in eligible if r.passed]
    }
    if not projected:
        groups["reference_only"] = [r for r in rows if r.watch]
    return {"source": source, "sha256": digest, "paper_projection": projected,
            "skipped": skipped, "total_voted": len(rows), "original_watch_rows": sum(r.watch for r in rows),
            "strata": {name: supports(group) for name, group in groups.items()}}


if __name__ == "__main__":
    source = sys.argv[1] if len(sys.argv) > 1 else "baseline"
    doc = run(source)
    target = HERE / (source + "-diagnostic.json")
    target.write_text(json.dumps(doc, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf8")
    print(target.name, {k: v for k, v in doc["strata"]["primary"].items()
                        if k not in {"pairs", "yes_counts", "family_support"}})
