"""Offline reconstruction of the $8 stock experiment, documentation receipt and refusals."""
from contextlib import redirect_stdout
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import io
import json
import runpy

HERE=Path(__file__).resolve().parent
PINS={"Plan.md":"812302579a67f4308df5c3b632fea1545d479f11bb3a35909535ec93bd7abf15",
      "simulate.py":"14f2489cc4b110f4ac3b7c30a5806df08d84c15307b23f5b707340e94b571101",
      "Result.json":"caf324ad3ffd5b8601f12a90715956f17c679a7b3286c0e284302ed89b1cd43d",
      "critic/Independent.json":"50e0871615de9c4efb3c4cb6c1aa0dead446170aabb8e662be91f1970f0de8eb",
      "reference/Sources.json":"d71fe2b5690a03cdee6fffb5361825e825fd29aeaa4a8923178a8ee7340dd687",
      "Adverse.json":"e1b47ad7aa87bf17d9819d65ffa350f55fca4a567c95b48d364a475cca3ee3ca"}


def need(ok,why):
    if not ok:
        raise ValueError(why)


def load(file):
    return json.loads((HERE/file).read_bytes())


def verify():
    for file,sha in PINS.items():
        need(sha256((HERE/file).read_bytes()).hexdigest()==sha,file)
    need(load("Freeze.json")=={n:PINS[n] for n in ("Plan.md","simulate.py")},"preregistration")
    owners=load("Owners.json")
    need({r["id"] for r in owners}=={"challenge","reference","critic"} and
         len({r["file"] for r in owners})==len(owners)==3 and all((HERE/r["file"]).is_file() for r in owners),"owners")
    output=io.StringIO()
    with redirect_stdout(output):
        runpy.run_path(str(HERE/"simulate.py"),run_name="__main__")
    r=load("Result.json")
    need(len(output.getvalue().splitlines())==1 and json.loads(output.getvalue())==r,"interface")
    need(r["research_only"] is True and not r["orders"] and not r["all_passed"],"outcome")
    docs=runpy.run_path(str(HERE/"reference/verify.py"))["verify"]()
    audit=runpy.run_path(str(HERE/"critic/verify.py"))["verify"]()
    adverse=runpy.run_path(str(HERE/"adverse.py"))["verify"]()
    need(adverse==load("Adverse.json") and audit["discrepancies"]==0,"independent reproduction")
    need(docs["daily_account_usd"]=="0.03" and docs["alternative_per_ticket_usd"]=="0.06","fee examples")
    need(len(r["tests"])==6 and all(D(c["vs_spy_usd"])<0<D(c["vs_cash_usd"]) and
         not c["less_drawdown"] and not c["passed"] for c in r["tests"]),"terminal and drawdown tests")
    rows=r["cases"]
    for x in rows:
        k=x["policy"]
        n=2 if k=="Pair" else int(k in ("SPY","IWM"))
        need(n==x["simulated_buys"]==x["simulated_sales"] and x["budget_usd"]==8 and
             x["below_minimum"]==(2 if k in ("Legacy","Cap") else 0),"counts")
        fee=D(x["fees_usd"])
        expected=D(".03") if n else D(0)
        if x["cost"]=="Ticket":
            expected+=D(".70")*n
        need(fee==expected and fee==D(x["entry_fees_usd"])+D(x["exit_fees_usd"]),"costs")
        end=D(x["terminal_usd"])
        need(end==8+D(x["first12_net_usd"])+D(x["later_net_usd"])
             ==D(x["sale_net_usd"])+D(x["idle_before_sale_usd"])
             ==8-D(x["notional_usd"])+D(x["gross_sale_usd"])-fee,"one balance")
        if not n:
            need(end==8 and fee==0,"no exposure")
    return dict(research_only=True,orders=0,owners=len(owners),result_sha256=PINS["Result.json"],
        public_documentation_receipt_sha256=PINS["reference/Sources.json"],
        comparisons=audit["comparisons"],cases=len(rows),monthly_records=audit["monthly_records"],
        discrepancies=audit["discrepancies"],totals=audit["case_totals"],pair_passed=audit["pair_passed"],
        without_opening_fills=adverse["absent_opening_outcomes"],
        unresolved_sales_withheld=adverse["missing_sales_withheld"],adverse_refusals=len(adverse["refusals"]),
        future_mark_checks=adverse["changed_future_checks"],fee_rounding=docs,sale_limit_test=audit["threshold"])


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
