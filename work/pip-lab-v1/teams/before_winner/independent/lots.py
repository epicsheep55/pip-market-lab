"""Independent entry-only whole-share sensitivity. No trade data or orders."""
import csv
import json
from hashlib import sha256
from reproduce import K, Q, R, BASE, native, UNIVERSE


def main():
    opening={}
    for r in csv.DictReader((BASE/"Opening.csv").open(encoding="ascii")):
        opening[r["opening_ticker"]]=Q(r["nav_usd_2023_10_31"])
    assert sorted(opening)==sorted(UNIVERSE)
    inputs={r["ticker"]:Q(r["nav_2023_10_31"]) for r in csv.DictReader((BASE.parent/"OpeningNAV.csv").open(encoding="utf-8-sig"))}
    assert inputs==opening
    checked={}
    summaries=[]
    for dollars in (Q(8),K):
        for bp in (0,10,50):
            after=1-Q(bp,10000)
            pieces=[]
            for name,nav in opening.items():
                unspent=dollars/16
                shares=0
                unit=nav/after
                while unspent>=unit:
                    unspent-=unit
                    shares+=1
                assert 0<=unspent<unit
                market=shares*nav
                fees=shares*unit-market
                assert market+fees+unspent==dollars/16
                first=market*R[name][0]
                final=first*R[name][1]
                row=dict(nav=nav,shares=shares,equity=market,fee=fees,cash=unspent,
                         one_year=unspent+first*after,two_years=unspent+final*after)
                checked[dollars,bp,name]=row
                pieces.append(row)
            summary=dict(amount=dollars,bps_side=bp,funds_entered=sum(r["shares"]>0 for r in pieces))
            for field in ("equity","fee","cash","one_year","two_years"):
                summary[field]=sum(r[field] for r in pieces)
            assert summary["fee"]+summary["equity"]+summary["cash"]==dollars
            summaries.append(summary)
    paired=list(csv.DictReader((BASE.parent/"Sizing.csv").open(encoding="utf-8-sig")))
    assert len(paired)==len(checked)==96
    diffs=[]
    for r in paired:
        expected=checked.pop((Q(r["amount"]),int(r["bps_side"]),r["ticker"]))
        diffs.extend(abs(Q(r[k])-v) for k,v in expected.items())
    assert not checked
    s=json.loads((BASE.parent/"Sizing.json").read_text(encoding="utf-8-sig"),parse_float=Q)
    assert s["low"]==min(opening.values()) and s["high"]==max(opening.values())
    assert s["one_of_each"]==sum(opening.values())
    assert s["no_market_prices"] and s["date"]=="2023-10-31"
    for a,b in zip(summaries,s["cases"],strict=True):
        diffs.extend(abs(b[k]-v) for k,v in a.items())
    assert max(diffs)<=Q(1,2_000_000)
    assert all(sha256((BASE.parent/f).read_bytes()).hexdigest()==v for f,v in s["hashes"].items())
    out=dict(result="match",rows=96,max_abs_difference=max(diffs),low=min(opening.values()),
         high=max(opening.values()),sum_one_each=sum(opening.values()),equal_sleeve_minimum=16*max(opening.values()),
         cases=summaries,hashes={f:sha256((BASE/f).read_bytes()).hexdigest()
         for f in ["Opening.csv","Filed.txt","FY24.txt","lots.py","reproduce.py","../Sizing.json","../Sizing.csv","../OpeningNAV.csv"]})
    (BASE/"Lots.json").write_text(json.dumps(native(out),indent=2)+"\n",encoding="utf8")
    print(native(out["cases"][4]),"largest difference",float(max(diffs)))


if __name__=="__main__":
    main()
