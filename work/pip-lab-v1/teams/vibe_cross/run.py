"""PIP-153. Run from the project root with Python 3.12 -I -B -S."""
from pathlib import Path
import sys
import json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from collect import ROOT,check,save,sha,utc,verify
from bars import FREEZE,read_prices,table
from replay import portfolio
from test_controls import controls


def code():
    verify(FREEZE)
    return dict(freeze=FREEZE,files={name:sha((ROOT/name).read_bytes()) for name in
         ("bars.py","run.py","replay.py","test_controls.py")},tests=controls())


def run(pin):
    seal=(ROOT/"Methods.json").read_bytes()
    check(sha(seal)==pin and json.loads(seal)["code"]==code())
    prices,inputs=read_prices()
    result,ledger,paths,criteria=portfolio(prices)
    daily="year case rule date signal entry exit equity settled".split()
    trade="year case rule entry_date exit_date reason net".split()
    data={
        "Prices.csv":table("date open high low close".split(),prices),
        "Daily.csv":table(daily,paths),
        "Trades.csv":table(trade,([r[k] for k in trade] for r in ledger)),
        "Ledger.json":ledger,
        "Inputs.json":inputs,
        "Summary.json":dict(windows=result,criteria=criteria,cash=8000000,unit="microdollars")
    }
    check(len(paths)==4260 and len(result)==12)
    hashes={name:save(ROOT/name,value) for name,value in data.items()}
    check(sha((ROOT/"Methods.json").read_bytes())==pin)
    doc=dict(method=pin,files=hashes,windows=len(result),path_days=len(paths),ledger_rows=len(ledger))
    print("release",save(ROOT/"Release.json",doc))
    for r in result:
        print(r["year"],r["case"],r["rule"],r["closed"],r["net"],r["net_without_best"],
              r["max_drawdown"]["signed_percent"],r["exits"],r["net_breach"])


if __name__=="__main__":
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
          __debug__ and sys.version_info[:2]==(3,12))
    if sys.argv[1:]==["seal"]:
        check(not (ROOT/"Methods.json").exists())
        print(save(ROOT/"Methods.json",dict(utc=utc(),code=code())))
    elif len(sys.argv)==3 and sys.argv[1]=="replay":
        run(sys.argv[2])
    else:
        raise SystemExit("seal or replay METHOD_SHA256")
