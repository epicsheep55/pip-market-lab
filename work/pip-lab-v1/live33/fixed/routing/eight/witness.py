"""Pure sizing exercised against static lab definitions. Never send a request."""
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
SIZE = run_path(str(HERE / "sizing.py"))
CONTROL = run_path(str(HERE.parent / "control/prices.py"))
need = CONTROL["need"]


def example(method, *, profile, raw, native_raw, rate):
    """Invented flat lot at par and six token decimals, integer units only."""
    row = SIZE["size_case"](profile, raw=raw, native_raw=native_raw, rate=rate)
    if (row is None or row.minimum_shortfall_usd or row.assumed_usd_per_usdc != 1
            or type(method) is not str or method not in ("Order", "Build")):
        return None
    bps = 74 if method == "Order" else 75
    # A ceiling is one admissible Order rounding example. The Build reader requires it.
    def minimum(n):
        return (n * (10000-bps) + 9999) // 10000
    nominal = row.input_micro_usdc
    entry_minimum = minimum(nominal)
    return dict(study=row.study, assumed_bps=bps, input_micro_usdc=nominal,
                nominal_token_units=nominal, minimum_token_units=entry_minimum,
                reverse_token_units=entry_minimum, nominal_return_micro_usdc=entry_minimum,
                minimum_return_micro_usdc=minimum(entry_minimum))


def blocked_reader(env, market, method):
    attempts = []
    def never(*args, **kwargs):
        attempts.append(True)
        raise AssertionError("unexpected guard or request")
    call = env["dispatch"](CONTROL["Client"](), market, env["Plan"](.40, .10),
                           method=method, usdc=1., reference_guard=never, request=never)
    try:
        call.send(None)
    except StopIteration as done:
        row = done.value
    else:
        raise AssertionError("unexpected wait")
    need(not attempts and row.quote_status == "entry invalid screening amount"
         and not row.quote_full and row.entry_quote_raw is None, method)


def check():
    clock = CONTROL["Clock"]()
    env = CONTROL["env_for"](clock)
    base = CONTROL["TRIAL"]
    exec(CONTROL["bodies"](base / "agents/proof.py", "quoted_costs route_risk"), env)
    market = env["Candidate"]("C", "SYNTHETIC", 1., clock.time()-1, pair="pool",
        dex_id="pumpswap", quote_mint="U", contract_safe=True, token_program="legacy",
        mint_check="verified", mint_decimals=6, migration_verified=True, migration_mint="C",
        migration_pool="pool", migration_at=clock.time(), migration_source="Solana finalized · PumpSwap")
    sample = dict(profile=SIZE["synthetic_profile"](), raw=400000, native_raw=400000,
                  rate=Decimal("1"))
    rows = {}
    stopped = 0
    for method in ("Order", "Build"):
        blocked_reader(env, market, method)
        row = example(method, **sample)
        need(row["input_micro_usdc"] == 400000 and row["nominal_token_units"] == 400000,
             "principal mismatch")
        tokens = row["minimum_token_units"]
        back = row["minimum_return_micro_usdc"]
        need(row["reverse_token_units"] == tokens and row["nominal_return_micro_usdc"] == tokens
             and 0 < back <= tokens <= 400000, "reverse must consume the exact minimum")
        for side, raw, output, minimum in (
                ("BUY", 400000, 400000, tokens), ("SELL", tokens, tokens, back)):
            intent = env["Intent"]("C", "SYNTHETIC", side, raw, 1., 6)
            env["validate_route_price"](intent, 6, minimum, output, 1., usdc=1.,
                                        checking_exit=side == "SELL")
            need(0 <= minimum*10000 - output*(10000-row["assumed_bps"]) < 10000,
                 "exact integer threshold")
        # A constructed local model tests units and the cost veto in isolation.
        # Keep its source mock. Never persist a verified candidate or pass it to a reader.
        hypothetical = replace(market, source="mock", quote_at=10000., exit_quote_at=10002.1,
            quote_pool=market.pair, quote_mint_in_scope=market.mint, quote_status="verified",
            quote_full=True, entry_quote_raw=400000, tokens_quote_raw=tokens, return_quote_raw=back,
            impact_pct=.1, quote_usdc_price=1.)
        native = env["Plan"](.40, .10)
        need(env["quote_problem"](hypothetical, native, 10003.) == "", "synthetic size mismatch")
        need(env["quote_problem"](hypothetical, env["Plan"](.50, .10), 10003.)
             == "Quoted size changed", "reference relabel")
        need(env["route_risk"](hypothetical, native, 10003.).startswith("Entry and immediate exit"),
             "expected cost veto")
        rows[method] = row
        for adjustment in (dict(raw=0), dict(raw=1), dict(raw=399999), dict(raw=400001),
                           dict(raw=500000), dict(native_raw=600000), dict(native_raw=800000),
                           dict(profile=sample["profile"] | dict(risk_mode="fixed")),
                           dict(profile=sample["profile"] | dict(cash_micro_usd=400000)),
                           dict(rate=Decimal(".9998"))):
            need(example(method, **(sample | adjustment)) is None, adjustment)
            stopped += 1
    need(example("Other", **sample) is None, "unknown method")
    marks = []
    for text in (".995", ".9998", "1", "1.005"):
        item = SIZE["size_case"](**(sample | dict(rate=Decimal(text))))
        need((item.minimum_shortfall_usd > 0) == (Decimal(text) < 1), "sub-par mark hidden")
        marks.append(dict(rate=text, marked_usd=str(item.marked_usd),
                          minimum_shortfall_usd=str(item.minimum_shortfall_usd),
                          required_net_return_usd=str(item.required_net_return_usd)))
    return dict(synthetic_flat_lots=rows, marks=marks, blocked_reference_methods=2,
                wrong_examples_refused=stopped+1, cost_vetoes=2, real_requests=0)
