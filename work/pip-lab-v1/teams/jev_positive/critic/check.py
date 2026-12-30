"""Check only published synthetic closed trips. Aggregate only, no retrieval of live data."""

import hashlib
import json
import urllib.request
from datetime import UTC, datetime
from decimal import Decimal as D


FILES = [
    ("2026-10-05-final", 38, "65bdfc91877112099cf8764fe1b363da3930c0b1d4195d71fe671d1625f33fb1"),
    ("2026-10-06-pre-fix", 137, "c570babeb5285226c036ee227e6efd56f2b368f89d6ccface5503a2763fda508"),
]
root = "https://raw.githubusercontent.com/CryptoCT01/jev-pulse/main/logs/run-"
quant = D("0.000000001")


def amount(x):
    return str(D(x).quantize(quant))


def utc(x):
    return datetime.fromtimestamp(x / 1000, UTC).isoformat()


def load(key, n, digest):
    url = root + key + "/trips.jsonl"
    req = urllib.request.Request(url, headers={"Accept":"text/plain","User-Agent":"Mozilla/5.0 (compatible; public research)"})
    with urllib.request.urlopen(req,timeout=15) as response:
        assert response.url == url
        data = response.read(200000)
    assert hashlib.sha256(data).hexdigest() == digest
    rows = [json.loads(line,parse_float=D) for line in data.splitlines()]
    assert len(rows)==n
    assert len({(r["symbol"],r["opened_ms"],r["ts_ms"]) for r in rows}) == n
    assert all(0 < r["opened_ms"] <= r["ts_ms"] for r in rows)
    assert all(x["ts_ms"] <= y["ts_ms"] for x,y in zip(rows,rows[1:]))
    for r in rows:
        assert r["symbol"] in {s+"USDT" for s in ("BTC","ETH","SOL","DOGE","LTC","LINK","XAG","XAU")}
        assert r["entry_liq"] == "taker" and r["exit_liq"] in ("maker","taker")
        assert r["side"] in ("long","short")
        gross = (r["exit"] - r["entry"]) * r["qty"] * (1 if r["side"]=="long" else -1)
        full = (r["entry"]*6 + r["exit"]*(6 if r["exit_liq"]=="taker" else 2))*r["qty"]/10000
        after = full/2
        reconstructed = gross - after - r["funding"]
        assert max(abs(a-b) for a,b in [
            (r["gross"],gross),(r["fee_full"],full),(r["rebate"],after),
            (r["fee_open_net"]+r["fee_close_net"],after),(r["pnl"],reconstructed)
        ]) < quant
        r["crypto"] = r["symbol"] not in ("XAUUSDT","XAGUSDT")
    return rows


def summary(rows):
    gross = sum(r["gross"] for r in rows)
    net = sum(r["pnl"] for r in rows)
    saved = sum(r["rebate"] for r in rows)
    return {"trips":len(rows),"wins":sum(r["pnl"]>0 for r in rows),
            "gross":amount(gross),"net_fees":amount(sum(r["fee_open_net"]+r["fee_close_net"] for r in rows)),
            "funding_expense":amount(sum(r["funding"] for r in rows)),
            "net":amount(net),"net_list":amount(net-saved),
            "net_without_best":amount(net-max((r["pnl"] for r in rows),default=0))}


def report(key, n, digest):
    rows = load(key,n,digest)
    result={"sha256":digest,"earliest_open":utc(min(r["opened_ms"] for r in rows)),
            "first_close":utc(rows[0]["ts_ms"]),"last_close":utc(rows[-1]["ts_ms"]),
            "all":summary(rows)}
    for family,flag in (("all",None),("crypto",True),("metals",False)):
        selected=[r for r in rows if flag is None or r["crypto"] == flag]
        result[family] = summary(selected)
        for side in ("long","short"):
            result[family+"_"+side] = summary([r for r in selected if r["side"]==side])
    result["by_symbol"]={s:summary([r for r in rows if r["symbol"]==s]) for s in sorted({r["symbol"] for r in rows})}
    if n == 38:
        result["first_31"]=summary(rows[:31])
        result["close_31"]=utc(rows[30]["ts_ms"])
        result["close_32"]=utc(rows[31]["ts_ms"])
        result["first_loss"]=utc(next(r["ts_ms"] for r in rows if r["pnl"]<0))
        for m in (25,26,27):
            cutoff=int(datetime(2026,10,5,13,m,tzinfo=UTC).timestamp()*1000)
            result["before_132"+str(m-20)]=summary([r for r in rows if r["ts_ms"]<cutoff])
    return result


print(json.dumps({x[0]:report(*x) for x in FILES},indent=2))
