"""Invented matched decisions only. Python 3.12 -B -I -S."""
import json
from decimal import Decimal
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def example(symbol, picked, others, restart):
    peer = sum(map(F, others.values())) / len(others)
    terms = {coin: dict(debit="0.50", credit=str(Decimal("0.50") + Decimal(v)))
             for coin, v in others.items()}
    return dict(feed="kucoin", micro="0", phase="06", symbol=symbol, restart=restart,
                picked=F(picked), peer=peer, diff=F(picked) - peer, terms=terms,
                peer_symbols=" ".join(others), peer_net="rounded value ignored")


a = example("BTC", ".06", {"ZEC": ".09", "SOL": "-.03", "ETH": ".01"}, "0")
b = example("SOL", "-.02", {"ZEC": ".04"}, "1")
c = example("ZEC", ".03", {"BTC": ".01", "SOL": ".05"}, "1")
unmatched = dict(picked=None, peer=None, diff=None)
out = json.loads(json.dumps(analyze([a, b, c, unmatched])))
full = out["full|kucoin|0|06|all"]
other = out["full|kucoin|0|06|other"]
restart = out["restart|kucoin|0|06|other"]
assert len(out) == 64 and all(len(v) == 7 for v in out.values())
assert full["ZEC"] == dict(n=2, affected=2, lost=1, picked="9/200", peer="1/100", diff="7/200")
assert other["ZEC"] == dict(n=1, affected=2, lost=1, picked="3/50", peer="-1/100", diff="7/100")
assert restart["ZEC"] == dict(n=0, affected=1, lost=1, picked=None, peer=None, diff=None)
assert other["BTC"]["n"] == 2 and other["BTC"]["affected"] == 0
assert F(other["BTC"]["peer"]) == (F(7, 300) + F(4, 100)) / 2
assert F(full["SOL"]["peer"]) == (F(".05") + F(".04") + F(".01")) / 3
assert full["TAO"]["affected"] == 0 and full["TAO"]["picked"] == "7/300"
assert out["restart|binance|200|12|all"]["ETH"]["diff"] is None
for bad in (dict(a, peer=F(0)), dict(a, peer_symbols="ZEC ZEC"), dict(a, peer_symbols="BTC"),
            dict(a, picked=None)):
    try:
        analyze([bad])
    except ValueError:
        continue
    raise AssertionError("Invalid synthetic row accepted")
print("9 comparison checks and 4 rejection checks passed")
