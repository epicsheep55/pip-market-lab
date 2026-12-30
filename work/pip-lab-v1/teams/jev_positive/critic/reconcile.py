"""Pair the 81 synthetic competition fills by symbol and verify 38 closures."""

import hashlib
import json
from datetime import datetime, UTC
from decimal import Decimal as D
from pathlib import Path
from urllib.request import Request, urlopen


URL = "https://raw.githubusercontent.com/CryptoCT01/jev-pulse/44c52d4b7d2b4012daea613f1d39cf67b038e981/logs/run-2026-10-05-final/fills.jsonl"
SHA = "041fa0de81845308ca7f1f515c5fb5b4be1b9b816714e03aee8da2a57d81955a"
summary = json.loads(Path(__file__).with_name("Counts.json").read_text(encoding="ascii"))["2026-10-05-final"]


def stamp(h, m):
    return int(datetime(2026, 10, 5, h, m, tzinfo=UTC).timestamp()*1000)


def amt(x):
    return format(D(x).quantize(D("0.000000001")),"f")


def audit(rows):
    active = {}
    completed = []
    for fill in rows:
        assert fill["liq"] in ("taker","maker") and fill["side"] in ("buy","sell")
        symbol = fill["symbol"]
        amount = fill["qty"] * fill["px"]
        cost = amount * (6 if fill["liq"] == "taker" else 2) / 10000
        gross = D(0)
        if fill["reason"] == "jev_entry":
            assert symbol not in active
            active[symbol] = fill
            assert len(active)<=5
        else:
            first = active.pop(symbol)
            assert first["side"] != fill["side"] and first["qty"] == fill["qty"]
            gross = (fill["px"]-first["px"])*first["qty"]*(1 if first["side"]=="buy" else -1)
            completed.append((symbol,first["side"],gross,first["fee_net"]+fill["fee_net"]))
        assert max(abs(x - y) for x,y in ((fill["fee_full"],cost),(fill["fee_net"],cost/2),
                    (fill["rebate"],cost/2),(fill["gross"],gross),(fill["net"],gross-cost/2)))<D("1e-9")
    open_fee = sum(r["fee_net"] for r in active.values())
    total_fees = sum(r["fee_net"] for r in rows)
    gross = sum(r[2] for r in completed)
    cash_before_funding = gross-total_fees
    assert amt(open_fee+sum(r[3] for r in completed))==amt(total_fees)
    return dict(fills=len(rows), round_trips=len(completed), opens=len(active),
                gross=amt(gross), total_fees=amt(total_fees), unclosed_fees=amt(open_fee),
                closed_fees=amt(total_fees-open_fee), cash_change_before_funding=amt(cash_before_funding))


with urlopen(Request(URL,headers={"Accept":"text/plain","User-Agent":"Mozilla/5.0 (compatible; public research)"}),timeout=15) as response:
    assert response.url==URL
    raw=response.read(50000)
assert hashlib.sha256(raw).hexdigest()==SHA
rows=[json.loads(s,parse_float=D) for s in raw.splitlines()]
assert len(rows)==81 and all(a["ts_ms"]<=b["ts_ms"] for a,b in zip(rows,rows[1:]))
early=audit([f for f in rows if f["ts_ms"]<stamp(13,25)])
assert early==audit([f for f in rows if f["ts_ms"]<stamp(13,27)])
last=audit(rows)
for row,summary_key in ((early,"first_31"), (last,"all")):
    common=summary[summary_key]
    assert row["round_trips"]==common["trips"] and row["gross"]==common["gross"]
    assert row["closed_fees"]==common["net_fees"]
    cash=D(row["cash_change_before_funding"])-D(common["funding_expense"])
    assert amt(cash)==amt(D(common["net"])-D(row["unclosed_fees"]))
    row["cash_change_after_reported_closed_funding"]=amt(cash)
assert D(last["cash_change_after_reported_closed_funding"]).quantize(D("0.0001"))==D("3.5331")
marked = D("0.6087")
print(json.dumps(dict(sha256=SHA, through_1325_UTC=early, through_export=last,
    mark_gain_per_export=str(marked),
    unclosed_mark_inferred=amt(marked-D(last["cash_change_after_reported_closed_funding"])),
    change_list_fees_unchanged_fills=amt(marked-D(last["total_fees"])),
    cost_per_hour_equal_to_mark_gain=amt(marked*3600/20996)),indent=2))
