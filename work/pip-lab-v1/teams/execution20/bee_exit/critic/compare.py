"""Translate the archived independent calculation to the lead's public schema."""
import argparse
from collections import Counter
from datetime import datetime
from fractions import Fraction
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent / "Results.json"
OURS = HERE / "Independent.json"
PLAN = HERE.parent / "Plan.md"
LENSES = {"primary":"continuous", "secondary":"observed_only"}
RULES = {"plus_1":"fixed_1", "plus_2":"fixed_2", "plus_5":"fixed_5", "trail_1":"trail_1"}
STATES = {"censored_gap":"history_gap", "next_hour_mark":"next_mark", "continued_bot":"continued"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("Duplicate key in report")
    return d


def dollars(cents):
    amount = Fraction(cents)
    absolute = int(abs(amount) + Fraction(1, 2))
    return ("-" if amount < 0 else "") + f"{absolute//100}.{absolute%100:02d}"


def hour(utc):
    return int((datetime.fromisoformat(utc) - datetime.fromisoformat("2026-09-25T17:00Z"))
               .total_seconds() / 3600) if utc is not None else None


def summarize(entries):
    if any(row["comparison"] is None for _, row in entries):
        return None
    decisions = sum(row["status"] == "next_hour_mark" for _, row in entries)
    value = sum(row["endpoint_cents"] for _, row in entries)
    initial = sum(source["principal_cents"] for source, _ in entries)
    costs = {}
    for fee, key in (("zero","optimistic_gain_cents"), ("full","full_bill_gain_cents"),
                     ("uniform","linear_bill_gain_cents")):
        gain = sum(Fraction(row["comparison"][key]) for _,row in entries)
        charge = value - initial - gain
        costs[fee] = dict(bill=dollars(charge), bill_cents_exact=str(charge),
                          balance=dollars(initial+gain), change=dollars(gain),
                          change_cents_exact=str(gain), positive=gain > 0,
                          change_extra_1=dollars(gain-100*decisions),
                          change_extra_5=dollars(gain-500*decisions))
    out = dict(decisions=decisions, mark_cents=value, opening_cents=initial, costs=costs)
    if len(entries) == 1:
        source, result = entries[0]
        out["change_vs_continuing"] = dollars(result["comparison"]["versus_end_cents"])
        out["uniform_vs_continuing"] = dollars(
            initial + Fraction(result["comparison"]["linear_bill_gain_cents"])
            - source["final_cents"] + Fraction(source["full_ai_cents"]))
    return out


def path(source, row, total_missing):
    state = STATES[row["status"]]
    is_trigger = state == "next_mark"
    following = row["endpoint_utc"] if is_trigger else None
    high = row["peak_at_trigger_cents"]
    missing = row["prior_missing_hours"]
    extra = {}
    if state == "history_gap":
        high = source["initial_continuous_peak"]["cents"]
        missing = 1  # count the first missing hour where tracking stopped
        extra["first_missing_hour"] = hour(row["censored_utc"])
    if state == "continued":
        high = source["peak"]["cents"]
        missing = total_missing  # no trigger, the lead counts through the last observation
    return dict(state=state, trigger_utc=row["trigger_utc"], trigger_hour=hour(row["trigger_utc"]),
                trigger_cents=row["trigger_cents"], next_utc=following, next_hour=hour(following),
                mark_cents=row["endpoint_cents"], high_cents=high, missing_before=missing,
                summary=summarize([(source,row)]), **extra)


def convert(ours):
    sources = ours["accounts"]
    accounts = {}
    for name, source in sources.items():
        starting = source["principal_cents"]
        bill = Fraction(source["full_ai_cents"])
        accounts[name.lower()] = dict(
            initial_cents=starting, first_cents=source["first_cents"], last_cents=source["final_cents"],
            first_peak=source["peak"]["utc"], peak_cents=source["peak"]["cents"],
            continued_less_full_bill_gain=dollars(source["final_cents"]-starting-bill),
            peak_less_full_bill_gain=dollars(source["peak"]["cents"]-starting-bill))
    paths = {}
    for lens, alias in LENSES.items():
        paths[alias] = {}
        for rule, label in RULES.items():
            rows = {name.lower(): (source,source["rules"][rule][lens]) for name,source in sources.items()}
            paths[alias][label] = dict(
                accounts={name:path(source,row,ours["total_missing_hours"]) for name,(source,row) in rows.items()},
                independent_sleeves=summarize([entry for name,entry in rows.items() if name != "total"]))
    return dict(accounts=accounts, paths=paths, plan_sha256=digest(PLAN),
                source_sha256=ours["digests"]["beebots-30-days-hourly.csv"],
                scheduled=ours["scheduled_hours"], observed=ours["observations"],
                start="2026-09-25T17:00Z", end="2026-10-25T17:00Z",
                gaps=[dict(first=g["following"], last=g["previous"], missing=g["missing_hours"])
                      for g in ours["gaps"]])


def unpack(data, stem=""):
    if isinstance(data, (list,dict)):
        items = data.items() if isinstance(data,dict) else enumerate(data)
        for k,v in items:
            yield from unpack(v, stem + "." + str(k) if stem else str(k))
    else:
        yield stem, data


def crosscheck():
    lead = json.loads(LEAD.read_bytes(), object_pairs_hook=unique)
    ours = json.loads(OURS.read_bytes(), object_pairs_hook=unique)
    lead.pop("scope")  # narrative scope, no numerical counterpart
    observed = dict(unpack(lead))
    expected = dict(unpack(convert(ours)))
    discrepancies = {}
    counts = Counter()
    for field in sorted(set(observed) | set(expected)):
        a = observed.get(field, "[absent]")
        b = expected.get(field, "[absent]")
        counts[".".join(field.split(".")[:2]) if field.startswith("paths.") else "coverage_and_accounts"] += 1
        if a != b or type(a) is not type(b):
            discrepancies[field] = dict(lead=a, independent=b)
    return dict(checked=sum(counts.values()), by_group=counts, mismatches=discrepancies,
                rule_account_pairs=16, lenses=2, hashes={p.name:digest(p) for p in (LEAD,OURS,PLAN,Path(__file__))})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record",type=int)
    parser.add_argument("--verify",type=int)
    args = parser.parse_args()
    result = crosscheck()
    serialized = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.record is not None:
        with (HERE / f"Match-{args.record}.json").open("x", encoding="utf-8", newline="\n") as out:
            out.write(serialized)
    if args.verify is not None:
        if (HERE / f"Match-{args.verify}.json").read_text(encoding="utf-8") != serialized:
            raise SystemExit("Archived receipt does not match")
    print(result["checked"], "fields checked,", len(result["mismatches"]), "disagreements")
    for label, mismatch in list(result["mismatches"].items())[:20]:
        print(label, mismatch)
    raise SystemExit(int(bool(result["mismatches"])))
