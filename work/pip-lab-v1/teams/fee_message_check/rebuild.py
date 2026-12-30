"""Rebuild the PIP-112 synthetic fixture in integer nanodollars. No app imports."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SOURCE = LAB/"entry_clock"/"boundary3"/"scratch"/"live"
PINS = {
    HERE/"Scope.md": "afd6ba9f0d6e7eb1780577b5e1870ac67e551100a3d6dcdc4d179aba4ba8e12a",
    LAB/"fee_model"/"Plan.md": "49432f4254a8af8b1abf54c3ee3ff81dd21e7b7302753cdd63d5a3f7dd5344a9",
    SOURCE/"admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
    SOURCE/"preflight.py": "378198276463217f85c3da4c6c73571315c527b7a03f27ab701c2058c1c66fe7",
    SOURCE/"session.py": "04a6460617d5530a12dcc7ee2c3ca9eb9528f19998dcc12725d205957d320ac6",
}

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def save(name, payload):
    data = (json.dumps(payload, sort_keys=True, indent=2)+"\n").encode("ascii")
    output = HERE/name
    if not output.exists():
        with output.open("xb") as writer:
            writer.write(data)
    assert output.read_bytes() == data, name
    print(name, digest(output))

def pins():
    assert all(digest(p)==d for p,d in PINS.items())
    return {p.name:d for p,d in PINS.items()} | {"rebuild.py":digest(HERE/"rebuild.py")}

BASE = 5000
SIGNATURES = 1
RATE = 20_000
UNITS = 800_000
LIMIT = 50_000
MAX_RENT = 5_000_000
MESSAGE = BASE*SIGNATURES+(UNITS*RATE+999999)//1_000_000
PAIRS = [(LIMIT,LIMIT), (MESSAGE,LIMIT), (MESSAGE,MESSAGE)]
CAP = min(820_000_000, 8_280_000_000//10)
TICKET = 420_000
UNIT = 60
DEPOSITS = {"none":(), "target":(170,), "bridge":(165,), "both":(170,165)}
HAIRCUTS = (0,10,25,40,100)

def rent(which):
    return sum(2575*(128+length) for length in DEPOSITS[which])

def size(proposal):
    def pick(reserve):
        assert 0 < reserve <= MAX_RENT
        max_usdc = (CAP-UNIT*(LIMIT+reserve))//1000
        assert max_usdc >= TICKET
        return min(proposal, max_usdc)
    initial = pick(MAX_RENT)
    return pick(rent("both")) if proposal>=initial+1 else initial

def half(nano):
    units, remainder = divmod(nano,500)
    assert not remainder
    return units

def admission(p, deposit, buy):
    cash = p*1000
    entry = cash+(buy+deposit)*UNIT
    return (p>=TICKET and entry<=CAP and 97*cash-100*LIMIT*UNIT>85*entry
            and 100*(cash-UNIT*(buy+LIMIT))>=95*cash)

def row(proposal, which, buy, sale):
    p = size(proposal)
    deposit = rent(which)
    result = dict(p=p, setup2=half(deposit*UNIT), blocked=not admission(p,deposit,buy),
                  minbp=None, lastbp=None, net2=None)
    if result["blocked"]:
        return result
    expense = p*1000 + UNIT*(buy+sale+deposit)
    def net(bp, cut):
        gross = p*(10_000+bp)*(10_000-cut)//100_000_000
        return half(gross*1000-expense)
    first = next(b for b in range(1,10_001) if net(b,0)>0)
    stop = next(h for h in range(10_001) if net(70,h)<=0)
    result.update(minbp=first, lastbp=stop-1 if stop else None, net2=[net(70,h) for h in HAIRCUTS])
    assert net(first-1,0)<=0<net(first,0)
    assert net(70,stop)<=0 and (not stop or net(70,stop-1)>0)
    return result

if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Use standalone Python 3.12 -I -S -B")
    seal = pins()
    if sys.argv[1:]==["--seal"]:
        save("Seal.json",seal)
        raise SystemExit(0)
    assert sys.argv[1:]==[] and seal==json.loads((HERE/"Seal.json").read_bytes())
    table = {f"{p}_{k}_{a}_{b}":row(p,k,a,b)
             for p,k,(a,b) in product((420000,620000,820000),DEPOSITS,PAIRS)}
    assert len(table)==36 and pins()==seal
    save("Fixture.json",table)
    for key,r in table.items():
        print(key,*(r[f] for f in ("p","setup2","blocked","minbp","lastbp","net2")))
