"""Read-only counters for the current scanner process. Never input to a vote."""
from __future__ import annotations

from collections import deque

from core.models import AGENTS, APPROVALS, VETOES
from core.voting_engine import tally

MAX_REVIEWS = 180
_FIELDS = ("reviews", "scans", "distinct_mints", "complete", "both_vetoes_passed",
           "approved", "top_yes", "smart_money", "volume_flow", "both_flow",
           "dev_check", "telegram", "roundtrips", "wallet_sized")


def _stamp(at):
    return type(at) in (float, int) and 0 < at < 100_000_000_000


def public_summary(value):
    """Allow only bounded, consistent counters. Omit an untrusted or partial summary."""
    if not isinstance(value, dict) or not all(
            type(value.get(field)) is int and 0 <= value[field] <= MAX_REVIEWS
            for field in _FIELDS):
        return None
    d = {k: value[k] for k in _FIELDS}
    n, completed = d["reviews"], d["complete"]
    if (not _stamp(value.get("start")) or not _stamp(value.get("end"))
            or value["start"] > value["end"]
            or not 1 <= d["scans"] <= n or not 1 <= d["distinct_mints"] <= n
            or n > d["scans"] * d["distinct_mints"]
            or not d["approved"] <= d["both_vetoes_passed"] <= completed <= n
            or d["both_flow"] > min(d["smart_money"], d["volume_flow"])
            or d["smart_money"] + d["volume_flow"] - d["both_flow"] > completed
            or any(d[k] > completed for k in _FIELDS[7:])
            or d["top_yes"] > len(AGENTS) or (not completed and d["top_yes"])
            or (d["approved"] and d["top_yes"] < APPROVALS)
            or (d["top_yes"] == len(AGENTS) and not d["approved"])
            or ((d["both_flow"] or d["both_vetoes_passed"]) and d["top_yes"] < 2)):
        return None
    # Previous scanner versions did not record this intersection. Never
    # infer it by multiplying or taking the smaller of independent totals.
    if "both_flow_clear" in value:
        common = value["both_flow_clear"]
        if (type(common) is not int or not 0 <= common <= min(d["both_flow"], d["both_vetoes_passed"])
                or d["both_flow"] + d["both_vetoes_passed"] - common > completed
                or common and d["top_yes"] < 4 or not common and d["top_yes"] == len(AGENTS)):
            return None
        d["both_flow_clear"] = common
    return dict(d, start=value["start"], end=value["end"])


class ReviewSummary:
    """Keep only identifiers and observed flags from the last 180 live reviews."""
    def __init__(self):
        self._rows = deque(maxlen=MAX_REVIEWS)

    def observe(self, scans):
        for row in scans:
            if not isinstance(row, dict):
                continue
            at, cycle, mint = row.get("at"), row.get("cycle"), row.get("mint")
            if (row.get("source") != "live" or row.get("roster") != "flip12-v1"
                    or not _stamp(at) or type(cycle) is not int or cycle <= 0
                    or not isinstance(mint, str) or not 0 < len(mint) <= 128):
                continue
            if self._rows and (cycle < self._rows[-1][0] or at < self._rows[-1][1]):
                continue
            if any(r[0] == cycle and r[2] == mint for r in self._rows):
                continue
            votes = row.get("votes")
            d = tally(votes if isinstance(votes, (list, tuple)) else ())
            reference = (row.get("reference_only") is True or any(
                v["agent"] == "POSITION_SIZER" and "No verified wallet session" in v["reason"]
                for v in d.votes))
            valid = (row.get("faults") in ([], ()) and not d.faults
                     and not (reference and any(v["vote"] == "YES" and v["agent"] in
                              ("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER") for v in d.votes))
                     and type(row.get("yes")) is int and row["yes"] == d.yes
                     and row.get("vetoes") in (d.vetoes, list(d.vetoes))
                     and row.get("approved") is d.approved)
            yes = {b["agent"] for b in d.votes if b["vote"] == "YES"} if valid else set()
            self._rows.append((cycle, at, mint, yes, valid, valid and d.approved,
                               valid and row.get("quote_coverage") is True,
                               "POSITION_SIZER" in yes and not reference and row.get("reference_only") is False))
        if not self._rows:
            return None
        rows = self._rows
        votes = [r[3] for r in rows]
        def agree(*names):
            return sum(set(names) <= ballot for ballot in votes)
        return public_summary(dict(
            reviews=len(rows), scans=len({r[0] for r in rows}), distinct_mints=len({r[2] for r in rows}),
            start=rows[0][1], end=rows[-1][1], complete=sum(r[4] for r in rows),
            both_vetoes_passed=agree(*VETOES), approved=sum(r[5] for r in rows),
            top_yes=max(map(len, votes)), roundtrips=sum(r[6] for r in rows),
            wallet_sized=sum(r[7] for r in rows), smart_money=agree("WHALE_TRACKER"),
            volume_flow=agree("VOLUME_ANALYST"), both_flow=agree("WHALE_TRACKER", "VOLUME_ANALYST"),
            both_flow_clear=agree("WHALE_TRACKER", "VOLUME_ANALYST", *VETOES),
            dev_check=agree("DEV_WATCHER"), telegram=agree("TG_SCANNER")))
