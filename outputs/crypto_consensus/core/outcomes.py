"""Read one local decision journal and emit anonymous, descriptive JSON.

    python -B -m core.outcomes PATH [--since 2026-12-24T00:00:00Z] [--until UTC]

The interval is [since, until). Both endpoint clocks use the original decision
time. The first valid later log in [h, h + 60 s) supplies a price, never a fill.
Only the selected file is read. "Unseen" refers to earlier accepted checks in
that file. Tied times use file order. All-check windows may overlap or reuse
an endpoint. First-per-mint anchors are chosen before inspecting outcomes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
import re
from statistics import fmean, median

from agents.market import ENTRY_READY
from core.models import AGENTS, APPROVALS, MAX_AGE, MAX_SLIPPAGE_PCT, VETOES
from core.voting_engine import valid
from data.review_memory import _BRIDGE_IMPACT, _IMPACT, _UNSUPPORTED


MAX_BYTES = 32 * 1024 * 1024
MAX_LINES = 10_000
MAX_LINE = 64 * 1024
FLOW = {"WHALE_TRACKER", "VOLUME_ANALYST"}
FLAGS = ("quote_coverage", "volume_coverage", "migration_coverage", "dev_coverage")


def _number(n, low=0, high=253402300799):
    return type(n) in (int, float) and low <= n <= high


def _id(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable() and not value.isspace()


@dataclass(slots=True)
class _Check:
    at: float
    mint: str
    pair: str | None
    observed: float | None
    price: float | None
    yes: frozenset[str]
    faults: bool | None
    approved: bool
    full_votes: bool
    reference: bool | None
    quote: str
    flags: tuple[str, ...]
    conflict_at: float | None = None

    @property
    def risk_pass(self):
        return VETOES <= self.yes

    @property
    def complete(self):
        return (self.full_votes and self.faults is False and self.reference is False
                and "inconsistent_amount" not in self.flags)

    @property
    def valid_start(self):
        return self.price is not None and (self.conflict_at is None or self.conflict_at > self.at)


def _quote(row, evidence):
    if row.get("quote_coverage") is True:
        if evidence.get("quote_full") is False:
            return "conflicting_flags"
        impact = evidence.get("impact_pct")
        if not _number(impact, 0, 100):
            return "covered_unknown_impact"
        return "covered_over_cap" if impact > MAX_SLIPPAGE_PCT else "covered_within_cap"
    status = evidence.get("quote_status")
    if not isinstance(status, str) or not status:
        return "unknown"
    if status.startswith("Quote deferred"):
        return "deferred"
    if status.startswith("Quote skipped"):
        if "independent sale" in status:
            return "missing_sale"
        return "safety_skip" if "safety" in status else "other_skip"
    # A rejected unsigned preview never counts as a completed round trip.
    # Keep the indicated side separate from fully validated measurements.
    if status in ("entry unsupported or inconsistent route preview",
                  "exit unsupported or inconsistent route preview"):
        return "unverified_route_preview"
    estimate = re.fullmatch(r"Jupiter estimate · Impact ([0-9]{1,3}(?:\.[0-9]{1,38})?)% exceeds the "
                            + re.escape(f"{MAX_SLIPPAGE_PCT:g}% cap")
                            + r" on (entry · exit quote skipped|exit)", status)
    if estimate and MAX_SLIPPAGE_PCT < float(estimate[1]) <= 100:
        return "preview_exit_over_cap" if estimate[2] == "exit" else "preview_entry_over_cap"
    if status in ("entry preview outside the 3% market price limit",
                  "exit preview outside the 3% market price limit"):
        return "preview_entry_price" if status.startswith("entry ") else "preview_exit_price"
    if status in _UNSUPPORTED:
        return "unsupported_route"
    issue, _, detail = status.partition(" · ")
    if (issue in _UNSUPPORTED and (m := _BRIDGE_IMPACT.fullmatch(detail))
            and MAX_SLIPPAGE_PCT < float(m[1]) <= 100):
        return "unsupported_route_and_impact"
    if (m := _IMPACT.fullmatch(status)) and MAX_SLIPPAGE_PCT < float(m[1]) <= 100:
        return "entry_over_cap"
    return "other_unverified"


def _check(row, since):
    """Recount labels, including redacted exports. Never infer an empty fault list."""
    at, mint, votes = row.get("at"), row.get("mint"), row.get("votes")
    if not (_number(at) and _id(mint) and isinstance(votes, list) and len(votes) == len(AGENTS)):
        return None
    names = {}
    for v in votes:
        if (not isinstance(v, dict) or v.get("agent") not in AGENTS or v.get("agent") in names
                or v.get("vote") not in ("YES", "NO")):
            return None
        names[v["agent"]] = v
    full = all(valid(v, v["agent"]) for v in votes)
    if not full and any("confidence" in v for v in votes):
        # The redacted export omits every grade. Partial or invalid grades are inconsistent.
        return None
    yes = frozenset(v["agent"] for v in votes if v["vote"] == "YES")
    reference = row.get("reference_only")
    if reference is not None and type(reference) is not bool:
        return None
    reason = names["POSITION_SIZER"].get("reason")
    if isinstance(reason, str) and "No verified wallet session" in reason:
        reference = True
    if reference and yes & {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}:
        return None
    vetoes, faults, approved = row.get("vetoes"), row.get("faults"), row.get("approved")
    if (type(row.get("yes")) is not int or row["yes"] != len(yes)
            or not isinstance(vetoes, list) or not all(isinstance(v, str) for v in vetoes)
            or len(vetoes) != len(VETOES - yes) or set(vetoes) != VETOES - yes
            or type(approved) is not bool or (faults is not None and not isinstance(faults, list))):
        return None
    quorum = len(yes) >= APPROVALS and not vetoes
    if (approved and (not quorum or faults)) or (not approved and quorum and faults == []):
        return None
    evidence = row.get("evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    pair, observed, price = (evidence.get(k) for k in ("pair", "observed_at", "price"))
    if not (evidence.get("source") == "live" and evidence.get("mint") == mint
            and _id(pair) and row.get("pair", pair) == pair
            and _number(observed, since) and 0 <= at - observed <= MAX_AGE
            and _number(price, 1e-20, 1e20) and _number(row.get("price", price), 1e-20, 1e20)
            and row.get("price", price) == price):
        pair = observed = price = None
    flags = [k for k in FLAGS if row.get(k) is True]
    plan = row.get("plan")
    if isinstance(plan, dict) and "amount" in plan and "amount" in row:
        if not (_number(plan["amount"]) and _number(row["amount"]) and row["amount"] == plan["amount"]):
            flags.append("inconsistent_amount")
    trigger = row.get("sniper_trigger")
    if isinstance(trigger, str) and trigger:
        flags.append("trigger_recorded")
        if trigger == ENTRY_READY:
            flags.append("trigger_met")
    return _Check(at, mint, pair, observed, price, yes, None if faults is None else bool(faults),
                  approved, full, reference, _quote(row, evidence), tuple(flags))


def _conflicts(rows):
    """Remember when two prices for the exact same observation first disagreed."""
    first, conflicts = {}, {}
    for r in rows:
        if r.price is not None:
            key = r.mint, r.pair, r.observed
            if first.setdefault(key, r.price) != r.price:
                conflicts.setdefault(key, r.at)
    for r in rows:
        r.conflict_at = conflicts.get((r.mint, r.pair, r.observed))


def _moves(rows, horizon):
    """Linear after sorting. A discarded source time is too early for all later anchors."""
    marks = defaultdict(deque)
    for r in rows:
        if r.price is not None:
            marks[r.mint, r.pair].append(r)
    moves = {}
    for i, r in enumerate(rows):
        if not r.valid_start:
            continue
        start = r.at + horizon
        later = marks[r.mint, r.pair]
        while later and later[0].observed < start:
            later.popleft()
        # Freshness implies source <= log. Both are now bounded by the same window.
        # A contradiction visible before the window closes makes the first
        # endpoint unknown. Never replace it with a rebound or use a later log.
        if (later and later[0].at < start + 60
                and (later[0].conflict_at is None or later[0].conflict_at >= start + 60)):
            moves[i] = 100 * (later[0].price / r.price - 1)
    return moves


def _summary(rows):
    yes = Counter(a for r in rows for a in r.yes)
    flags = Counter(k for r in rows for k in r.flags)
    passes = [r for r in rows if r.risk_pass]
    missing = Counter(a for r in passes for a in AGENTS if a not in r.yes)
    return {
        "checks": len(rows), "mints": len({r.mint for r in rows}),
        "fresh_marks": sum(r.valid_start for r in rows),
        "complete_ballot_fields": sum(r.full_votes for r in rows),
        "inconsistent_amount": flags["inconsistent_amount"],
        "reference_only": sum(r.reference is True for r in rows),
        "reference_unknown": sum(r.reference is None for r in rows),
        "faults_unknown": sum(r.faults is None for r in rows),
        "faults_present": sum(r.faults is True for r in rows),
        "both_risks_pass": len(passes),
        "both_risks_no_faults": sum(r.faults is False for r in passes),
        "ten_or_more_yes": sum(len(r.yes) >= APPROVALS for r in rows),
        "recorded_approvals": sum(r.approved for r in rows),
        "full_fault_free_approvals": sum(r.approved and r.complete for r in passes),
        "yes_histogram": dict(sorted(Counter(str(len(r.yes)) for r in rows).items())),
        "yes_by_role": {a: yes[a] for a in AGENTS},
        "both_flow_votes": sum(FLOW <= r.yes for r in rows),
        "either_flow_vote": sum(bool(FLOW & r.yes) for r in rows),
        "no_votes_after_both_risks": dict(missing.most_common()),
        "coverage_counts": {k: flags[k] for k in (*FLAGS, "trigger_recorded", "trigger_met")},
        "quote_stages": dict(Counter(r.quote for r in rows)),
    }


def _coverage(rows, indices, values, seconds):
    matched = [i for i in indices if i in values]
    changes = [values[i] for i in matched]
    missing = sum(not rows[i].valid_start for i in indices)
    short = sum(rows[i].valid_start and i not in values and rows[i].at + seconds + 60 > rows[-1].at
                for i in indices)
    return {
        "anchors": len(indices), "matched": len(matched), "unknown": len(indices) - len(matched),
        "missing_start": missing, "unmatched_incomplete_window": short,
        "unmatched_full_window": len(indices) - len(matched) - missing - short,
        "matched_mints": len({rows[i].mint for i in matched}),
        "up": sum(x > 0 for x in changes), "down": sum(x < 0 for x in changes),
        "flat": sum(x == 0 for x in changes),
        "median_move_pct": round(median(changes), 6) if changes else None,
        "mean_move_pct": round(fmean(changes), 6) if changes else None,
    }


def _report(rows, prior, since, until, audit):
    rows.sort(key=lambda r: r.at)
    _conflicts(rows)
    first = {}
    for i, r in enumerate(rows):
        first.setdefault(r.mint, i)
    groups = {
        "all": range(len(rows)), "first_per_mint": list(first.values()),
        "both_risks": [i for i, r in enumerate(rows) if r.risk_pass],
        "both_risks_no_faults": [i for i, r in enumerate(rows) if r.risk_pass and r.faults is False],
        "near_miss_no_faults": [], "near_miss_unknown_faults": [], "near_miss_incomplete": [],
        "full_fault_free_approvals": [i for i, r in enumerate(rows) if r.approved and r.complete],
    }
    if since is not None:
        groups["first_unseen_in_file"] = [i for mint, i in first.items() if mint not in prior]
    for i in groups["both_risks"]:
        r = rows[i]
        if 7 <= len(r.yes) < APPROVALS and r.reference is not True:
            if r.complete:
                groups["near_miss_no_faults"].append(i)
            elif r.faults is None:
                groups["near_miss_unknown_faults"].append(i)
            elif not r.faults:
                groups["near_miss_incomplete"].append(i)
    horizons = {}
    for seconds in (300, 900):
        values = _moves(rows, seconds)
        horizons[f"{seconds // 60}m"] = {k: _coverage(rows, ix, values, seconds) for k, ix in groups.items()}
    return {
        "input": audit, "since": since, "until_exclusive": until,
        "first_at": rows[0].at if rows else None, "last_at": rows[-1].at if rows else None,
        "all": _summary(rows), "first_per_mint": _summary([rows[i] for i in first.values()]),
        "method": {"mark_max_age_s": MAX_AGE, "forward_window_s": 60,
                   "near_miss": "7–9 YES with both risk votes. Clean requires full ballots, no faults, reference_only false and no amount conflict.",
                   "matching": "First same-mint and pool log with both times in [decision+h, decision+h+60s). File order breaks ties.",
                   "full_window": "The last included check is at or beyond the window end. Observation may be intermittent.",
                   "limits": "One journal. Overlapping, selective price moves. No balance checks, executable quotes, costs or realized returns."},
        "mark_moves": horizons,
    }


def review(path, *, since=None, until=None):
    """Read one bounded prefix of a JSONL file. Optional bounds are Unix seconds."""
    if ((since is not None and not _number(since)) or (until is not None and not _number(until))
            or (since is not None and until is not None and since >= until)):
        raise ValueError("Invalid UTC interval")
    audit = dict(unavailable=False, limited=False, malformed=0, excluded=0, outside_interval=0)
    rows, prior = [], set()
    try:
        path = Path(path)
        if str(path).startswith(("//", "\\\\")) or not path.is_file():
            raise OSError
        with path.open("rb") as file:
            data = file.read(MAX_BYTES + 1)
    except (OSError, ValueError):
        audit["unavailable"] = True
        return _report(rows, prior, since, until, audit)
    if len(data) > MAX_BYTES:
        audit["limited"] = True
        data = data[:MAX_BYTES].rpartition(b"\n")[0]
    for n, line in enumerate(BytesIO(data)):
        if n >= MAX_LINES:
            audit["limited"] = True
            break
        try:
            item = json.loads(line) if len(line) <= MAX_LINE else None
        except (ValueError, RecursionError):
            item = None
        if not isinstance(item, dict):
            audit["malformed"] += 1
            continue
        if (item.get("source") != "live" or item.get("mode", "live") != "live"
                or item.get("event", "skip") not in ("skip", "buy", "approval")
                or item.get("roster") != "flip12-v1"):
            audit["excluded"] += 1
            continue
        row = _check(item, since or 0)
        if row is None:
            audit["malformed"] += 1
        elif since is not None and row.at < since:
            prior.add(row.mint)
            audit["outside_interval"] += 1
        elif until is not None and row.at >= until:
            audit["outside_interval"] += 1
        else:
            rows.append(row)
    return _report(rows, prior, since, until, audit)


def _utc(text):
    stamp = datetime.fromisoformat(text)
    if stamp.tzinfo != timezone.utc:
        raise ValueError("UTC offset required")
    return stamp.timestamp()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Expected a local journal and optional UTC bounds with a Z suffix.\n")


def main(argv=None):
    parser = _Parser(prog="python -m core.outcomes", description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--since", type=_utc)
    parser.add_argument("--until", type=_utc)
    args = parser.parse_args(argv)
    try:
        result = review(args.path, since=args.since, until=args.until)
    except ValueError:
        parser.error("Invalid UTC interval")
    print(json.dumps(result, allow_nan=False, separators=(",", ":")))
    return int(result["input"]["unavailable"])


if __name__ == "__main__":
    raise SystemExit(main())
