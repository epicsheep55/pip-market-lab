"""Reuse the specifically named prior BTC, ETH and BNB control. No repricing."""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parents[4]/"teams/creative_patience"


def subset(source):
    with (PREVIOUS/source).open(encoding="utf8",newline="") as f:
        for row in csv.DictReader(f):
            if row["mode"]=="Hold" and row.get("basket","BNB+BTC+ETH")=="BNB+BTC+ETH":
                yield row["window"]+"_"+row["cost"],row


def read():
    account = dict(subset("Accounts.csv"))
    feasible = dict(subset("Screen.csv"))
    sales = list(subset("Assets.csv"))
    assert set(account)==set(feasible)=={"early_standard","early_stress","later_standard","later_stress"}
    published = {}
    for key,row in account.items():
        actual = feasible[key]
        assert int(actual["rejected"])==3 and int(actual["sales"])==0 and int(actual["final"])==8_000_000
        net = {r["ticker"]:int(r["net"]) for k,r in sales if k==key}
        assert set(net)=={"BNB","BTC","ETH"} and int(row["sales"])==3
        assert int(row["below_min_buys"])==3 and not int(row["missing"]) and not int(row["unpriced_exits"])
        assert sum(net.values())==int(row["net"])==int(row["final"])-8_000_000
        assert max(net.values())==int(row["best_gain"])==net["BNB"]
        assert sum(net.values())-max(net.values())==int(row["without_best"])
        assert int(row["gross"])-int(row["costs"])==int(row["net"])
        published[key]={n:int(row[n]) for n in ("final","net","costs","without_best","below_min_buys","below_min_sales")}
        published[key].update(screen_sales=0,screen_final=int(actual["final"]))
    return dict(unit="USD millionths assuming USDT at par",previous="PIP-178 Hold",comparisons=published)
