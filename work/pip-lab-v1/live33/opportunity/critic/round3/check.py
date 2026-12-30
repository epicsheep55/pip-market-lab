"""Reproduce the initial errors, then check the corrected count-only audit offline."""
import hashlib
import json
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARKER = "SYNTHETIC_UNLISTED_LABEL"
ORIGINAL = "6a15014ee27716eeae1553b8187d4d382fc38230fd060ebf38217ebecde6cf8f"
PROGRESS = dict(discovery="lookup", lookup="priced", pool="ranked", selection="inspected",
                inspection="reviewed", route="quote_reader_handoff",
                dispatch="entry_attempted", outcome="two_way_summary")


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Alias(str):
    """A noncanonical synthetic key with the hash and equality of an allowed label."""
    def __new__(cls, key):
        obj = super().__new__(cls, MARKER)
        obj.key = key
        return obj

    def __hash__(self):
        return hash(self.key)

    def __eq__(self, other):
        return self.key == other


def prefix(source, last="outcome", reason=None, count=1):
    rows = {}
    for stage, advance in PROGRESS.items():
        row = dict.fromkeys(source["FIELDS"][stage], 0)
        selected = reason if stage == last and reason else advance
        require(selected in row, (stage, selected))
        row[selected] = count
        rows[stage] = row
        if stage == last:
            return rows
    raise ValueError("missing terminal stage")


def alias_case(source):
    rows = prefix(source, "discovery", "held_or_reserved")
    row = rows["discovery"]
    row[Alias("held_or_reserved")] = row.pop("held_or_reserved")
    return rows


def reproduce():
    path = HERE / "Original.py"
    require(hashlib.sha256(path.read_bytes()).hexdigest() == ORIGINAL, "first snapshot changed")
    old = runpy.run_path(str(path))
    audit = old["audit"]
    require(MARKER in json.dumps(audit(1, alias_case(old), complete=True)), "original key behavior")
    require(audit(7, prefix(old, count=7), complete=True)["two_way_summaries"] == 7, "original cap")
    require(audit(1, prefix(old, "lookup", "source_mismatch"), complete=True)["demand"] == "none",
            "original mismatch ambiguity")


def check():
    reproduce()
    source = runpy.run_path(str(HERE.parents[1] / "funnel.py"))
    audit = source["audit"]
    passed = rejected = 0

    def bad(rows, n=1, complete=True):
        nonlocal rejected
        try:
            audit(n, rows, complete=complete)
        except ValueError as error:
            require(MARKER not in str(error), "untrusted error detail")
            rejected += 1
            return
        raise ValueError("invalid synthetic counts were accepted")

    def expect(rows, demand, observation, n=1, complete=True):
        nonlocal passed
        got = audit(n, rows, complete=complete)
        require((got["demand"], got["observation"]) == (demand, observation),
                (demand, observation, got["demand"], got["observation"]))
        require(got["provider_health"] == "unassessed" and got["trade_authority"] is False
                and got["fresh_sales"] == 0, "eligibility leakage")
        require(MARKER not in json.dumps(got) and got["stages"] == rows, "unexpected label")
        passed += 1
        return got

    bad(alias_case(source))
    bad({Alias("discovery"): prefix(source, "discovery")["discovery"]})
    bad(prefix(source, count=7), n=7)
    old_lookup = prefix(source, "lookup")
    old_lookup["lookup"] = dict(source_mismatch=1, missing_price=0, warming_only=0, priced=0, unattributed=0)
    bad(old_lookup)
    for value in [True, False, -1, 1.0, "1", MARKER]:
        bad({}, n=value)
        rows = prefix(source, "discovery")
        rows["discovery"]["lookup"] = value
        bad(rows)
    for invalid in [1, None, "True"]:
        bad({}, complete=invalid)
    bad({}, n=None)
    bad(prefix(source, "discovery"), n=None, complete=False)
    bad({"route": {}})
    bad({MARKER: {}})
    for stage, advance in PROGRESS.items():
        rows = prefix(source, stage)
        rows[stage][advance] += 1
        bad(rows)
        del rows[stage][advance]
        bad(rows)
        rows[stage][MARKER] = 1
        bad(rows)
    rows = prefix(source, "route")
    rows["route"].update(no_recent_sale=-1, quote_reader_handoff=2)
    bad(rows)
    rows = prefix(source, "selection", count=7)
    rows["selection"].update(inspected=6, outside_final_shortlist=1)
    expect(rows, "unknown", "unknown", n=7)
    expect(prefix(source, count=6), "required", "summary_present", n=6)
    expect({}, "unknown", "unknown", n=None, complete=False)
    expect(prefix(source, "discovery", count=0), "none", "not_requested", n=0)
    for stage in ("discovery", "lookup", "pool", "selection", "inspection"):
        expect(prefix(source, stage), "unknown", "unknown")
    for stage, reason in [
        ("discovery", "held_or_reserved"), ("lookup", "confirmed_ineligible_pool"),
        ("route", "no_recent_sale"), ("route", "safety_or_migration_false"),
        ("route", "chart_deferred"), ("route", "vote_ceiling_deferred")]:
        rows = prefix(source, stage, reason)
        expect(rows, "unknown", "unknown", complete=False)
        expect(rows, "none", "not_requested")
    for stage, reason in [
        ("lookup", "missing_price"), ("lookup", "identity_unverified"),
        ("pool", "stale_or_nonlive"), ("inspection", "expired_after_inspection"),
        ("route", "no_client_or_nonlive"), ("route", "indicative_route_unavailable"),
        ("route", "unattributed")]:
        expect(prefix(source, stage, reason), "unknown", "unknown")
    def totals(record):
        return tuple(record[k] for k in ("reader_handoffs", "candidates_with_entry_attempt", "two_way_summaries"))

    for stage, reason, demand, state, expected in [
        ("route", "indicative_route_unavailable", "unknown", "unknown", (None, None, None)),
        ("route", None, "required", "dispatch_unknown", (1, None, None)),
        ("dispatch", "unattributed", "required", "dispatch_unknown", (1, None, None)),
        ("dispatch", "quota_or_cooldown", "required", "skipped_locally", (1, 0, None)),
        ("dispatch", None, "required", "outcome_unknown", (1, 1, None)),
        ("outcome", "unattributed", "required", "outcome_unknown", (1, 1, None)),
        ("outcome", "invalid_or_stale_pair", "required", "no_usable_summary", (1, 1, 0)),
        ("outcome", "two_way_summary", "required", "summary_present", (1, 1, 1)),
    ]:
        result = expect(prefix(source, stage, reason), demand, state)
        require(totals(result) == expected, (stage, reason, totals(result)))
    for stage, state, expected in [("route", "dispatch_unknown", (None, None, None)),
                                   ("dispatch", "dispatch_unknown", (2, None, None)),
                                   ("outcome", "outcome_unknown", (2, 2, None))]:
        rows = prefix(source, stage, count=2)
        rows[stage].update({PROGRESS[stage]: 1, "unattributed": 1})
        result = expect(rows, "required", state, n=2)
        require(totals(result) == expected and result["stages"][stage][PROGRESS[stage]] == 1, stage)
    snapshots = json.loads((HERE.parents[1] / "Funnel.json").read_text(encoding="utf-8-sig"))["synthetic"]
    require(len(snapshots) >= 16, "incomplete released scenarios")
    for label, item in snapshots.items():
        rebuilt = audit(item["considered"], item["stages"], complete=item["inputs_complete"])
        require(rebuilt == item, label)
    for label, first_unknown in (("reader_exception", 0), ("dispatch_unattributed", 1),
                                 ("pair_unattributed", 2)):
        require(all(v is None for v in totals(snapshots[label])[first_unknown:]), label)
    return {"original_reproductions": 3, "invalid_rejected": rejected, "states_checked": passed,
            "release_scenarios": len(snapshots)}


if __name__ == "__main__":
    print(check())
