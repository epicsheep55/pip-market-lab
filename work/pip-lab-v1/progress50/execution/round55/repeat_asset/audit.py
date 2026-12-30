"""Aggregate only. Evaluate same-row evidence before any market counting."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


PIN = "feb8caee3973f0c3de8a39298deabbee574b8afd88e72ff12deb47aae0813b97"


def _market(r):
    return r["asset"], r["pool"]


def _summary(rows):
    c = Counter(_market(r) for r in rows)
    return dict(rows=len(rows), markets=len(c), recurring_markets=sum(n > 1 for n in c.values()),
                repeat_visits=len(rows)-len(c))


def _preliminary(r):
    flags = ("confirmed", "covered", "same_mint", "same_pool", "dex", "source", "migration", "rug")
    return all(r[k] is True for k in flags) and r["migration_at"] is not None and (
        0 <= r["at"] - r["migration_at"] <= 90)


def _scope(rows):
    explicit = [r for r in rows if r["quote_reason"] == "impact" and r["impact_kind"] == "above"
                and r["band"] in ("1to2", "2to5") and r["side"] in ("buy", "sale")]
    marked = [r for r in rows if r["inferred"] == "route_impact" or r["macro_reason"] == "route_impact"]
    assert explicit == marked  # The independent pre-read hypothesis fails in this window.
    assert all(r["side"] == "unknown" and r["impact_kind"] == "none"
               for r in rows if r["quote_reason"] != "impact")
    buy = [r for r in explicit if r["side"] == "buy"]
    sale = [r for r in explicit if r["side"] == "sale"]
    assert all(r["exit_skipped"] is True and r["route_also"] is False for r in buy)
    assert all(r["exit_skipped"] is False and r["route_also"] is True for r in sale)
    # Count overlaps only. No quantities, direction or diagnoses cross row boundaries.
    common = set(map(_market, buy)) & set(map(_market, sale))
    same_size = [b["at"] < s["at"] for b in buy for s in sale
                 if _market(b) == _market(s) and b["principal"] == s["principal"]]
    return dict(**_summary(rows), labels=dict(Counter(r["quote_reason"] for r in rows)),
                impact=_summary(explicit), buy=_summary(buy), sale=_summary(sale),
                buy_exit_skipped=sum(r["exit_skipped"] for r in buy),
                sale_also_route_flag=sum(r["route_also"] for r in sale),
                impact_inferred_only=len(marked)-len(explicit),
                verified_label_missing_quote=sum(r["quote_reason"] == "verified" and
                                                 r["quote"] is False for r in rows),
                no_quote=sum(r["quote"] is False for r in rows),
                no_recorded_return=sum(r["back"] is None for r in rows),
                markets_with_both_sides_on_separate_visits=len(common),
                same_size_separate_visit_combinations=len(same_size),
                same_size_buy_precedes_sale=sum(same_size))


def check():
    here = Path(__file__).resolve().parent
    assert sha256((here / "Hypothesis.md").read_bytes()).hexdigest() == (
        "4df95fb2ef85243c84d48c4f91041eeee4afa637d840f66731ed0cb1f21f2240")
    raw = (here.parents[2] / "steps/grouping/Rows.json").read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("Changed research projection")
    rows = json.loads(raw, parse_float=Decimal)
    assert [r["i"] for r in rows] == list(range(60))
    assert all(a["at"] <= b["at"] for a, b in zip(rows, rows[1:]))
    assert all(type(r[k]) is int for r in rows for k in ("asset", "pool", "principal"))
    assert all(r["quote"] is False and r["amount"] is None and r["back"] is None for r in rows)
    exact = [r for r in rows if r["principal"] == 500000]
    eligible = [r for r in exact if _preliminary(r)]
    a, b, c = map(_scope, (rows, exact, eligible))
    assert [(s["rows"], s["markets"], s["recurring_markets"], s["repeat_visits"]) for s in (a,b,c)] == [
        (60, 21, 9, 39), (19, 6, 4, 13), (3, 2, 1, 1)]
    assert a["labels"] == dict(safety=48, no_sale=4, impact=8)
    assert b["labels"] == dict(safety=15, no_sale=1, impact=3)
    assert c["labels"] == {"impact": 3} and c["buy_exit_skipped"] == 3
    assert a["buy"]["rows"] == 6 and a["sale"]["rows"] == a["sale_also_route_flag"] == 2
    assert a["markets_with_both_sides_on_separate_visits"] == 2
    assert a["same_size_separate_visit_combinations"] == 1 and not a["same_size_buy_precedes_sale"]
    assert [r["principal"] for r in rows if r["side"] == "sale"] in ([750000,820000], [820000,750000])
    assert not b["sale"]["rows"] and not c["sale"]["rows"]
    return dict(all_rows=a, exact=b, preliminary=c, same_row_price_pairs=0,
                hypothesis_supported=False,
                limitation="A side label records a refusal, not an exact impact or a price. Both sale labels also carry a route flag.")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
