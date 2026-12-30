"""Price follow-up for all sampled wallet reviews, including those declined for cost."""
from archives import Archive
from strategy import market_key
from stream_records import audit,fail_unless as require
from records import finite
from decimal import Decimal as D

def endpoint(row,h,archive,now):
    require(type(h)is int and h in (15,60)and finite(row["price"])and row["price"]>0,"invalid price horizon")
    by=int((row["at"]+h*60)//60)*60
    first=int(row["at"]//60)*60
    if now<row["at"]+h*60+60:return dict(state="pending")
    points=[]
    for at,data in archive.by.get(market_key(row),[]):
        if not by<=at<=now:continue
        hit=data.get(by-60)
        if hit and hit["v"]>0:
            gaps=sum(k not in data or data[k]["v"]<=0 for k in range(first,by,60))
            points.append((at,hit["c"],gaps))
    if not points:return dict(state="missing")
    observed,p,gaps=points[0]
    if not all(v[1]==p for v in points):return dict(state="conflict")
    return dict(state="observed",at=by,reported=observed,end=p,missing=gaps,
          pct=float((D(str(p))/D(str(row["price"]))-1)*100))

def panel(d):
    stream=audit()
    archive=Archive()
    rows=[]
    for (cy,m),q in stream.trials.items():
        if q["saved"]>d["generated"]or not q["selected"]:continue
        r=stream.rows[cy,m]
        rows.append(dict(cycle=cy,token=r['label'],market=r["pair"],at=r["at"],start=r["price"],
            live=len(r["yes"]),alternative=max(q["analysis"]["rules"][k]['count']for k in q["selected"]),
            prices={str(h):endpoint(r,h,archive,d["generated"])for h in (15,60)}))
    return rows

def note(d):
    from publish_findings import md_table
    tests=d["sampled_prices"]
    if not tests:return ""
    rows=[]
    for r in tests:
        changes=[]
        for h in ('15','60'):
            a=r["prices"][h]
            changes.append(f"{a['pct']:+.2f}%" if a["state"]=="observed"else a["state"])
        rows.append([r["cycle"],r["token"],r["live"],r["alternative"],*changes])
    return "\n\n".join(["## What happened to the selected tokens?",
        "Each line is a wallet-sized review selected in the original replacement test, even if no purchase was possible. The prices are the last complete minute close by each horizon for the same token, pool, quote asset and exchange. They are measured from the original scan price. Missing minutes in between can hide a stop. These percentages exclude fees and deposits and cannot stand in for a trade return.",
        md_table(["Review","Token","Live votes","Best selected vote","15-minute price","60-minute price"],rows)])
