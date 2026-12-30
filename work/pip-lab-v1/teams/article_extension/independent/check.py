"""Replay independent checks offline. Output is checked unless --emit is explicitly requested."""
from pathlib import Path
import sys
import importlib.util
import json
from fractions import Fraction as F
from hashlib import sha256

HERE = Path(__file__).resolve().parent
assert sys.version_info[:2] == (3, 12) and __debug__
source = HERE / "reconstruct.py"
lock = json.loads((HERE/"ScoreLock.json").read_text())
assert sha256(source.read_bytes()).hexdigest() == lock["SHA256"][source.name]
spec = importlib.util.spec_from_file_location("ledger",source)
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)
MONTHS = ("2026-01-30","2026-02-27","2026-03-31","2026-04-30","2026-05-29","2026-06-30")
DELAYS = ("2026-01-02","2026-01-07")
CLOSE_HASH = "2eee6739c873c3c3e9a9563100db7e610e1f79da014e97b050230b04a960483c"

def inputs():
    assert ledger.locked(HERE/"ScoreLock.json") > ledger.locked(HERE/"Freeze.json")
    assert ledger.locked(HERE/"MonthlyLock.json") > ledger.locked(HERE/"ScoreLock.json")
    prices, _ = ledger.recover()
    for row in ledger.read_rows("Funds.csv"):
        day = row["session"]
        marks = {n: F(round(F(100*int(row[n+"_USD"]),int(row[n+"_units"]))),100) for n in ledger.NAMES}
        if day in prices:
            assert prices[day] == marks
        else:
            prices[day] = marks
    assert set(prices)=={ledger.START,*MONTHS}
    delays = ledger.read_rows("Delay.csv")
    assert tuple(r["session"] for r in delays) == DELAYS
    for row in delays:
        prices[row["session"]] = {n:F(row[n]) for n in ledger.NAMES}
    # Digest of 24 independently observed historical closing values. No external data fetch.
    transcribed = "|".join(",".join([d, *(ledger.money(prices[d][n]) for n in ledger.NAMES)]) for d in DELAYS + MONTHS)
    assert sha256(transcribed.encode()).hexdigest() == CLOSE_HASH
    dividends = [(r["ticker"],r["ex"],r["pay"],F(r["amount"]),F(r["ex_close"]) if r["ex_close"] else None)
                 for r in ledger.read_rows("Dividends.csv")]
    assert sorted(dividends)==sorted((n,*row) for n in ledger.NAMES for row in ledger.DISTRIBUTIONS[n])
    idx = ledger.read_rows("Index.csv")
    assert tuple(r["session"] for r in idx) == MONTHS
    index_bp = (145,68,-433,569,1125,1021)
    assert tuple(100*F(r['SP500_TR_ytd_pct']) for r in idx) == index_bp
    return prices, index_bp

def run():
    output = ledger.reconstruct()
    prices, index_bp = inputs()
    output["index"] = {}
    money = ledger.money
    for label,rate in ledger.RATES.items():
        reference = F(39999) / (1 + rate)
        output["index"][label] = {d:money(reference * F(10000+b,10000) * (1-rate) - 1)
                                  for d,b in zip(MONTHS,index_bp,strict=True)}
        for mode in ledger.MODES:
            r = output["accounts"][label][mode]
            def account(start, finish):
                values, cash = zip(*(ledger.position(n,rate,mode,prices[start][n],prices[finish][n],start,finish)
                                     for n in ledger.NAMES), strict=True)
                return sum(values), sum(cash)
            r["months"] = {}
            previous = 40000
            for day in MONTHS:
                value, cash = account(ledger.START,day)
                r["months"][day] = {"ending":money(value), "gain":money(value-previous), "paid_cash":money(cash)}
                previous = value
            assert money(previous)==r["ending"]
            assert money(cash)==r["paid_dividends_in_cash"]
            r["delay"] = {start:money(account(start,ledger.END)[0]) for start in DELAYS}
    return output

if __name__ == "__main__":
    results = run()
    out = HERE / "Check.json"
    if sys.argv[1:]==["--emit"]:
        out.open("x", encoding="ascii", newline="\n").write(json.dumps(results,indent=2)+"\n")
    else:
        assert not sys.argv[1:]
        assert results==json.loads(out.read_text(encoding="ascii"))
    print("Verified 18 endpoint fund lines, 24 dated closes, five dividend records, six index marks, 36 monthly values and 12 delayed balances.")
