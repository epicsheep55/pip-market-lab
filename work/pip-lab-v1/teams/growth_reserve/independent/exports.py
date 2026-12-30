"""Post-score checks of the lead's derived tables, independent of lead code."""
from collections import Counter
import csv
from decimal import Decimal as D
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from audit import freeze, persist, digest
from contrast import load
from ledger import Journal, DAY, ORIGINAL, scenarios, Market, require, RATES, POLICIES

LEAD = HERE.parent
checks = Counter()
differences = []


def check(section, label, got, wanted, tolerance="0"):
    checks[section] += 1
    if isinstance(wanted,(D,int)):
        ok = got is not None and abs(D(str(got))-wanted) <= D(tolerance)
    else:
        ok = wanted == got
    if not ok:
        differences.append([section,label,got,wanted])


def compare(section,label,actual,wanted,threshold="0.005"):
    for name, expected in wanted.items():
        lim = "0.00005" if name.endswith("_pct") else threshold
        check(section,[label,name],actual[name],expected,lim)


class Observe(Journal):
    def __init__(self, k, mk):
        super().__init__(k,mk)
        self.resets = {}
        self.by_asset = dict.fromkeys(("SPY","BTC","ETH","Core"),D(0))
        self.closes = {}

    def mark(self,d):
        values = super().mark(d)
        self.closes[d.isoformat()] = values
        return values

    def fill(self,side,acct,ticker,d,budget=None):
        previous = self.closed[acct]
        super().fill(side,acct,ticker,d,budget)
        self.by_asset["Core" if acct=="C" else ticker] += self.closed[acct]-previous

    def new_cycle(self,d):
        high, sent = self.crest,self.sent
        super().new_cycle(d)
        values = super().mark(d-DAY)
        core = self.floor + values["invested"] + values["unlocked"]
        self.resets[d.isoformat()] = dict(prior_high=high,recovered=ORIGINAL+self.closed["G"],sweep=self.sent-sent,
                                          locked=self.floor,budget=self.available["G"],pre_buy_core=core,
                                          growth_share=self.available["G"]/(self.available["G"]+core))


def annual(rows, record):
    period = record["period"]
    schedule = {"first12":(0,12),"next4":(12,16),"first16":(0,16),"after_first12":(12,78),
                "after_first16":(16,78),"first48":(0,48),"next30":(48,78)}
    schedule.update({str(2020+i):(12*i,min(78,12*(i+1))) for i in range(7)})
    a,b = schedule[period]
    batch = rows[a:b]
    start,end = batch[0],batch[-1]
    opening = rows[a-1]["economic"] if a else ORIGINAL
    delta = end["economic"]-opening
    return dict(start=start["month"],end=end["month"],months=b-a,opening=opening,economic=end["economic"],
                change=delta,average=delta/(b-a),paid=end["paid"]-(rows[a-1]["paid"] if a else 0),
                closing_liquid=end["liquid"],locked=end["locked"],growth=end["growth"],invested=end["invested"],
                losses=sum(r["change"]<0 for r in batch),target_months=sum(r["change"]>=4000 for r in batch),
                worst_month=min(r["change"] for r in batch),target_met=int(delta>=4000*(b-a)))


def tally(j,r,rows):
    best = max(rows,key=lambda x:x["change"])
    worst = min(rows,key=lambda x:x["change"])
    month_dd = D(0)
    peak = ORIGINAL
    for row in rows:
        peak = max(peak,row["economic"])
        month_dd = max(month_dd,1-row["economic"]/peak)
    return dict(final=r["final"],economic=r["economic"],net=r["net"],mean=r["net"]/78,shortfall=312000-r["net"],
           locked=r["locked"],swept=j.sent,paid=j.taken,full_payments=sum(v==4000 for d,v in j.payouts),
           positive_payments=len(j.payouts),growth_final=rows[-1]["growth"],core_unlocked_final=rows[-1]["unlocked"],
           first_transfer=j.transfers[0][0] if j.transfers else None,transfers=len(j.transfers),fees=j.fees,
           buys=r["buys"],closures=r["sales"],losses=sum(x["change"]<0 for x in rows),
           months_ge_4000=sum(x["change"]>=4000 for x in rows),worst_month=worst["month"],worst=worst["change"],
           best_month=best["month"],best=best["change"],without_best_net=r["net"]-best["change"],
           drawdown_pct=100*r["drawdown"],month_dd_pct=100*month_dd,peak=r["peak"],trough=r["trough"],
           peak_value=j.closes[r["peak"]]["economic"],trough_value=j.closes[r["trough"]]["economic"],
           worst_dollars=r["worst_dollars"],lowest_liquid=min(x["liquid"] for x in j.closes.values()),
           below_principal_days=r["below_initial"],growth_dd_pct=r["growth_dd"]*100,
           first_core_lot_dd_pct=100*r["first_lot_dd"] if r["first_lot_dd"]!="" else None,
           max_coin_pct=100*r["peak_coins"])


def run():
    freeze()
    receipt = json.loads((LEAD/"Receipt.json").read_text())
    for name,h in receipt["sha256"].items():
        require(digest(HERE.parents[2]/name)==h,"lead result drift")
    findings = json.loads((LEAD/"Findings.json").read_text())
    prior,_ = load()
    mk = Market()
    runs = {}
    long = {}
    resets = {}
    # Compute Keep before peer differences. The previous checker tried Hold first.
    for key,period in sorted(scenarios(mk),key=lambda entry: entry[0][1] != "Keep"):
        s,p,c = key
        j = Observe(key,mk)
        r, rows = j.run(period)
        r["swept"] = j.sent
        runs[key] = r
        resets.update({(*key,d):v for d,v in j.resets.items()})
        if s=="Long":
            long[(p,c)] = rows
            actual = findings["continuous"][c][p]
            compare("continuous",key,actual,tally(j,r,rows))
            compare("assets",key,actual["net_by_asset"],j.by_asset)
            compare("differences",key,actual["difference"],
                {"Keep":r["net"]-runs[("Long","Keep",c)]["net"],
                 **{b:r["economic"]-D(prior[("Long",b,c)][-1]["economic"]) for b in ("Mix","Index")}})
            if p=="Split":
                seq = [dict(day=d,transfer=v["sweep"],locked=v["locked"],budget=v["budget"],
                            growth_pct=100*v["growth_share"]) for d,v in j.resets.items() if v["sweep"]>0]
                for item,expected in zip(findings["growth_sweeps"][c],seq,strict=True):
                    compare("published_transfers",c,item,expected)
        elif s in ("Early","Late"):
            compare("separate",key,findings["separate_starts"][c][s][p],
                    dict(final=r["final"],net=r["net"],mean=r["net"]/len(rows),drawdown_pct=100*r["drawdown"]))
    for p,c in long:
        selected = [(s,r) for (s,method,rate),r in runs.items() if method==p and c==rate and s[0].isdigit()]
        carried = [sum(month["change"] for month in long[p,c][i:i+12]) for i in range(67)]
        ranked = sorted(selected,key=lambda pair:pair[1]["net"])
        def count_wins(method):
            return sum(r["economic"] > D(prior[(s,method,c)][-1]["economic"]) for s,r in selected)
        expected = dict(count=len(ranked),met=[s for s,r in selected if r["net"]>=48000],
                  carried_met=sum(x>=48000 for x in carried),lost=sum(r["net"]<0 for s,r in ranked),
                  median_net=ranked[33][1]["net"],best=ranked[-1][0],best_net=ranked[-1][1]["net"],
                  worst=ranked[0][0],worst_net=ranked[0][1]["net"],beat_mix=count_wins("Mix"),beat_spy=count_wins("Index"),
                  beat_keep=sum(r["net"]>runs[(s,"Keep",c)]["net"] for s,r in selected),
                  any_sweep=sum(r["swept"]>0 for s,r in selected),
                  smaller_dd_than_keep=sum(r["drawdown"]<runs[(s,"Keep",c)]["drawdown"] for s,r in selected))
        compare("fresh",(p,c),findings["fresh_12_months"][c][p],expected)
    with (LEAD/"Resets.csv").open(encoding="utf-8-sig", newline="") as f:
        for item in csv.DictReader(f):
            key = tuple(item[x] for x in ("span","policy","cost","day"))
            compare("resets",key,item,resets.pop(key),"0.00000001")
    require(not resets,"missing reset")
    with (LEAD/"Yearly.csv").open(encoding="utf-8-sig",newline="") as f:
        seen = set()
        for item in csv.DictReader(f):
            k = item["policy"],item["cost"],item["period"]
            require(k not in seen,"duplicate period")
            seen.add(k)
            compare("yearly",k,item,annual(long[k[:2]],item))
    require(len(seen)==196 and checks["resets"]==21000,"coverage")
    output = dict(export_digest=digest(LEAD/"Receipt.json"),code=digest(Path(__file__)),reset_rows=3000,
                  period_rows=len(seen),compared=checks,failures=len(differences),examples=differences[:10])
    print(output)
    persist(HERE/("ExportDifferences.json" if differences else "Exports.json"),output)
    require(not differences,"unreconciled exports")


if __name__ == "__main__":
    run()
