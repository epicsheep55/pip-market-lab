"""Additional deterministic whole-calendar validation, no candle files or lead results."""
from decimal import Decimal as D
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
sim = SimpleNamespace(**runpy.run_path(str(HERE / "replicate.py")))
audit = SimpleNamespace(**runpy.run_path(str(HERE / "compare.py")))
sim.verify(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")


def model(asset, hour):
    # Seven synthetic periodic price paths straddle quantity constraints.
    base = [500, 62000, 1800, 120, 160, 1, 595][asset]
    phase = (hour + 11 * asset) % 144
    return (D(base) * (1000 + min(phase, 144 - phase) * 2 - 72) / 1000)


def fabricate():
    bars = {c: {} for c in sim.SYMBOLS}
    for i, coin in enumerate(sim.SYMBOLS):
        for h, timestamp in enumerate(range(sim.WARM, sim.END, sim.HOUR)):
            o = model(i, h)
            c = model(i, h + 1)
            factor = D(".80") if (h + i) % 733 == 0 else D(".99")
            bars[coin][timestamp] = sim.Bar(o, factor * min(o, c), c)
    return bars


results = sim.compute(fabricate(), sim.load_rules())
sim.verify(len(results) == 54, "unexpected calendar count")
checks = {"accounts": 0, "omission_books": 0, "pairs_reconciled": 0}
for name, book in results.items():
    audit.reconcile(book)
    checks["accounts"] += 1
    if book.get("rerank") is not None:
        audit.reconcile(book["rerank"])
        checks["omission_books"] += 1
    if name.endswith("/lot"):
        pair = audit.bridge(book, results[name[:-3] + "frac"])
        sim.verify(pair is not None, "unexpected unresolved synthetic path")
        checks["pairs_reconciled"] += 1
for key, item in checks.items():
    sim.verify(item > 0, key)
print(checks)
if "--record" in sys.argv:
    sim.write(HERE / "Synthetic.json",
              dict(**checks, at=sim.utc_now(), purpose="Synthetic software checks only. No market evidence.",
                   inputs={f: sim.digest(HERE / f) for f in ["replicate.py", "compare.py", "synthetic.py", "Seal.json"]}))
