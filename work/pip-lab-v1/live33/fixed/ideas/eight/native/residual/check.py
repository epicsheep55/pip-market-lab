"""Static source audit of the nominal tiers. Only stdlib and sealed source text."""
import ast
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[3]
M2 = "e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04"
M3 = "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"
SCOPE = "a9f5a056e2ff48192f5315661766d22cb2fb305047a532c2d5aae74710c8beff"


def check():
    if not __debug__:
        raise RuntimeError("Run without optimization")

    def read(path, pin):
        raw = (FIXED / path).read_bytes()
        if sha256(raw).hexdigest() != pin:
            raise ValueError("Changed source " + path)
        return json.loads(raw) if path.endswith(".json") else raw.decode("utf-8-sig")

    old = read("operator/trial02.json", M2)
    new = read("operator/trial03.json", M3)
    assert old.keys() == new.keys() and len(old) == 348
    changed = sorted(k for k in new if new[k] != old[k])
    assert changed == ["dashboard/web/app.js"]
    prior = read("ideas/scope/residual/Scope.json", SCOPE)
    release = "operator/study/release.py"
    outside, stage = {}, set()
    for path, digest in prior["source_sha256"].items():
        if path.startswith("operator/trial02/"):
            name = path.removeprefix("operator/trial02/")
            assert new[name] == old[name] == digest
            stage.add(name)
        elif path.endswith(".py"):
            outside[path] = read(path, digest)
    assert len(stage) == 17 and len(outside) == 5
    stage.update(n + ".py" for n in ("agents/strength core/limits core/portfolio data/review_memory "
                                    "data/volume_windows live/book live/watch live/admission data/select_preview").split())
    src = {}
    for name in sorted(stage):
        a = read("operator/trial02/" + name, old[name])
        b = read("operator/trial03/" + name, new[name])
        assert a == b
        src[name[:-3]] = b

    def has(source, line, fragment):
        assert fragment in source.splitlines()[line-1], (line, fragment)

    # Check each cut and derive inputs from the amount calculation, stopping before gas.
    trade = ast.parse(src["agents/trade"])
    fn, = [n for n in trade.body if isinstance(n, ast.FunctionDef) and n.name == "plan_and_limits"]
    attrs = sorted({n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)
                    and ast.unparse(n.value) == "c" and n.lineno <= 36})
    assert attrs == ["btc_change_pct", "liquidity_usd", "sol_change_pct", "volatility_pct", "whale_wallets"]
    rates = [Fraction(n.value.value) for n in sorted(ast.walk(fn), key=lambda n: getattr(n, "lineno", 0))
             if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "allocation"]
    assert rates == [Fraction(1,20), Fraction(3,40), Fraction(1,10)]
    # No later expense operation can feed back into the already bound nominal amount.
    writes = [(node.id, node.lineno) for node in ast.walk(fn) if isinstance(node, ast.Name)
              and isinstance(node.ctx, ast.Store) and node.id in {"debit", "amount"}]
    assert sorted(writes) == [("amount", 36), ("debit", 34)]
    assert {ast.unparse(n.func) for n in ast.walk(fn) if isinstance(n, ast.Call) and n.lineno <= 36} <= {
        "isinstance", "number", "book.get", "ValueError", "limits_for", "Decimal", "str", "max", "min",
        "max(Decimal(0), min(target, cap)).quantize", "float"}
    for file, line, fragment in (
        ("agents/common", 35, "type(x) in (int, float) and low <= x <= high"),
        ("agents/trade", 25, "number(c.btc_change_pct, -2, 100) and number(c.sol_change_pct, -3, 100)"),
        ("agents/trade", 26, "number(c.volatility_pct, 0, 12)"),
        ("agents/trade", 28, "if calm and number(c.liquidity_usd, 50000)"),
        ("agents/trade", 30, "if calm and number(c.liquidity_usd, 100000) and number(c.whale_wallets, 3)"),
        ("agents/trade", 32, "target = max(limits.min_entry, equity * Decimal(allocation))"),
        ("agents/trade", 33, "cap = min(limits.max_entry, cash, equity / 10)"),
        ("agents/trade", 34, 'min(target, cap)).quantize(Decimal(".01"), rounding=ROUND_DOWN)'),
        ("agents/trade", 43, "gas = GAS_USD if calm else round(GAS_USD + .01, 2)"),
        ("agents/trade", 48, "return Plan(amount, slip, gas), limits"),
        ("agents/trade", 86, "if ctx.reference_only:"),
        ("agents/trade", 105, "if ctx.reference_only:"),
        ("agents/trade", 129, "if ctx.reference_only:"),
        ("agents/risk", 81, "number(ctx.plan.amount, float(ctx.limits.min_entry), float(ctx.limits.max_entry))"),
        ("agents/risk", 85, "if issue := route_risk(c, ctx.plan, ctx.now):"),
        ("core/limits", 13, 'BUDGET = Decimal("10.00")'),
        ("core/limits", 46, 'Decimal(".05")).quantize(Decimal(".01"), rounding=ROUND_CEILING)'),
        ("core/limits", 47, 'Decimal(".10")).quantize(Decimal(".01"), rounding=ROUND_DOWN)'),
        ("core/limits", 57, 'mode = view.get("risk_mode", FIXED)'),
        ("core/limits", 63, 'view["budget"] != float(BUDGET)'),
        ("core/limits", 71, 'float(view["capital_exact"]) != view["capital"]'),
        ("core/portfolio", 25, 'CENT, START = D("0.01"), BUDGET'),
        ("core/portfolio", 364, "MIN_ENTRY <= debit <= min(MAX_ENTRY, b.cash, b.equity / 10)"),
        ("core/portfolio", 366, "if not estimated_round_trip_ok(plan):"),
        ("live/book", 138, '"capital_exact": state["capital"]'),
        ("live/watch", 71, "risk_mode=limits.mode"),
        ("live/watch", 82, 'if not view["armed"] or view["equity"] is None or view["cash"] is None'),
        ("live/watch", 84, "view.update(equity=float(BUDGET), cash=float(BUDGET), reference_only=True)"),
        ("core/pipeline", 661, "self.account.voting_snapshot() if self.watching else self.account.snapshot()"),
        ("core/pipeline", 559, "book, token, plan.amount, mode=self.mode"),
        ("core/pipeline", 566, "return await check()"),
        ("core/pipeline", 787, "roster = MARKET if market else ORIGINAL"),
        ("core/pipeline", 820, "self.engine.evaluate(token, book, clock(), **extra)"),
        ("core/voting_engine", 76, "plan, limits = plan_and_limits(token, book)"),
        ("core/voting_engine", 83, "plan = Plan(0, 100)"),
        ("data/select_preview", 31, "_number(amount, .50, 1.) and round(amount, 2) == amount"),
        ("data/select_preview", 69, "not _reference(book, mode, watching, amount)"),
        ("data/select_preview", 148, "raw == round(amount * 1_000_000)"),
        ("data/entry_quotes", 477, "not 0 < plan.amount <= float(MAX_ENTRY)"),
        ("live/admission", 186, "(FEE_CAP + RENT_CAP) * unit_fee <= cap"),
        ("live/admission", 190, "return min(ceiling, max(floor_units, target))"),
        ("live/admission", 345, "0 < fee <= FEE_CAP"),
        ("live/admission", 386, "cost = debit + (fee + rent) * unit_fee"),
        ("live/admission", 387, "cost <= min(limits.max_entry, equity / 10)"),
        ("data/feeds", 523, "_flow_lead(c, now) else 2 if _directional(c, now) else 1"),
        ("data/feeds", 541, "chosen = [ranked[0]]"),
        ("data/feeds", 623, "reviewed.update({c.mint: cycle for c in chosen})"),
        ("data/volume_windows", 74, "cutoff = end - WINDOW"),
        ("data/review_memory", 68, "turnover_multiple(c) >= 1.5"),
        ("data/feeds", 1613, "replace(quotes[c.mint], closes=c.closes, **macro)"),
        ("data/feeds", 1457, "return await enrich("),
        ("data/evidence", 516, 'result["whale_wallets"] = len(positive)'),
        ("data/evidence", 700, "**tape, **volume, **history, **social"),
        ("core/models", 50, "whale_wallets: int | None = None"),
        ("agents/market", 27, "count(c.whale_wallets, 3) and number(c.whale_net_usd, 750)"),
    ):
        has(src[file], line, fragment)
    disc = outside["opportunity/discovery/discover.py"]
    has(disc, 207, "_shortlist(full, 3, self.position, self.reviewed, funded_search=False)")
    has(disc, 217, "replace(quotes[ranked[i].mint], closes=ranked[i].closes")
    has(outside[release], 513, "not 500000<=self.raw<=1_000_000 or self.raw%10000")
    has(outside["routing/control/dispatcher.py"], 188, "not .50 <= plan.amount <= float(MAX_ENTRY)")
    has(outside[release], 800, "self.engine.evaluate(token,REFERENCE,time.time())")
    has(outside[release], 804, "target_8=amount(make_plan(token,EIGHT))")
    assert "whale_wallets" in prior["withheld_from_tape"]
    assert "whale_wallets" not in prior["dex_fields"] + prior["retained"]
    assert set(attrs) - {"whale_wallets"} <= set(prior["dex_fields"] + prior["retained"])

    # Exact integer-cent bounds from the source, with fractions for unrounded targets.
    # No candidate construction, route checks, pricing or vote execution.
    def tiers(principal, equity, cash):
        lo, hi = ((principal + 19)//20, principal//10) if principal else (50, 100)
        cap = min(hi, cash, Fraction(equity, 10))
        amounts = [int(min(max(lo, equity * rate), cap)) for rate in rates]
        return dict(bounds=[lo, hi], equity=equity, free=cash, tiers=amounts)

    cases = {"eight_direct": tiers(800, 800, 740), "eight_watch": tiers(800, 1000, 1000),
             "ordinary_fixed": tiers(None, 1000, 1000),
             "control_828_direct": tiers(828, 828, 740), "control_828_watch": tiers(828, 1000, 1000)}
    assert [v["tiers"] for v in cases.values()] == [[40,60,80], [50,75,80], [50,75,100],
                                                      [42,62,82], [50,75,82]]
    # When calm and depth >=100k the middle tier always passes. Only the whale count
    # determines whether the higher allocation supersedes it.
    high = cases["eight_direct"]["tiers"]
    assert high[1:] == [60, 80]
    # Different first capital can give identical upper amounts at today's same equity.
    alt = tiers(828, 800, 740)["tiers"]
    assert alt == [42,60,80] and alt[1:] == high[1:] and alt[0] != high[0]
    cash_cut = tiers(800, 800, 39)["tiers"]
    assert cash_cut == [39,39,39]
    accepted = [v for v in high if 50 <= v <= 100]
    assert accepted == [60,80]
    return dict(trial02=M2, trial03=M3, prior_scope=SCOPE, changed_paths=changed,
                matched_sources={k:new[k] for k in sorted(stage)},
                outside_pins={k:prior["source_sha256"][k] for k in sorted(outside)},
                sizing_features=attrs, amounts_cents=cases, old_scope_cents=high[:2],
                control_828_at_current_800_cents=alt, cash_39_cents=cash_cut,
                fixed_reference_amount_guard_only_cents=accepted,
                calm_upper_depth_cents=dict(missing_or_below_three=high[1], valid_three_or_more=high[2]))


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "Map.json").read_bytes()):
        raise SystemExit("Native sizing source map differs")
    print("PASS", result["amounts_cents"], result["calm_upper_depth_cents"])
