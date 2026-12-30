"""Offline reconstruction from the one authorized opening packet, then comparison."""
from decimal import Decimal as D
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
PAPER=HERE.parent
OP=PAPER.parents[1]/"operator"/"paper"
ENTRY="eafc7dce88e505e5bc7503057a352386628a2a67bfddb410e6d5f6d6efee2379"
FIRST="d4bb24d6a60e57724a34b5a375b3f15e09b247bad03e7a5adf5f14f6f1d6b1d9"
SELECTION="299545453c6ecaeaf7c8c16792bfabc91c87d2e9851aa9afd9c37ffd67b324c7"
REASONS={"pass":"passes screen","too old for paper":"over 5 seconds",
         "spread over 25 bps":"over 25 bp","old":"old",
         "instrument under review":"instrument under review"}


def checked(path,digest):
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==digest, path.name
    return raw


def rounded(ratio):
    # Integer round-to-nearest hundredth, ties to even, independent of Decimal context.
    p=Fraction(ratio)*100
    floor,remainder=divmod(p.numerator,p.denominator)
    if 2*remainder>p.denominator or 2*remainder==p.denominator and floor%2:
        floor+=1
    return f"{floor//100}.{floor%100:02d}"


def opening():
    for name,digest in json.loads((PAPER/"Seals.json").read_bytes()).items():
        checked(PAPER/name,digest)
    r=run_path(str(PAPER/"receipt.py"))
    blob=checked(OP/"Entry.json",ENTRY)
    source=r["decode"](blob)["quote_page"]["quotes"]
    summary,screen=r["read_sealed"]("entry")
    initial=json.loads(checked(HERE/"Independent.json",FIRST))
    assert summary==initial["summary"] and summary["packet_sha256"]==ENTRY
    assert initial["as_read"]=="2026-12-30T17:38:30+00:00"
    assert sorted(source)==sorted(initial["rows"])==list(r["Q"]["SYMBOLS"])
    for symbol,row in screen["rows"].items():
        snapshot=initial["rows"][symbol]
        assert row|dict(ap=str(source[symbol]["ap"]),bp=str(source[symbol]["bp"]))==snapshot
        assert source[symbol]["ax"]==source[symbol]["bx"]=="V"
        assert source[symbol]["c"]==["R"]
        assert source[symbol]["z"]=={"TEVA":"A","SPY":"B","VNQ":"B"}.get(symbol,"C")
        for side in ("as","bs"):
            assert type(source[symbol][side]) is int and 1<=source[symbol][side]<=10**9
    assert summary["spread_order"]==["AAPL","NVDA","AMZN","GOOGL","MSFT"]
    assert summary["counts"]=={"pass":5,"old":7,"too old for paper":4,
                                "spread over 25 bps":2,"instrument under review":3}
    stale_cross={s for s,q in initial["rows"].items() if q["status"]=="too old for paper"
                 and Fraction(q["spread_bps_exact"])>25}
    assert stale_cross=={"AMD","ESLT","QNME","RAVE"}
    return initial,r


def compare(first,r):
    # Only after all raw clock, identity and ordering checks have succeeded.
    s=r["decode"](checked(OP/"Selection.json",SELECTION))
    a=first["summary"]
    assert s["mode"]=="entry" and s["observation_sha256"]==ENTRY
    assert s["research_only"] is True and type(s["orders"]) is int and not s["orders"]
    assert s["seen"]==a["observed_utc"]
    assert s["requested"]==s["received"]==a["roster"]==a["received"]==21
    assert s["recent"]==sum("spread_bps_exact" in row for row in first["rows"].values())==11
    assert s["counts"]=={REASONS[k]:v for k,v in a["counts"].items()}
    assert s["passed"]==a["spread_order"] and s["picks"]["all"]==a["minimum_spread"]
    assert [row["symbol"] for row in s["rows"]]==list(r["Q"]["SYMBOLS"])
    different_text=[]
    side_count=0
    for row in s["rows"]:
        q=first["rows"][row["symbol"]]
        assert row["accepted"] is (q["status"]=="pass")
        assert row["reason"]==REASONS[q["status"]]
        assert row["age_ms"]==q["age_ns"]//10**6
        assert r["ns"](row["source_utc"])==r["ns"](q["source_utc"])
        if row["source_utc"]!=q["source_utc"]:
            different_text.append(row["symbol"])
        if "spread_bps_exact" in q:
            assert D(row["bid"])==D(q["bp"]) and D(row["ask"])==D(q["ap"])
            assert row["spread_bps"]==rounded(q["spread_bps_exact"])
            side_count+=2
        else:
            assert row["ask"] is row["bid"] is row["spread_bps"] is None
        if row["accepted"]:
            assert row["bid_size"]==q["bid_units"] and row["ask_size"]==q["ask_units"]
    assert different_text==["LGHL","ONCY"] and side_count==22
    return side_count


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    for name,digest in json.loads((HERE/"Seals.json").read_bytes()).items():
        assert (HERE/name).resolve().is_relative_to(HERE)
        checked(HERE/name,digest)
    first,r=opening()
    second=run_path(str(HERE/"critic/check.py"))["run"]()
    assert second["sha256"]==ENTRY and second["received"]==21 and second["eligible"]==5
    assert second["counts"]==first["summary"]["counts"]
    assert second["order"]==first["summary"]["spread_order"]
    assert second["eligibility"]=={s:q["status"] for s,q in first["rows"].items()}
    assert second["market_clock_age_ns"]==first["summary"]["provider_age_at_quote_ns"]
    caps=run_path(str(HERE/"months/check.py"))["run"]()
    assert caps["entry_sha256"]==ENTRY
    assert caps["raw_integer_sizes"]==42 and caps["budget_limited_count"]==10
    assert len(caps["size_limited"])==8
    for s in first["summary"]["spread_order"]:
        q=first["rows"][s]
        assert s not in caps["size_limited"]
        assert caps["cap_microshares"][s]==3_900_000_000//Fraction(q["ap"])
    side_count=compare(first,r)
    return dict(passed=first["summary"]["spread_order"],received=21,recent=11,
                rows_matched=21,displayed_price_sides_matched=side_count,
                raw_sides_reconstructed=42,under_review=3,identity_mismatches=0,
                research_only=True,orders=0)


if __name__=="__main__":
    def offline(event,args):
        if event.startswith(("socket.","subprocess.")) or event=="os.system":
            raise RuntimeError("offline only")
    sys.addaudithook(offline)
    print(json.dumps(run(),sort_keys=True))
