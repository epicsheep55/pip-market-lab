"""Synthetic checks only. Run Python 3.12 -B -I -S test.py."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

bind = run_path(str(Path(__file__).with_name("rule.py")))["binding"]
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
MINT, POOL, OTHER = ("1" * 31 + digit for digit in "234")
PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


def make():
    def leg(src, dst, amount, out, floor, stamp):
        step = dict(input_mint=src, output_mint=dst, input_raw=amount, output_raw=out)
        return dict(**step, at=stamp, expires_at=None, mode="ExactIn", router="metis",
                    minimum_raw=floor, slippage_bps=74, impact_pct="-0.001",
                    steps=[dict(**step, bps=10000, label="Pump.fun Amm", pool=POOL)])
    screen = dict(mint=MINT, pool=POOL, quote_mint=USDC, token_program=PROGRAM,
                dex="pumpswap", profile="screen74", at=1000.25,
                buy=leg(USDC, MINT, 500000, 1000, 993, 990.125),
                sale=leg(MINT, USDC, 993, 490000, 486374, 991.25))

    names = ("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN "
             "TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF").split()
    screen.update(migration_mint=MINT, migration_pool=POOL, migration_verified=True, migration_coverage=True,
                  migration_source="Solana finalized · PumpSwap", migration_at=920, reference_only=True,
                  entered=False, approved=False, event="skip", roster="flip12-v1", vetoes=[],
                  votes=[dict(agent=n, vote="YES" if n in {"MIGRATION", "MACRO_CHIEF", "RUG_GUARD"}
                              else "NO") for n in names])
    source = "https://api.jup.ag/swap/v2/order"
    receipts = {}
    for side in ("buy", "sale"):
        q = screen[side]
        receipts[side] = dict(side=side, source=source, venue="pumpswap", mint=MINT, pool=POOL,
                              requested_bps=74, error_free=True, public_only=True, requested_at=q["at"],
                              received_at=q["at"] + .25, input_mint=q["input_mint"],
                              output_mint=q["output_mint"], input_raw=q["input_raw"])
    return dict(source=source, venue="pumpswap", screen=screen,
                missing=dict(buy=None, sale=None), receipts=receipts)


def digest(x):
    return sha256(json.dumps(x, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


checks = 0


def reject(x, d=None):
    global checks
    if d is None:
        d = digest(x)
    try:
        bind(x, d)
    except ValueError:
        checks += 1
        return
    raise AssertionError("invalid binding accepted")


base = make()
ref = digest(base)
expected = dict(source_ref=ref, source=base["source"], venue="pumpswap", mint=MINT, pool=POOL,
                quote_mint=USDC, token_program=PROGRAM, at=1000.25, buy_at=990.125, sale_at=991.25,
                buy_received_at=990.375, sale_received_at=991.5, cash_unit="micro_usdc",
                lot_unit="token_raw", principal=500000, lot=993, sale_minimum=486374)
assert digest(bind(base, ref)) == digest(expected)
assert base == make() and bind(dict(reversed(base.items())), ref) == expected
checks += 2
reject(base, "0" * 64)
reject(base, ref.upper())
for k, alt in (("source", base["source"] + "/"), ("venue", "other"), ("missing", {"buy":"gap","sale":None})):
    reject({**base, k:alt})
for k, alt in (("at", False), ("pool", OTHER), ("profile", "rehearsal75"), ("fee_status", "resolved")):
    obj = make()
    obj["screen"][k] = alt
    reject(obj)
for side in ("buy", "sale"):
    for k, alt in (("received_at", 9999), ("received_at", True), ("requested_at", 1),
                   ("input_raw", float(base["receipts"][side]["input_raw"])), ("pool", OTHER)):
        obj = make()
        obj["receipts"][side][k] = alt
        reject(obj)
    obj = make()
    obj["screen"][side]["steps"][0]["label"] = "other"
    reject(obj, ref)
obj = make()
obj["receipts"]["buy"]["received_at"] = 991.251
reject(obj)
for name in ("buy", "sale"):
    for field in ("input_raw", "output_raw", "minimum_raw"):
        n = base["screen"][name][field]
        for v in (None, True, False, 0, -1, 2**64, float(n), str(n), [], {}):
            obj = make()
            obj["screen"][name][field] = v
            reject(obj)
        obj = make()
        del obj["screen"][name][field]
        reject(obj)
    for field, bad in (("mode", "ExactOut"), ("router", "other"),
                       ("output_mint", OTHER), ("input_mint", OTHER),
                       ("at", 0), ("at", False), ("at", "1000")):
        obj = make()
        obj["screen"][name][field] = bad
        reject(obj)
    obj = make()
    obj["screen"][name]["minimum_raw"] = obj["screen"][name]["output_raw"] + 1
    reject(obj)
for name, values in (("buy", (499999, 500001)), ("sale", (992, 994, 1000))):
    for amount in values:
        obj = make()
        obj["screen"][name]["input_raw"] = amount
        reject(obj)
obj = make()
obj["screen"]["buy"]["output_raw"] = obj["screen"]["buy"]["steps"][0]["output_raw"] = 1001
obj["screen"]["buy"]["minimum_raw"] = obj["screen"]["sale"]["input_raw"] = 994
obj["receipts"]["sale"]["input_raw"] = obj["screen"]["sale"]["steps"][0]["input_raw"] = 994
reject(obj, ref)
assert bind(obj, digest(obj))["lot"] == 994
checks += 1
print(checks, "synthetic binding checks passed")
