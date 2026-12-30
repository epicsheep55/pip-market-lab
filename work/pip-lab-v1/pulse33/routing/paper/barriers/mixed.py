"""Differential tests of two independent metadata counters on invented inputs."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
SEEN = "2026-12-30T17:38:59.999999999Z"
ASOF = "2026-12-30T17:39:00+00:00"
REVISION = "2026-12-30T16:02:00Z"


def _rows():
    def make(i, label, tags):
        return dict(id=i, source=label, created_at="2026-12-30T16:00:00Z",
                    updated_at="2026-12-30T16:01:00Z", symbols=tags)
    old = make(1, "fiscal.ai", ["AAPL", "NVDA", "BRK.B"])
    newest = old | dict(updated_at=REVISION, symbols=["MSFT", "NYSE:ABC"])
    mention = make(2, "benzinga", ["GOOG", "MSFT", "SPY", "BRK.B"])
    review = make(3, "fiscal.ai", ["TEVA"])
    other = make(4, "benzinga", ["0001.HK"])
    aged = make(5, "benzinga", ["QNME"]) | dict(created_at="2026-12-29T17:38:59.999999999Z")
    valid = [newest, mention, old, review, other, aged, deepcopy(mention)]
    swapped = make(6, "benzinga", ["ONCY"])
    tie = make(7, "fiscal.ai", ["TSEM", "BRK.B"])
    bad = make(8, "benzinga", ["ESLT"])
    conflicts = [swapped, swapped | dict(source="fiscal.ai", updated_at=REVISION),
                 tie, tie | dict(symbols=["TSEM", "BRK-B"]), bad, bad | dict(source="Benzinga")]
    return valid, conflicts


def compare(records, *, seen, asof, more, status="ok"):
    own = run_path(str(HERE/"check.py"))
    lead = run_path(str(HERE.parent/"metadata.py"))
    opts = dict(seen=seen, asof=asof, more=more, status=status)
    before = deepcopy(records)
    a = own["audit"](records, **opts)
    b = lead["audit"](records, **opts)
    assert records == before
    mapped = dict(exact_repeats="repeats", conflict_ids="conflicts", invalid_ids="invalid_ids",
                  omitted="invalid_rows", older="old_ids", within_24h="active_ids",
                  expired_before_quote="expired_before_quote", unrelated="unrelated",
                  source_counts="records_by_source", superseded="superseded",
                  selectable="selectable", observed="observed")
    assert {k: a[v] for k,v in mapped.items()} == {k:b[k] for k in mapped}
    assert b["coverage"] == ("unavailable" if a["coverage"] == "unknown" else a["coverage"])
    assert b["mentions"] == {k:v["ids"] for k,v in a["tracking"].items()}
    assert sorted(a["other_tags"]) == b["review_only"]
    return a


def followup():
    """Separate artificial cases. Model the operator's stated age-first ordering."""
    own = run_path(str(HERE/"check.py"))
    opts = dict(seen=SEEN, asof=ASOF, more=False)
    tag = dict(id=1, source="benzinga", created_at="2026-12-30T16:00:00Z",
               updated_at="2026-12-30T16:01:00Z", symbols=["AAPL"])
    old = tag | dict(id=2, created_at="2026-12-28T16:00:00Z")
    other = tag | dict(id=3, symbols=["BRK.B"])
    both = old | dict(id=4, symbols=["BRK.B"])
    rows = [tag, old, other, both]
    roster_first = compare(rows, **opts)
    assert (roster_first["old_ids"], roster_first["unrelated"]) == (1, 2)
    # On this clean, unique-ID test only, remove old records before testing scope.
    floor = own["_ns"](ASOF) - own["DAY_NS"]
    recent = [r for r in rows if own["_ns"](r["created_at"]) >= floor]
    age_first = compare(recent, **opts)
    age_counts = dict(older=len(rows)-len(recent), unrelated=age_first["unrelated"])
    assert age_counts == dict(older=2, unrelated=1)
    for key in ("active_ids", "tracking", "primary_tag_count", "records_by_source",
                "observed", "selectable", "other_tags"):
        assert roster_first[key] == age_first[key]
    assert roster_first["active_ids"] == 1 and roster_first["selectable"] == ["AAPL"]

    roster = sorted(own["PRIMARY"])
    page = [tag | dict(id=n+1, symbols=[roster[n % len(roster)]]) for n in range(50)]
    under = compare(page[:49], **opts)
    assert under["coverage"] == "complete" and under["selectable"] == roster
    for more in (False, True):
        full = compare(page, **(opts | dict(more=more)))
        assert full["coverage"] == "partial" and full["active_ids"] == 50
        assert full["primary_tag_count"] == 50 and full["observed"] == roster
        assert not full["selectable"] and not full["no_observed_hit"]
    return dict(roster_first=dict(older=roster_first["old_ids"], unrelated=roster_first["unrelated"]),
                age_first=age_counts, same_selectable=roster_first["selectable"],
                full_page=dict(ids=full["active_ids"], tags=full["primary_tag_count"],
                               distinct_symbols=len(full["observed"]), selectable=len(full["selectable"])))


def check():
    valid, conflicts = _rows()
    opts = dict(seen=SEEN, asof=ASOF, more=False)
    clean = compare(valid, **opts)
    assert clean["selectable"] == ["GOOG", "MSFT"]
    assert clean["records_by_source"] == {"fiscal.ai":2, "benzinga":1}
    assert clean["repeats"] == clean["superseded"] == clean["unrelated"] == clean["expired_before_quote"] == 1
    assert clean["symbol_sources"]["MSFT"] == ["benzinga", "fiscal.ai"]
    assert clean["other_tags"] == {"TEVA":1, "SPY":1}
    assert clean["outside_tag_count"] == 2
    assert {"AAPL","NVDA","QNME"} <= set(clean["no_observed_hit"])
    dirty = compare(valid + conflicts, **opts)
    assert dirty["observed"] == clean["observed"] and dirty["selectable"] == []
    assert dirty["quarantined_ids"] == 3 and dirty["conflicts"] == 2 and dirty["invalid_ids"] == 1
    assert {"ONCY","TSEM","ESLT"} <= set(dirty["unresolved"])
    assert dirty["warnings"] == dict(changed_tags=1,publisher_conflict=1,changed_publication=0,revision_conflict=1)
    assert dirty == compare((valid+conflicts)[::-1], **opts)
    assert clean == compare(valid[::-1], **opts)
    for flag in (True, None, 0):
        partial = compare(valid, **(opts | dict(more=flag)))
        assert partial["observed"] == clean["observed"] and not partial["selectable"]
    at_limit = compare([valid[0]]*50, **opts)
    assert at_limit["repeats"] == 49 and at_limit["coverage"] == "partial"
    assert compare([], **opts)["coverage"] == "complete"
    assert compare(None, **opts)["coverage"] == "unknown"
    return dict(synthetic=True, comparisons=10, complete_selectable=clean["selectable"],
                disputed_observed=dirty["observed"], disputed_selectable=dirty["selectable"],
                quarantined_ids=dirty["quarantined_ids"], warnings=dirty["warnings"], followup=followup())


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
