"""Public source and anonymous projection only. No scanner or app imports."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

STEPS = Path(__file__).resolve().parents[3] / "steps"
ROWS_PIN = "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"
ATTEMPT_PIN = "9609f6ae2fc2baf140bbdf1b68aa4f4c6846e11fadd9c4f67c075adb0ab5f155"
ORIGINAL_ENTRY = "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"
PINS = {
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "core/voting_engine.py": "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "agents/risk.py": "71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "data/entry_quotes.py": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
}
ORDER = {
    "core/pipeline.py": [(495, "rug_issues(token, time.time()) or token.migration_verified is False"),
                         (497, "not recent_sale"), (499, 'book.get("halt_until")'), (501, "chart_blocks_entry"),
                         (503, "elif defer"), (528, "await enrich_quotes"), (632, "self._routes("),
                         (734, "self.engine.evaluate(")],
    "core/voting_engine.py": [(43, "a in VETOES"), (92, "asyncio.gather(*(self._cast")],
    "core/models.py": [(16, '{"RUG_GUARD", "MACRO_CHIEF"}'), (21, "MAX_SLIPPAGE_PCT = 1.0")],
    "agents/risk.py": [(56, "rug_issues("), (57, "not recent_sale"), (68, "ctx.halted"),
                       (70, "fresh(c.macro_at"), (73, "c.btc_change_pct >"), (77, "migration_problem("),
                       (79, "ctx.stale"), (81, "number(ctx.plan.amount"), (85, "route_risk(")],
    "agents/proof.py": [(105, "quote_problem("), (108, "c.impact_pct > MAX_SLIPPAGE_PCT"),
                        (110, "number(p.gas_usd"), (113, "quoted_costs("), (114, 'net < debit * Decimal(".95")')],
    "data/entry_quotes.py": [(486, "impact > MAX_SLIPPAGE_PCT"), (488, "exit quote skipped"),
                             (490, "reverse_impact = await _leg"), (495, "at <= back_at <= now"),
                             (501, "max(impact, reverse_impact)"), (502, 'quote_status="verified"')],
}


def pinned_rows():
    body = (STEPS / "window/Rows.json").read_bytes()
    assert sha256(body).hexdigest() == ROWS_PIN
    return json.loads(body)


def check(rows):
    assert rows == pinned_rows()
    attempt = (STEPS / "window/Attempt.json").read_bytes()
    assert sha256(attempt).hexdigest() == ATTEMPT_PIN
    underlying = json.loads(attempt)["underlying"]
    assert underlying[-1] == ORIGINAL_ENTRY and PINS["data/entry_quotes.py"] not in underlying
    assert all(PINS[x] in underlying for x in ("agents/risk.py", "agents/proof.py", "core/models.py", "core/pipeline.py"))
    for name, pin in PINS.items():
        data = (STEPS / "screen/strict" / name).read_bytes()
        assert sha256(data).hexdigest() == pin
        lines = data.decode("utf-8").splitlines()
        for n, text in ORDER[name]:
            assert text in lines[n-1], (name, n)
    assert len(rows) == 179 and all(r["i"] == i for i, r in enumerate(rows))
    assert all(r["macro"] is False and r["veto"] is True for r in rows)
    skip = [r for r in rows if r["quote_reason"] in ("safety", "no_sale")]
    reached = [r for r in rows if r["quote_reason"] not in ("safety", "no_sale")]
    assert len(skip) == 142 and all(not r["rug"] and not r["quote"] for r in skip)
    assert Counter(r["quote_reason"] for r in skip) == {"safety": 128, "no_sale": 14}
    assert Counter(r["macro_reason"] for r in skip) == {"route_safety":121, "migration":7, "route_no_sale":14}
    assert all(r["migration"] and r["rug"] for r in reached)
    assert Counter(r["quote_reason"] for r in reached) == {"verified":17, "impact":18, "bridge":1, "extra_asset":1}
    failed_buy = [r for r in reached if r["quote_reason"] != "verified"]
    assert all(r["side"] == "buy" and not r["quote"] for r in failed_buy)
    assert sum(r["exit_skipped"] for r in failed_buy) == 17
    assert sum(r["route_also"] and r["quote_reason"] == "impact" for r in failed_buy) == 1
    verified = [r for r in reached if r["quote_reason"] == "verified"]
    assert all(r["side"] == r["band"] == "unknown" and r["base"] == "SOL" and
               r["impact_kind"] == "none" and not r["exit_skipped"] for r in verified)
    assert Counter(r["macro_reason"] for r in verified) == {"route_impact":16, "cost":1}
    blocked = [r for r in verified if r["macro_reason"] == "route_impact"]
    assert all(not r["quote"] and r["back"] is None and r["amount"] is None for r in blocked)
    sizes = Counter(str(r["principal"]) for r in blocked)
    assert sizes == {"500000":7,"750000":2,"820000":7}
    only, = [r for r in rows if r["quote"]]
    assert only["i"] == 132 and only["macro_reason"] == "cost"
    assert (only["principal"], only["amount"], only["back"], only["threshold"]) == (500000,500000,482295,535000)
    return dict(rows=len(rows), source_pins=len(PINS), source_assertions=sum(map(len, ORDER.values())),
                prelookup=dict(safety=128, no_sale=14, total=len(skip)),
                macro_on_skips=dict(route_safety=121, migration=7, route_no_sale=14),
                rug_and_migration=len(reached), buy_issue_rows=len(failed_buy),
                explicit_exit_skipped=17, impact_labels=18, impact_with_route_issue=1,
                verified_labels=len(verified), verified_macro_impact=len(blocked),
                impact_by_intended_micro_usdc=dict(sorted(sizes.items())), verified_macro_cost=1,
                usable_index=only["i"], macro_yes=0, observed_verified_impact_sides=0,
                observed_verified_impact_bands=0, verified_impact_rejected_sale_minima_observed=0,
                entry_pins=dict(window=ORIGINAL_ENTRY, strict=PINS["data/entry_quotes.py"], match=False),
                order="Prechecks precede lookup. Rug and Macro vote concurrently after quote processing.",
                inference="The strict entry file differs from the original window pin. It stops an over-cap buy before resale. Only if the same path and label mapping applied would a completed pair above 1% imply resale impact. The observed side is unknown.",
                unknown="No retained per-leg impacts, alternate counts or blocked sale minima for the 16. The safety label combines rug issues and explicit migration failure.")


if __name__ == "__main__":
    print(json.dumps(check(pinned_rows()), sort_keys=True))
