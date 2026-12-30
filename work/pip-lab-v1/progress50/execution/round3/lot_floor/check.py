"""Compare exact pair identifiers and effective periods in retained spot material."""
from pathlib import Path
from datetime import datetime, UTC
from decimal import Decimal
from hashlib import sha256
import json

lab = Path(__file__).resolve().parents[4]
read = lambda name: json.loads((lab / name).read_bytes())
meta = read("inputs/solana.json")
pairs = {x + "USDC" for x in "BONK JUP ORCA PYTH RAY SOL WIF".split()}
assert pairs == set(meta["symbols"]) and len(meta["symbols"]) == 7
assert meta["bar"] == "open high low close quote count takerQuote"
assert (meta["end"]-meta["start"]) == 17520*3600
print("UTC interval", *(datetime.fromtimestamp(meta[x], UTC) for x in ("start","end")))
other = read("three_places/Reference.json")["market"]
assert all(x["symbol"].endswith("USDT") for x in other)
print("USDT records excluded", len(other))
design = read("field/Design.json")["terms"]
assert sha256((lab/"field/sample.py").read_bytes()).hexdigest() == design["code"]["sample.py"]
assert pairs <= set(design["symbols"])
for key in ("0","1"):
    data = read("field/"+key+".json")
    assert data["stage"] == key and data["halt"] is False
    a, = [t for t in data["attempts"] if t["method"] == "exchangeInfo"]
    left, right = design["windows"][key]
    assert meta["end"] < left <= a["at"] <= a["end"] < right and a["status"] == 200
    assert all(len(data["ticks"][s]) == 5 for s in pairs)
    assert set(data) == {"attempts","done","halt","min","notes","plan","receipt","stage","ticks"}
    minima = {s: Decimal(data["min"][s]) for s in sorted(pairs)}
    assert all(v == (1 if s in {"BONKUSDC","WIFUSDC"} else 5) for s,v in minima.items())
    print(datetime.fromtimestamp(a["end"],UTC), minima)
