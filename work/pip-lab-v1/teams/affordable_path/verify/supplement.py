"""PIP-193 independent sensitivity. No service, live account or external dependencies."""
import csv
from datetime import UTC, datetime
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
START, PRINCIPAL = 8_000_000, 620_000
LAMPORTS = [5_000, 21_000, 50_000]
PHASES = ["validation", "later"]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(filename, data):
    path = HERE / filename
    blob = (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    if not path.exists():
        with path.open("xb") as f:
            f.write(blob)
    require(path.read_bytes()==blob, "changed " + filename)
    return digest(path)


def fingerprints():
    prior = read(HERE / "Receipt.json")
    require(prior["before"]==digest(HERE/"Before.json") and
            prior["calculation"]==digest(HERE/"Calculation.json"), "prior evidence")
    frozen = read(HERE/"Before.json")
    for key, value in frozen["archived"].items():
        require(digest(LAB/key) == value, key)
    for key, value in frozen["verification"].items():
        require(digest(HERE/key) == value, key)
    return {n:digest(HERE/n) for n in ("Receipt.json","SupplementPlan.md","supplement.py")}


def charge(sol, count):
    value = Decimal(str(sol))*count/1000
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def assessment(rows, count):
    settled = START
    first_failure = None
    buy_costs, sale_costs, moves = [], [], []
    for i, (sym, ratio, start, end, before) in enumerate(rows, 1):
        b = charge(start, count)
        if PRINCIPAL+2*b > min(820000,settled//10) and first_failure is None:
            first_failure = dict(purchase=i, settled=settled, fee=b)
        settled -= PRINCIPAL+b
        s = charge(end,count)
        settled += PRINCIPAL+before-s
        buy_costs.append(b)
        sale_costs.append(s)
        moves.append(before-s-b)
    total = sum(buy_costs)+sum(sale_costs)
    require(settled-START == sum(moves) == sum(q[-1] for q in rows)-total, "settlement")
    return dict(n=len(rows), arithmetic_net=sum(moves), funding_failure=first_failure,
                funded_end=settled if first_failure is None else None,
                costs=total, buy_costs=sum(buy_costs), sale_costs=sum(sale_costs),
                buy_over_310=sum(x>310 for x in buy_costs), sale_over_310=sum(x>310 for x in sale_costs),
                min_leg=min(buy_costs+sale_costs), max_leg=max(buy_costs+sale_costs),
                arithmetic_without_best=sum(moves)-max(0,max(moves)),
                wins=sum(x>0 for x in moves), losses=sum(x<0 for x in moves), flat=moves.count(0))


def values(rows):
    grouped = {}
    for sym, ratio, *_ in rows:
        grouped.setdefault(sym,[]).append(Decimal("0.61938")*Decimal.from_float(ratio))
    return {sym:dict(n=len(v), minimum=format(min(v),".6f"), maximum=format(max(v),".6f"))
            for sym,v in grouped.items()}


def calculate():
    require(charge(62.,5000)==310 and charge(62.01,5000)==311 and charge(60,21000)==1260, "fee checks")
    require(assessment([("test", 1., 110., 120., -1_900_000)]*2, 5000)["funded_end"] is None, "budget test")
    meta = read(LAB/"inputs/majors.json")
    raw = (LAB/"inputs/majors.bin").read_bytes()
    sol_index = meta["symbols"].index("SOLUSDT")
    def price(t):
        hour, rest = divmod(int(t)-meta["start"], 3600)
        require(0<=hour<meta["hours"] and rest==0, "time")
        result, = struct.unpack_from("<d",raw,56*(meta["hours"]*sol_index+hour))
        require(result>0 and math.isfinite(result), "invalid SOL")
        return result

    series = {key:[] for key in PHASES}
    with (LAB/"teams/price_room/Sales.csv").open(encoding="utf-8-sig", newline="") as ledger:
        for r in csv.DictReader(ledger):
            family,rule,section = r["key"].split("|")
            if (family,rule) != ("majors","11") or section not in series:
                continue
            ratio = float.fromhex(r["ratio_hex"])
            pre = math.floor(PRINCIPAL*.999**2*ratio)-PRINCIPAL
            require(int(r["principal"]) == PRINCIPAL and pre == int(r["base_10"]), "PIP-190 sale")
            series[section].append((r["symbol"],ratio,price(r["entry"]),price(r["sale"]),pre))
    baseline = read(HERE/"Calculation.json")
    out = {}
    for key, rows in series.items():
        require(len(rows)==124 and sum(x[-1]-620 for x in rows)==
                baseline["windows"][key]["series"]["lower"]["net"], "baseline")
        out[key] = dict(usd_same_lot_presale=values(rows),
                        lamports_per_leg={str(n):assessment(rows,n) for n in LAMPORTS})
    return dict(task="PIP-193", units="integer millionths of a dollar, except displayed presale USD",
                phases=out, pooled_scale_only=values(series["validation"]+series["later"]))


if __name__=="__main__":
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.argv[1:] in (["seal"],["run"]), "Python 3.12 -B -I -S, seal or run")
    signed = fingerprints()
    before = HERE/"SupplementBefore.json"
    if sys.argv[1]=="seal" and not before.exists():
        save(before.name, dict(utc=datetime.now(UTC).isoformat(), signed=signed))
    require(read(before)["signed"] == signed, "supplement seal")
    if sys.argv[1]=="run":
        report = calculate()
        require(fingerprints()==signed, "supplement inputs")
        print(save("SupplementReceipt.json",dict(before=digest(before),
                        result=save("Supplement.json",report), version=sys.version.split()[0])))
    else:
        print(digest(before))
