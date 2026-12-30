"""PIP-601. Read-only decomposition for the fixed panel alone."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
FORWARD=HERE.parent/"forward"/"check.py"
SOURCE=HERE.parents[1]/"operator"/"paper"/"forward"
PLAN="332e467a8d7d156ea0dada7eb2448a8e4d318c7bed876e319acd1ad7e942abd3"
CHECKER="759b374f3d864c32d404efc9d0c21e930236d1794246a2822835fd99ebcba7f7"
PROTOCOL="252ea0328e0da4868bc4c9eb5073691d5b21c852e7c827f0df8f3cc3e1f02d04"
FIRST={
    "a1":"e284514a6a17a03c8cdaf6be5d23194868373efda06d205661ee2fde076d5e02",
    "a2":"e022c43a40a4a72900f25a2de3769f92411e4e4efe480e80a8f838f83dabaef7",
    "b1":"f613c9f951fffd386bce67e679046450badf03f2206ebe51478dd2b9e6fc726e",
    "b2":"bd4d8e02de149f03a98810ba75db3158d2129787c3ddfc83929fd659831e2856",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


require(sha256(FORWARD.read_bytes()).hexdigest()==CHECKER,"Changed timing checker")
guard=run_path(str(FORWARD))
money=guard["money"]
SYMBOLS=guard["FIXED"]
FEES=guard["FEES"]


def unique(items):
    require(len(items)==len(dict(items)),"duplicate key")
    return dict(items)


def load(first_four):
    require(sha256((SOURCE/"Plan.md").read_bytes()).hexdigest()==guard["PLAN"],"Changed study plan")
    require(sha256((HERE/"Plan.md").read_bytes()).hexdigest()==PLAN,"Changed attribution plan")
    frames={}
    hashes={}
    for slot in (FIRST if first_four else guard["CLOCK"]):
        path=SOURCE/(slot+".json")
        if not path.is_file():
            continue
        raw=path.read_bytes()
        digest=sha256(raw).hexdigest()
        require(slot not in FIRST or FIRST[slot]==digest,"Changed prior receipt "+slot)
        doc=json.loads(raw,parse_float=Decimal,object_pairs_hook=unique)
        frames[slot]=doc
        hashes[slot]=digest
    return frames,hashes


def screen(slot, doc):
    packet,reason=guard["frame"](slot,doc)
    if reason is None and not (doc.get("protocol")==PROTOCOL and doc.get("feed")=="iex"
                              and doc.get("currency")=="USD"):
        return None,"study_mismatch"
    return packet,reason


def quote(packet, why, ticker, after=None):
    if why:
        return None,why
    raw=packet[2].get(ticker)
    if not isinstance(raw,dict):
        return None,"absent_quote"
    if raw.get("c") in (None,[]):
        return None,"condition_unverified"
    if raw.get("c")!=["R"] or raw.get("z")!="C":
        return None,"condition_or_tape"
    return guard["price"](packet,ticker,after)


def legs(entry,exit):
    """Each call represents only one complete ticket, with no price substitution."""
    ask,bid=entry
    later_ask,later_bid=exit
    q=F(1)/ask
    initial=(ask+bid)/2
    later=(later_ask+later_bid)/2
    before=q*(later-initial)
    opening=q*(ask-initial)
    closing=q*(later-later_bid)
    gross=q*later_bid
    require(opening>0 and closing>0 and before-opening-closing==gross-1,"spread identity")
    components=dict(midpoint=before,opening_half=opening,closing_half=closing,
                    spread=opening+closing,quoted_change=gross-1)
    rates={}
    for bps in FEES:
        paid=F(bps,10_000)
        sale_fee=paid*gross
        net=before-opening-closing-paid-sale_fee
        direct=guard["cash"](ask,later_bid,bps)
        require(net==direct["net"] and net==direct["ending_cash"]-8 and
                sale_fee==direct["sale_fee_paid"],"cash identity")
        rates[bps]=dict(entry_charge=paid,exit_charge=sale_fee,charges=paid+sale_fee,net=net)
    return components,rates


def subtotal(items):
    if not items:
        return None
    components={key:sum((t[0][key] for t in items),F()) for key in items[0][0]}
    require(components["midpoint"]-components["spread"]==components["quoted_change"],
            "aggregate midpoint")
    output={key:money(value) for key,value in components.items()}
    output["per_side_bps"]={}
    for bps in FEES:
        rates=[i[1][bps] for i in items]
        total={key:sum((r[key] for r in rates),F()) for key in rates[0]}
        require(components["quoted_change"]-total["charges"]==total["net"] and
                total["entry_charge"]+total["exit_charge"]==total["charges"],"aggregate cost")
        output["per_side_bps"][str(bps)]=dict(
            **{key:money(amount) for key,amount in total.items()},
            positives=sum(r["net"]>0 for r in rates),
            flats=sum(r["net"]==0 for r in rates),
            negatives=sum(r["net"]<0 for r in rates))
    return output


def panel(records,expected):
    require(len(records)==expected,"coverage")
    priced=[r["value"] for r in records if r["status"]=="priced"]
    counts=Counter(r["status"] for r in records)
    report=subtotal(priced)
    return dict(required=expected,priced=len(priced),unpriced_exit=counts["open"],
                missing_entry=counts["no_entry"],pending=counts["pending"],
                failures=dict(Counter(r["reason"] for r in records if r["reason"])),
                open_entry_charges_usd={str(b):money(F(b*counts["open"],10000)) for b in FEES},
                priced_subset_usd=report,all_required_usd=report if len(priced)==expected else None)


def evaluate(snapshots, first_four=False):
    require(type(snapshots) is dict and set(snapshots)<=set(FIRST if first_four else guard["CLOCK"]),
            "unknown slot")
    intervals={}
    records=[]
    for block in "abc":
        a,b=block+"1",block+"2"
        e,why_in=screen(a,snapshots.get(a))
        l,why_out=screen(b,snapshots.get(b))
        if e and l and not guard["gap"](e[0],l[0]):
            why_out="receipt_gap"
        for ticker in SYMBOLS:
            if first_four and block=="c":
                records.append(dict(status="pending",reason=None,value=None))
                continue
            entry,reason=quote(e,why_in,ticker)
            exit=None
            if entry:
                exit,reason=quote(l,why_out,ticker,e[0])
            records.append(dict(status="no_entry" if not entry else "open" if not exit else "priced",
                                reason=reason,value=legs(entry,exit) if exit else None))
        intervals[block]=panel(records[-4:],4)
    return dict(research_only=True,exploratory=True,orders=0,actual_fills=0,actual_commission=None,
                scope="fixed_only",capped_cash_usd=money(8),capped_purchases=0,news_pairs_included=0,
                decimal_places=9,receipt_count=len(snapshots),intervals=intervals,
                fixed=panel(records,12))


def run(first_four=False):
    raw,pins=load(first_four)
    return dict(evaluate(raw,first_four),file_sha256=pins)


if __name__=="__main__":
    if sys.argv[1:] not in (["--first-four"],["--retained"]):
        raise SystemExit("Use --first-four to reproduce the partial result or --retained for six slots")
    print(json.dumps(run(sys.argv[1]=="--first-four"),allow_nan=False,sort_keys=True))
