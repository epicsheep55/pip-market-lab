"""Post-result challenge. Observe the unchanged dollar ledger and close it at each year end."""
from collections import defaultdict
import itertools
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rebuild import HOME, CHARGES, check, encode, load, plans, run, save, sha, sheet
from match import BASE, REBUILT, rows, verify


class Ratio:
    def __init__(self, value, bucket):
        self.value, self.bucket = value, bucket

    def __rmul__(self, start):
        end = start * self.value
        self.bucket.append(end-start)
        return end


class Instrument(float):
    def __new__(cls, v, bucket):
        item = super().__new__(cls, v)
        item.bucket = bucket
        return item

    def __truediv__(self, prior):
        return Ratio(float(self)/float(prior), self.bucket)


def account_gains(prices, groups, name, targets, cost, ledger):
    used = set().union(*(set(w) for w in targets.values()))
    effects = defaultdict(list)
    marked = {day: {symbol:Instrument(prices[day][symbol],effects[day[:4],symbol])
                    for symbol in used if symbol in prices[day]} for block in groups for day in block}
    final, path = run(groups,marked,name,targets,cost,"retain")
    check(all(float(ledger[name,cost,row["month"]]["closing"]) == row["closing"] for row in path),
          "different dollar account")
    opening = 40000.
    reserve = 0.
    series = []
    for year in map(str,range(2016,2027)):
        sample = [g for g in groups if g[0][:4] <= year]
        stop, settled = run(sample,prices,name,targets,cost,"retain")
        actual = [m for m in path if m["month"][:4] == year]
        check(abs(stop["cash"] - actual[-1]["closing"]) < 1e-6, "settlement value")
        charged = math.fsum(m["fees"] for m in actual)
        # At the earlier liquidation date, exit charges appear only in the final month's extra expenses.
        next_reserve = settled[-1]["fees"] - actual[-1]["fees"]
        check(next_reserve >= 0. and (year != "2026" or next_reserve == 0.), "exit charge")
        dollars = {s: math.fsum(effects[year,s]) for s in sorted(used) if effects[year,s]}
        trades = {s: len(effects[year,s]) for s in dollars}
        net = stop["cash"]-opening
        gross = math.fsum(dollars.values())
        residue = net - (gross-charged+reserve-next_reserve)
        check(abs(residue) < 1e-5, "cash break")
        series.append(dict(strategy=name, cost=cost, year=year, opening=opening, closing=stop["cash"], net=net,
                           gross=gross, effects=dollars, sessions_with_exposure=trades, fees=charged,
                           prior_exit_reserve=reserve, exit_reserve=next_reserve, residual=residue))
        opening, reserve = stop["cash"], next_reserve
    check(opening == final["cash"], "closing")
    return series


def main():
    check(sha(HOME/"Rebuilt.json") == REBUILT, "rebuild receipt")
    ref = json.loads((HOME/"Rebuilt.json").read_bytes())
    check(sha(HOME/"rebuild.py") == ref["code"] and sha(HOME/"Months.csv") == ref["outputs"]["Months"], "changed files")
    prices, universe, _ = load()
    _, weights = plans(prices, universe)
    dates = [d for d in prices if "2016-01" <= d < "2026-07"]
    months = [list(g) for _,g in itertools.groupby(dates,key=lambda d:d[:7])]
    source = rows(HOME/"Months.csv")
    ledger = {(r["strategy"], r["cost"], r["month"]):r for r in source if r["mode"] == "retain"}
    observed = [r for key in ["wide","eight"] for charge in CHARGES
                for r in account_gains(prices,months,key,weights[key],charge,ledger)]
    check(len(observed) == 66, "coverage")
    def value(key,m):
        return float(ledger[key,"standard",m]["closing"])
    pairs = {g[0][:7]:value("wide",g[0][:7])-value("eight",g[0][:7]) for g in months}
    pay = [r for r in source if (r["strategy"],r["cost"],r["mode"]) == ("wide","standard","pay")]
    exceptional = [{k:round(float(r[k]),2) if k != "month" else r[k] for k in ("month","opening","net","paid","closing")}
                   for r in pay if float(r["net"]) >= 4000]
    for r in pay:
        surplus = max(0.,float(r["opening"])+float(r["net"])-40000.)
        check(math.floor(100*min(4000.,surplus)) == round(float(r["paid"])*100), "payout")
    receipt = verify(BASE,False)
    draws = rows(BASE/"Draws.csv")
    problem = [r for r in draws if "CB" in r["y2016"].split("+")]
    affected = dict(cb_2016=len(problem), draws=len(draws), cb_2016_above_wide=sum(float(r["cash"]) > value("wide","2026-06")
                   for r in problem), other_draws_above_wide=sum(float(r["cash"]) > value("wide","2026-06")
                   for r in draws if "CB" not in r["y2016"].split("+")))
    probe = dict(rebuild=REBUILT, lead=receipt, baseline=sha(HOME/"Extension.json"), code=sha(Path(__file__)),
                 plan=sha(HOME.parent/"Breakdown.md"), checked_accounts=len(observed),
                 largest_unreconciled_dollar= max(abs(r["residual"]) for r in observed),
                 wide_ahead=[m for m,v in pairs.items() if v > 0], gap_dec_2025=pairs["2025-12"],
                 gap_jun_2026=pairs["2026-06"], change_in_gap=pairs["2026-06"]-pairs["2025-12"],
                 both_ex_nvda_difference=value("wide_no_nvda","2026-06")-value("prior_no_nvda","2026-06"),
                 wide_ex_nvda_less_unmodified_eight=value("wide_no_nvda","2026-06")-value("eight","2026-06"),
                 pay_gains_at_least_4000=exceptional, pay_closes_under_principal=sum(float(r["closing"]) < 40000 for r in pay),
                 pay_zero=sum(float(r["paid"]) == 0 for r in pay), random=affected, contributions=observed)
    print("attribution", save("Attribution.json",encode(probe)))
    print({k:v for k,v in probe.items() if k != "contributions"})
    print([r for r in observed if r["year"] == "2026" and r["cost"] == "standard"])


if __name__ == "__main__":
    main()
