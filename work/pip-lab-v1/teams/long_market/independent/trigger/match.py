"""Only run after the independent trigger score has been frozen."""
from activate import LOCAL, frozen_attempts, file_hash, save, table, checks
import json
from collections import Counter
from decimal import Decimal as D
import csv


def reconcile():
    checks()
    attempts, matched = frozen_attempts()
    lead = LOCAL.parent.parent / "trigger"
    hashes = json.loads((lead / "Receipt.json").read_text())["hashes"]
    assert all(file_hash(lead / name) == digest for name,digest in hashes.items())
    assert file_hash(LOCAL / "Frozen.json") == "c60d9a22b2f39fc10e84910012121cc0af0bb31879b000e6e0eac1886da64519"
    counts, gaps = Counter(), Counter()
    def check(raw, independent, source):
        assert set(raw) == set(independent)
        for field, expected in independent.items():
            value = raw[field]
            if expected is None:
                assert value == ""
            elif isinstance(expected, str):
                assert expected == value
            elif isinstance(expected, D):
                assert round(expected,2) == round(D(value),2)
                gaps[field] = max(gaps[field], abs(expected - D(value)))
            else:
                assert D(str(expected)) == D(value)
            counts[source] += 1
    keys = ("strategy", "cost", "signal")
    expected = {tuple(r[k] for k in keys) + (r["start"],):r for r in attempts}
    with (lead / "Signals.csv").open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = tuple(row[k] for k in keys) + (int(row["start"]),)
            record = expected.pop(key)
            base = matched[key[0], key[1], key[-1]]
            check(row, dict(**record, calendar_paid=int(base["full"]==20),
                            calendar_kept=base["capital_kept"]), "attempt_fields")
    assert not expected
    summaries = {tuple(r[k] for k in keys): r for r in table(attempts, matched)}
    with (lead / "Summary.csv").open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = tuple(row[k] for k in keys)
            r = summaries.pop(key)
            result = {k:r[k] for k in keys}
            result.update(starts=r["n"],activated=r["activated"], untriggered=r["n"] - r["activated"],
                          median_wait_if_triggered=r["median_wait"], all_paid=r["paid"]["triggered"],
                          floor_kept=r["floor"]["triggered"], capital_kept=r["capital"]["triggered"],
                          every_year=r["earned"], median_wait_if_capital_kept=r["median_kept"],
                          earliest_wait_if_capital_kept=r["earliest_kept"], latest_wait_if_capital_kept=r["latest_kept"])
            for label, metric in (("paid","paid"),("kept","capital")):
                result[label + "_both"] = r[metric]["both"]
                result[label + "_signal_only"] = len(r[metric]["only_trigger"])
                result[label + "_calendar_only"] = len(r[metric]["only_calendar"])
                result[label + "_neither"] = r[metric]["neither"]
            check(row, result, "summary_fields")
    assert not summaries
    return dict(attempts=len(attempts), activated=sum(r["wait"] is not None for r in attempts),
                no_signal=sum(r["wait"] is None for r in attempts),
                all_paid=sum(r["full"]==20 for r in attempts),
                capital_preserved=sum(r["capital_kept"] for r in attempts),
                every_year=sum(r["every_year"] for r in attempts), comparisons=dict(counts), mismatches=0,
                largest_absolute_dollar_gaps={k:float(v) for k,v in gaps.items()}, lead=hashes,
                independent={name:file_hash(LOCAL / name) for name in ("Lock.json", "Frozen.json", "match.py")})


if __name__ == "__main__":
    result = reconcile()
    print(json.dumps(result, indent=2))
    if (LOCAL / "Receipt.json").exists():
        old = json.loads((LOCAL / "Receipt.json").read_text())
        del old["time_utc"]
        assert old == result
    else:
        save("Receipt.json", result)
