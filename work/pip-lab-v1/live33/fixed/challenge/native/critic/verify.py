"""Static-only native-size disproof. No staged source is imported or executed."""
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

FIXED = Path(__file__).resolve().parents[3]
STUDY = FIXED / "operator/study"
TRIAL = FIXED / "operator/trial02"


def pinned(path, digest):
    data = path.read_bytes()
    assert sha256(data).hexdigest().startswith(digest)
    return data


def expressions(path, pin, kind):
    tree = ast.parse(pinned(path, pin))
    return {ast.unparse(x) for x in ast.walk(tree) if isinstance(x, kind)}


def verify():
    seals = json.loads(pinned(STUDY / "Seals.json",
        "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"))
    register, records, detail = (
        json.loads(pinned(STUDY / "one" / name, seals[name]))
        for name in ("Research.json", "Observations.json", "Detail.json"))
    release = ast.parse(pinned(STUDY / "release.py", register["code"]))
    checks = {ast.unparse(x) for x in ast.walk(release) if type(x) is ast.Compare}
    assert {"REFERENCE['reference_only'] is True", "REFERENCE['funded'] is False",
            "REFERENCE['cash'] == REFERENCE['equity'] == 10.0",
            "self.plan == make_plan(self.c, REFERENCE)", "500000 <= self.raw <= 1000000",
            "decision.approved is False"} <= checks
    native = [ast.unparse(x) for x in ast.walk(release)
              if type(x) is ast.Name and x.id == "EIGHT" and type(x.ctx) is ast.Load]
    assert native == ["EIGHT", "EIGHT"]
    assert any(x.arg == "synthetic_sizing" and ast.unparse(x.value) == "EIGHT"
               for x in ast.walk(release) if type(x) is ast.keyword)
    assert any(x.arg == "target_8" and ast.unparse(x.value) == "amount(make_plan(token, EIGHT))"
               for x in ast.walk(release) if type(x) is ast.keyword)
    fixed, sizing = register["profile"], register["synthetic_sizing"]
    assert fixed["cash"] == fixed["equity"] == 10 and fixed["funded"] is False
    assert sizing["cash"] == 7.4 and sizing["capital"] == sizing["equity"] == 8
    assert sizing["funded"] is True and sizing["risk_mode"] == "balance_no_pause"
    for profile in (fixed, sizing):
        assert profile["reference_only"] is True
        assert all(profile[k] is False for k in ("armed", "authorized", "connected", "pending"))
    assert detail["authorization"] is False

    dispatch = FIXED / "routing/control/dispatcher.py"
    pin = register["pins"]["route"]
    assert "0.5 <= plan.amount <= float(MAX_ENTRY)" in expressions(dispatch, pin, ast.Compare)
    assert "request(client, 'GET', endpoint, ttl=8, auth=None, params=params)" in expressions(dispatch, pin, ast.Call)
    assert "_number(amount, 0.5, 1.0)" in expressions(TRIAL / "data/select_preview.py", "355f917fdd44b66b", ast.Call)
    assert "0 < plan.amount <= float(MAX_ENTRY)" in expressions(TRIAL / "data/entry_quotes.py", "08cef5231b4fbbde", ast.Compare)
    assert "Decimal(str(p.amount)) * 1000000 != c.entry_quote_raw" in expressions(
        TRIAL / "agents/proof.py", "74afc5072b27fc5f", ast.Compare)
    assert "QUOTE = 'https://api.jup.ag/swap/v2/order'" in expressions(
        TRIAL / "data/market_checks.py", "3112a83f42c7d31e", ast.Assign)
    assert "BUILD = 'https://api.jup.ag/swap/v2/build'" in expressions(
        TRIAL / "data/route_preview.py", "efb59ee8a97730fb", ast.Assign)
    assert "GAS_USD = 0.02" in expressions(TRIAL / "core/models.py", "b1bc5172e354d333", ast.Assign)
    assert "proceeds = (debit - gas) * factor ** 2 - gas" in expressions(
        TRIAL / "agents/trade.py", "c15791f391a7998c", ast.Assign)

    rows = [(e["position"], r) for e in records["cycles"] for r in e["rows"]]
    assert len(rows) == len(detail["details"]) == len(detail["diagnostics"]) == 36
    pairs, event_slots = Counter(), []
    for (p, row), diag, item in zip(rows, detail["diagnostics"], detail["details"], strict=True):
        assert (p, row["slot"]) == (diag["position"], diag["slot"]) == (item["position"], item["slot"])
        assert item["measures"] is None and type(diag["target_8"]) is int
        if row["attempt"] is None:
            assert item["dispatches"] == 0
            continue
        a = row["attempt"]
        assert item["dispatches"] == 1 and a["event"] == "entry_refused"
        assert type(a["amount"]) is int and row["amount"] == a["amount"] != diag["target_8"]
        pairs[a["amount"], diag["target_8"]] += 1
        event_slots.append((p, row["slot"]))
    assert pairs == {(500000, 400000): 2, (750000, 600000): 3}
    assert event_slots == [(x["position"], x["slot"]) for x in detail["requests"] if x["kind"] == "entry"]
    assert all(set(x) == {"position", "slot", "kind", "us", "ns"} for x in detail["requests"])
    assert all(x["kind"] in ("entry", "price") for x in detail["requests"])
    assert all(2*20000 > amount*5//100 for _, amount in pairs)
    return dict(projection_pinned=True, refused_fixed_entries=len(event_slots),
                target_comparison=[dict(fixed=a, native=b, cases=n, passes_size_floor=b >= 500000)
                                   for (a,b), n in sorted(pairs.items())],
                native_entry_observations=0, native_sale_observations=0, transferable_prices=0,
                local_minimum_micro_usdc=500000, provider_minimum_established=False,
                authority=False, external_requests=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
