"""Check static file pins, then synthetic controls only. No app imports."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

BASE = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"
PINS = {
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
    "live/session.py": "04a6460617d5530a12dcc7ee2c3ca9eb9528f19998dcc12725d205957d320ac6",
    "live/orders.py": "ebc9913aafb596002dd503f3ac0d75b8d39a1e9d609cc529cd43502b25be1dee",
}


def sample(*, plan=.5, bound=1, rate=1, priced=True, full=True, pool="A", mint="B",
           buy=60, sale=48, lot=123, paid=500000, back=490000, source="live", evidence=True,
           scan=30, market=90, audit=120, macro=600, voted=.5, same_votes=True):
    """A changed snapshot on approved re-evaluation. Ages in seconds before review."""
    if plan != .5 or (bound is not None and (not priced or rate != bound)):
        return "clear"
    if not full or (pool, mint) != ("A", "B"):
        return "identity"
    if not (0 <= buy <= 60 and 0 <= sale <= 60 and 0 <= buy - sale <= 12):
        return "time"
    if (not all(type(n) is int and 1 <= n < 2**64 for n in (paid, lot, back))
            or D(str(plan)) * 1000000 != paid):
        return "units"
    if source != "live" or not evidence or not all(0 <= a <= b for a, b in
            ((scan, 30), (market, 90), (audit, 120), (macro, 600))):
        return "market"
    if voted != plan or not same_votes or type(rate) not in (int, float) or not .995 <= rate <= 1.005:
        return "recheck"
    # Conversion target before the separately applicable reserve ceiling and floor.
    return int(D(str(plan)) * 1000000 / D(str(rate)))


def run():
    for file, digest in PINS.items():
        if sha256((BASE / file).read_bytes()).hexdigest() != digest:
            raise AssertionError(file)
    cases = {
        "clear": [dict(plan=.500001), dict(rate=1.000001), dict(priced=False), dict(rate=None)],
        "identity": [dict(pool="C"), dict(mint="C"), dict(full=False)],
        "time": [dict(buy=60.001), dict(sale=47.999), dict(sale=60.001),
                 dict(buy=4, sale=5), dict(buy=0, sale=-.001)],
        "units": [dict(paid=499999), dict(lot=True), dict(lot=0), dict(back=2**64)],
        "market": [dict(source="mock"), dict(evidence=False), dict(scan=30.001),
                   dict(market=90.001), dict(audit=120.001), dict(macro=600.001)],
        "recheck": [dict(voted=.500001), dict(same_votes=False), dict(bound=None, rate=1.005001)],
        500000: [{}, dict(buy=0, sale=0), dict(lot=2**64-1)],
        497512: [dict(bound=None, rate=1.005), dict(bound=1.005, rate=1.005)],
        502512: [dict(bound=None, rate=.995)],
    }
    for expected, rows in cases.items():
        for row in rows:
            if sample(**row) != expected:
                raise AssertionError((row, expected, sample(**row)))
    print(f"{len(PINS)} source pins and {sum(map(len, cases.values()))} synthetic cases passed")


if __name__ == "__main__":
    run()
