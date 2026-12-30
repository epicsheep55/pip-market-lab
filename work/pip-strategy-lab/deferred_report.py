"""Independent reconciliation of the deferred-price trial. Never affects primary results."""
from __future__ import annotations
from types import SimpleNamespace
from collections import Counter,defaultdict
import sys,time
from deferred_lab import EXTRA,OPEN,CLOSE,FILTERS,HOURS,FOCUS,filters
from prescreen import PRESCREEN,LINKED,FLOWS,funnel
from strategy import PRIMARY,bad,ownership,technical,START,END,SPLITS
from records import ROOT,load,utc,AGENTS,SLOTS,GATES,VETOES
from stream_records import audit,fail_unless,events,past_minutes,valid_rate,verified_sale
from wallet_model import terms,describe,pair_quote
from archives import Archive
from portfolio_study import simulate
from historic import mark_packet

def old_check():
    records=load(ROOT/"design.json")
    tags={(m["cycle"],m["mint"]):m for m in load(ROOT/"prescreen-design.json")}
    counts,markets,ids=funnel(records,tags)
    keep={(c,token)for c,token,x,y in ids}
    pre=Counter()
    eligible=[]
    for r in records:
        if (r["cycle"],r["label"])not in keep:continue
        m=technical(r,mark_packet(r))
        both=m["recovery"]is True and m["spread"]is True
        if m['recovery']is True:pre['recovery']+=1
        if m['spread']is True:pre['spread']+=1
        if both:
            pre['both']+=1
            eligible.append(r)
    pre["distinct"]=len({m['mint']for m in eligible})
    pre["candles"]=len({(m['mint'],int(m['at']//300))for m in eligible})
    return dict(counts=dict(counts),markets=dict(markets),preliminary=dict(pre))

def original_prior(obs,k):
    r=obs.rows[k]
    mi=r['mint']
    prev=[v for (c,m),v in obs.rows.items()if m==mi and 0<r['at']-v['at']<=3600]
    if r["at"]<START+3600:
        for v in events(ROOT/"forward.jsonl"):
            if v["kind"]=='seed':
                prev=[m for m in v["rows"]if m["mint"]==mi and 0<r['at']-m['at']<=3600]+prev
                break
    return prev
def secondary(obs,*,stream=None,archive=None,now=None):
    if now is None:now=time.time()
    if stream is None:
        if not EXTRA.is_file():return dict(status="not started",start=OPEN,end=CLOSE)
        stream=events(EXTRA)
    if archive is None:archive=Archive()
    counts=Counter()
    skipped=Counter()
    reasons=Counter()
    pairs=Counter()
    candidates={}
    signals={}
    subs={}
    entries={}
    sales={}
    seen={}
    latest={}
    controls={}
    last=0
    detail=[]
    regime="collecting"
    scoped=set()
    for v in stream:
        k=v["kind"]
        fail_unless(regime!="finished" and last<=v["saved"]+.02,"non-chronological supplemental run")
        last=v["saved"]
        counts[k]+=1
        if k=="opened":
            fail_unless(sum(counts.values())==1 and v["start"]==OPEN and v['cutoff']==CLOSE,"unexpected interval")
            continue
        fail_unless(counts["opened"]==1 and last>=OPEN,"missing supplemental opening")
        if k in ("end","pulse"):
            latest=v
            reasons=Counter(v["reasons"])
            if k=="end":regime=v["status"]
            continue
        if k=="error":
            skipped["collector "+str(v['status'])]+=1
            continue
        key=v['cycle'],v['mint']
        if key not in obs.rows:
            # A scan can finish while the public snapshot is being rendered.
            if now-last<6:continue
            raise ValueError('no matching scanner review')
        r=obs.rows[key]
        scan=obs.scans[v['cycle']]
        fail_unless(OPEN<=r['at']<CLOSE and r['at']<=last and not r['approved']and not r["route_valid"] and
                  PRESCREEN<=set(r["yes"]) and not LINKED&set(r['yes']) and scan["picked"] is None
                  and scan['healthy']and not bad(r),"outside observation scope")
        if k=="possible":
            fail_unless(key not in scoped and r["mint"]in v["eligible"],"identical supplemental attempt")
            scoped.add(key)
            for m in v["eligible"]:
                if m!=v['mint']:skipped["other in scan"]+=1
            continue
        fail_unless(key in scoped,"missing selection")
        if k=='skip':
            skipped[v["status"]]+=1
            continue
        if k=='units':continue
        if k=='candle':
            fail_unless(key not in candidates,"duplicate candles")
            candidates[key]=v["data"]
            continue
        if k=='features':
            fail_unless(key in candidates and key not in signals,"identity or duplicate")
            past_minutes(candidates[key],r,v["at"])
            history=original_prior(obs,key)
            a,b=filters(r,history,candidates[key],v["at"])
            fail_unless(v["values"]==a and v["selected"]==b and r['at']<=v["at"]<=last<=r['at']+31,
                       "supplemental feature mismatch")
            signals[key]=v
            if b:
                fail_unless(r["at"]+20>=seen.get(r["mint"],0)+900,"cooldown failure")
                seen[r["mint"]]=r['at']
            continue
        if k=="receipt":
            sig=signals[key]
            fail_unless(key not in controls and sig["selected"]==v["selected"] and sig["selected"] and
                scan['rates']==v["rate"] and v["row"]==r and v["profile"]==FOCUS and
                v["principal"]==terms(r,v["rate"]["sol"]).principal_raw,"supplemental receipt mismatch")
            controls[key]=v
            price=describe(r,v["rate"]["sol"],FOCUS,pair=v['pair'],decimals=v['decimals'])
            fail_unless(price==v["financial"],"fee calculation disagreement")
            if v['pair']['status']=='ok':
                q=pair_quote(v["pair"],r,v['decimals'])
                fail_unless(q is not None and sig['saved']<=v['pair']['buy']['sent']and
                    v['pair']['reverse']['received']<=min(last,r['observed_at']+90),"supplemental quote not timely")
            repeat=v["repeat"]
            allowed=False
            if repeat is not None:
                y=set(repeat['retained'])
                eligible=len(y)+3>=10 and VETOES<=y
                fail_unless(len(y)==len(repeat["retained"])and y<=set(AGENTS)-SLOTS and
                    y&FLOWS<=set(r["yes"]) and repeat["total"]==len(y)+3 and
                    repeat["risk"]==(VETOES<=y)and repeat["gates"]==(GATES<=y)and repeat['quorum']==eligible and
                    v['pair']['status']=='ok'and r['at']<=repeat['checked']<=r['at']+30
                    and v["pair"]["reverse"]["received"]<=repeat["checked"]<=last,"supplemental ballot")
                allowed=bool(eligible and GATES<=y and price["ready"] and valid_rate(v["rate"],v['pair']['buy']['sent']))
            fail_unless(allowed==(v["status"]=="eligible"),"positive misclassification")
            pairs[v['status']]+=1
            detail.append(dict(cycle=key[0],label=r["label"],at=r['at'],market=r['pair'],mint=r['mint'],old=len(r['yes']),
                retained=repeat and repeat['retained'],new=repeat and repeat['total'],risk=repeat and repeat['risk'],
                status=v["status"],selected=v["selected"],principal=v["principal"],checks=price["reasons"],
                measured=v["pair"]["status"],passed=allowed,paired=v["pair"]if v["pair"]["status"]=='ok'else None))
            if allowed:
                tag=(*key,v["principal"])
                # This adapter consumes only fully checked readings. The ledger
                # uses the status of the public price pair, not the trial label.
                entries[tag]=dict(v,status=v["pair"]["status"])
                newrules={arm:dict(quorum=arm in v["selected"],admission=arm in v["selected"],count=repeat['total'])for arm in FILTERS}
                subs[key]=dict(selected=v["selected"],at=sig['at'],saved=sig["saved"],
                      analysis=dict(scores=sig["values"],rules=newrules))
            continue
        if k=="outcome":
            tag=(*key,v["principal"],v["horizon"])
            fail_unless(tag[:3]in entries and tag not in sales and tag[3]in HOURS,"extra sale receipt")
            verified_sale(v,entries[tag[:3]])
            sales[tag]=v
            continue
        raise ValueError("Unexpected event")
    view=SimpleNamespace(rows=obs.rows,scans=obs.scans,trials=subs,tickets=entries,sales=sales)
    priced={str(h):{k:simulate(view,archive,dict(comparable=False),profile=FOCUS,h=h,rule=k,as_of=now)
           for k in FILTERS}for h in HOURS}
    return dict(start=OPEN,end=CLOSE,status=regime,counts=dict(counts),last=last,pulse=latest.get("saved"),
            examined=latest.get("checked",0),reasons=dict(reasons),skips=dict(skipped),
            statuses=dict(pairs),opportunities=len(scoped),nominated=sum(bool(x["selected"])for x in signals.values()),
            measurements=detail,qualified=len(entries),sales=len(sales),results=priced,
            price_reads=latest.get("quotes",0),bars=latest.get("bars",0),in_progress=latest.get("pending",0))
if __name__=="__main__":
    o=audit()
    result=secondary(o)
    print({k:v for k,v in result.items()if k not in ('results','measurements')})
