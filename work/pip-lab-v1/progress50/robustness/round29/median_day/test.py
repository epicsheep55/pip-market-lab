"""Synthetic tests only. No archived quote or previous sale is read."""
from fractions import Fraction as F
from pathlib import Path
import runpy

module = runpy.run_path(str(Path(__file__).with_name("module.py")))
lib = module["_library"]()
verify = module["_verify"]
assert module["analyze"]([{"origin": "cached"}])["checked"] == 0

d = lib["START"]["full"]
rule = dict(tick=F("0.001"), step=F("0.1"), minimum=F("0.1"), maximum=F(99),
            quote_min=F("0.1"), min_funds=F("0.1"), quote_max=F(99))
flat = (F(1),) * 4
too_large = (F(8),) * 4
base = dict(feed="kucoin", micro="200", decision=lib["iso"](d))
assert not verify(dict(base, status="close"), d, {d-1: too_large}, rule, lib)
assert not verify(dict(base, status="open"), d, {d-1: flat, d+1: too_large}, rule, lib)
record = dict(base, status="ok", entry=lib["iso"](d+1), exit=lib["iso"](d+25),
              reason="time", units="0.6", buy="1.001", sell="0.999", debit="0.6014006",
              credit="0.5986006", net="-0.0028", gross="0")
tape = dict.fromkeys(range(d-1, d+26), flat)
assert not verify(record, d, tape, rule, lib)
for field in ("entry", "exit", "reason", "units", "buy", "sell", "debit", "credit", "net", "gross", "status"):
    try:
        verify(dict(record, **{field: "42"}), d, tape, rule, lib)
    except ValueError as e:
        assert field in str(e)
    else:
        raise AssertionError(field)

gap = dict(record, reason="stop", exit=lib["iso"](d+2), sell="0.799",
           credit="0.4787206", net="-0.12268", gross="-0.12")
tape[d+2] = (F("0.8"),) * 4
assert verify(gap, d, tape, rule, lib)
del tape[d+2]
try:
    verify(record, d, tape, rule, lib)
except lib["Withheld"]:
    pass
else:
    raise AssertionError("missing bar failed to withhold")
print("17 synthetic checks passed")
