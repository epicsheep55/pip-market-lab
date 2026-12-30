"""Read-only PIP-402 audit. Use Python 3.12 -B -I -S with assertions enabled."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
API = runpy.run_path(str(HERE / "provenance.py"))
fixture, compare, history = (API[k] for k in ("fixture", "compare", "assess_archived"))


def _check(out, expected=False):
    assert out["fictional_match"] is expected and bool(out["reasons"]) is not expected
    assert out["trusted"] is out["live_authority"] is False
    assert out["verified_trades"] == out["official_credit"] == 0
    return set(out["reasons"])


def _worker(name):
    check = runpy.run_path(str(HERE / name / "audit.py"))["check"]
    if name in {"setup_cost", "cash_cap", "quote_guard"}:
        return check()
    counts = Counter()

    def counted(p):
        out = compare(p)
        counts["controls" if out["fictional_match"] else "held"] += 1
        return out

    answer = check(fixture, counted)
    assert counts.total() == next(answer[k] for k in ("checks", "tests", "total", "cases") if k in answer)
    return dict(counts), answer


def _challenges(i, r, alias):
    """Probe the exact archived winner without copying a ticker into the report."""
    held = []
    original = fixture()
    _check(compare(original), True)
    def test(name, p, extra=()):
        flags = _check(history(i, p))
        assert {"historical_only", "no_first_party_binding", "no_asof_risk", "currency_mismatch",
                "different_numeric_principal", "venue_mismatch", "no_pool"} <= flags
        assert set(extra) <= flags, name
        held.append(name)

    test("entire_fictional_packet", original, ["different_decision"])
    for name, values in (("shared_ticker", dict(ticker=r.ticker)), ("same_price", dict(price=r.price)),
                         ("listed_alias", dict(ticker=alias, price=r.price))):
        p = fixture()
        for part in ("signal", "market"):
            p[part].update(values)
        _check(compare(p), True)  # Cosmetic labels cannot add or erase synthetic identity.
        test(name, p)
    for field, value, reason in (("venue", r.venue, "venue"), ("network", "alien", "network"),
                                 ("mint", 45, "mint"), ("pool", 46, "pool"), ("quote", r.quote, "quote_currency"),
                                 ("source_ref", "another-receipt", "source_binding")):
        p = fixture()
        for part in p.values():
            if field in part:
                part[field] = value
        test("coherent_" + field, p, ["candidate_" + reason])
    for name, delay in (("backdated_ticker", 0), ("knowledge_after_decision", 1)):
        p = fixture()
        delta = r.decision_ms - p["signal"]["decision_ms"]
        for section in p.values():
            for key, val in section.items():
                if key.endswith("_ms") and type(val) is int:
                    section[key] = val + delta
        p["signal"]["ticker"] = p["market"]["ticker"] = r.ticker
        p["signal"]["known_ms"] += delay
        assert "different_decision" not in _check(history(i, p))
        assert API["_chronology"](p) is (delay == 0)
        test(name, p, ["candidate_time_binding"])
    p = fixture()
    p["sale"]["input_raw"] = p["buy"]["output_raw"]
    test("sell_expected_instead_of_minimum", p, ["candidate_raw_amount"])
    p = fixture()
    p["risk"]["veto"] = True
    test("positive_votes_plus_veto", p, ["candidate_risk_coverage"])
    p = fixture()
    p["risk"]["recorded_ms"] += 1
    test("late_risk", p, ["candidate_time_binding", "candidate_clock_order"])
    for leg in ("buy", "sale"):
        p = fixture()
        p[leg]["expires_ms"] = p["risk"]["review_ms"]
        test("expired_" + leg, p, ["candidate_time_binding", "candidate_clock_order"])
    p = fixture()
    p["sale"]["requested_ms"] += 1
    test("pair_1ms_over", p, ["candidate_time_binding", "candidate_clock_order"])
    return held


def verify():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    source, winner, witness = map(_worker, ("setup_cost", "cash_cap", "quote_guard"))
    workers = {k: _worker(k) for k in ("fee_room", "lot_floor", "exact_units", "repeat_asset",
                                        "stop_gap", "critic")}
    invocations = {k: v[0] for k, v in workers.items()}
    assert sum(v["held"] for v in invocations.values()) == 671
    assert sum(v["controls"] for v in invocations.values()) == 26
    records = API["_ledger"]()
    nominations = {r.ticker for r in records if r.ticker}
    bought = {r.ticker for r in records if r.sale_number}
    assert len(nominations) == 7 and len(bought) == 6
    alias, = nominations - bought
    archived = {}
    for feed in source["sources"]:
        venue = feed["venue"]
        rows = [(n, r) for n, r in enumerate(records, 1) if r.venue == venue.lower()]
        tally = Counter(r.status for _, r in rows)
        reasons, purchased = Counter(), []
        for n, r in rows:
            flags = _check(history(n))
            if not r.ticker:
                assert flags == {"blank_review"}
                continue
            assert r.quote == feed["quote"] == "USDT"
            assert {"venue_mismatch", "currency_mismatch", "no_network", "no_mint_program", "no_pool",
                    "no_first_party_binding", "no_asof_risk", "no_raw_lot_pair", "no_candidate_receipt"} <= flags
            if r.sale_number:
                assert "different_numeric_principal" in flags
                purchased.append(r)
            else:
                assert "no_modeled_purchase" in flags
            reasons.update(flags)
        assert len(purchased) == feed["modeled_sales"] == tally["bought"]
        archived[venue] = dict(reviews=len(rows), nominations=len(rows)-tally["blank"], status=dict(tally),
                               holds=dict(reasons), comparable=0, quote=feed["quote"], detail=feed["limitation"],
                               unpurchased_alias_nominations=sum(r.ticker == alias for n, r in rows))
    assert sum(q["reviews"] for q in archived.values()) == 9744
    assert sum(q["nominations"] for q in archived.values()) == 3144
    assert sum(q["unpurchased_alias_nominations"] for q in archived.values()) == 704
    highest = max(r.net for r in records if r.sale_number)
    (idx, best), = [(n, r) for n, r in enumerate(records, 1) if r.net == highest]
    assert idx == 247 and best.sale_number == winner["winner_ordinal"] == 22
    assert best.net == Decimal(winner["net"]) and best.principal == Decimal("0.6160308")
    attacks = _challenges(idx, best, alias)
    for n in (True, False, 1.0, 0, -1, "247", 9745, None):
        assert _check(history(n, fixture())) == {"unknown_review"}
    for broken in (None, True, 42, [], {}, {"signal": None}, fixture() | {"risk": None},
                   fixture() | {"promote": True}, fixture() | {"signal": {"ticker": "SAME"}}):
        _check(compare(broken))
        _check(history(idx, broken))
    m = fixture()
    form = workers["critic"][1]["archive"]
    assert form["model_rows"] == sum(q["status"]["bought"] for q in archived.values()) == 678
    assert witness["official_credit"] == 0 and witness["simulations_run"] == 0
    script_digest = sha256()
    for f in sorted([HERE / "provenance.py", HERE / "recheck.py", *HERE.glob("*/audit.py")]):
        script_digest.update(f.relative_to(HERE).as_posix().encode() + b"\0" + sha256(f.read_bytes()).digest())
    return dict(task="PIP-402", code_sha256=script_digest.hexdigest(), sources=archived,
                strongest=dict(review_ordinal=idx, sale_ordinal=best.sale_number, principal_usdt=str(best.principal),
                               net_usdt=str(best.net), debit_usdt=winner["debit"], credit_usdt=winner["credit"],
                               held_probes=attacks), independent=form,
                example=dict(witness=witness["archived_task"], principal_micro_usdc=m["buy"]["input_raw"],
                             token_units=m["sale"]["input_raw"], minimum_micro_usdc=m["sale"]["minimum_raw"],
                             **compare(m)), probe_invocations=invocations,
                static_owners=["cash_cap", "setup_cost", "quote_guard"], lead="execution",
                comparable_archived_records=0, new_simulations=0, verified_trades=0, official_credit=0,
                trusted=False, live_authority=False)


def render():
    return (json.dumps(verify(), sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


if __name__ == "__main__":
    actual = render()
    if actual != (HERE / "Results.json").read_bytes():
        raise SystemExit("Report mismatch")
    print("PIP-402 verified. 3144 historical nominations held, 1 fictional profile, 0 trades.")
