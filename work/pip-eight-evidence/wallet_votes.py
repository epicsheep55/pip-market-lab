"""Count recorded market-strength decisions separately from watch and reconstructed votes.
Read only the public market journal. No accounts, external requests or trade execution.
"""
from __future__ import annotations
from collections import Counter
from decimal import Decimal
import sys,time
import native as n
import replay as p
from native import ROOT,ok,H
from core.models import Plan
from agents.proof import quote_problem,route_risk
from agents.strength import NAMES
from alignment import route
NAMES_ALL={'RUG_GUARD':'Rug Filter','MACRO_CHIEF':'Risk Gate','VOLUME_ANALYST':'Volume Flow',
           'WHALE_TRACKER':'Smart Money','MIGRATION':'Migration','SNIPER_EXEC':'Sniper',
           'EXIT_MANAGER':'Exit Manager','POSITION_SIZER':'Size Calc','LIQUIDITY_WARDEN':'Liquidity',**NAMES}
COHORT=n.stamp('2026-12-25T21:12')
FIELDS=('approved','guards','required','ten','eligible','clean','lead')
def reduce_one(r):
    c=p.evidence(r);d=p.tally(r['votes'],r.get('faults',()))
    key=dict(t=r['at'],cycle=r['cycle'],tag=p.sha(c.mint.encode()),hash=r['evidence_hash'],
        market=r['roster']==p.MARKET,watch=bool(r['reference_only']),approved=r['approved'])
    ok(r['mode']=='live' and type(r['reference_only'])is bool and type(r['approved'])is bool
       and d.yes==r['yes']and tuple(r['vetoes'])==d.vetoes and len(r['votes'])==12
       and (not key['approved']or d.approved and not key['watch']),'journal mismatch')
    key['good']=not d.faults and not r.get('faults')
    if not key['market']or key['watch']or not key['good']:return key
    y=sorted(v['agent']for v in d.votes if v['vote']=='YES')
    plan=Plan(**r['plan'])
    ok(plan.amount==r['amount'] and set(y)<=set(NAMES_ALL) and (not key['approved'] or p.REQUIRED<=set(y)),'market roster')
    full=c.quote_full is True and c.quote_status=='verified'
    eligible=full and not quote_problem(c,plan,r['at'])
    clean=eligible and not route_risk(c,plan,r['at'])
    reason=route(full,c.quote_status)
    if full:
        reason='inconsistent' if not eligible else 'impact' if c.impact_pct>1 else 'cost' if not clean else 'clear'
    # Gate count is descriptive. The scanner also checks account state, freshness and the complete vote.
    basic={'RUG_GUARD','MIGRATION','DEV_WATCHER','POSITION_SIZER'}<=set(y)
    lead=basic and len(set(y)-p.REQUIRED)>=2
    key.update(y=y,guards=not d.vetoes,required=p.REQUIRED<=set(y),ten=len(y)>=10,
               eligible=eligible,clean=clean,lead=lead,reason=reason)
    return key
def summarize(records):
    good=[v for v in records if v['market']and not v['watch']and v['good']]
    seen=set()
    for v in records:
        k=(v['cycle'],v['tag'])
        ok(k not in seen and not v['watch'],'duplicate or reference record')
        seen.add(k)
    counts={k:sum(int(v[k])for v in good)for k in FIELDS}
    votes=Counter(x for v in good for x in v['y'])
    why=Counter(v['reason']for v in good)
    tally=Counter(len(v['y'])for v in good)
    top=max(tally,default=None)
    best=[v for v in good if len(v['y'])==top]
    roles=[dict(name=NAMES_ALL[k],yes=votes[k],required=k in p.REQUIRED,veto=k in p.VETOES,
          top_missing=sum(k not in v['y'] for v in best))for k in p.AGENTS]
    ok(len(roles)==12 and sum(x['yes']for x in roles)==sum(k*v for k,v in tally.items()),'role count')
    ok(counts['approved']<=counts['ten'] and counts['approved']<=counts['required']<=counts['guards']
       and counts['clean']<=counts['eligible'] and sum(why.values())==len(good),'summary')
    return dict(n=len(good),other=len(records)-len(good),assets=len({v['tag']for v in good}),batches=len({v['cycle']for v in good}),
       first=n.iso(good[0]['t'])if good else None,last=n.iso(good[-1]['t'])if good else None,
       high=top,peaks=len(best),peak_assets=len({v['tag']for v in best}),votes=roles,reasons=dict(why),
       histogram=[tally[k]for k in range(13)],**counts)
def inputs(j):
    fname=f'replay-{j}.json';pkt=n.read(fname)
    rows=[r for r in pkt['rows']if 'votes'in r and not r['watch']]
    return pkt,rows
def reconcile(j,records):
    pkt,bases=inputs(j)
    ok(len(bases)==len(records),'missing active votes')
    for a,b in zip(bases,records):
        ok((a['cycle'],a['t'],a['token'],a['digest'],a['real'])==(b['cycle'],b['t'],b['tag'],b['hash'],b['approved']),'different decision')
    out=summarize(records)
    return dict(**out,through=n.iso(pkt['through']))
def report(j):
    file=f'wallet-votes-{j}.json'
    if not (ROOT/file).is_file():
        ok(not inputs(j)[1],'missing review summary')
        return None
    v=n.read(file)
    ok(v['files']==n.hashes([f'replay-{j}.json','wallet_votes.py']),'source changed')
    return reconcile(j,v['rows'])
def capture(j):
    ok(j in (2,3,4),'epoch')
    pkt,expected=inputs(j)
    existing=[]
    if j>2:
        report(j-1)
        existing=n.read(f'wallet-votes-{j-1}.json')['rows']
    wanted=expected[len(existing):]
    if wanted:
        start=wanted[0]['t']
        keep={(r['cycle'],r['digest'])for r in wanted}
        raw=list(reversed(list(p.journal(p.STATE,start))))
        existing+=[reduce_one(r)for r in raw if (r['cycle'],r['evidence_hash'])in keep]
    doc=reconcile(j,existing)
    print(n.write(f'wallet-votes-{j}.json',dict(rows=existing,files=n.hashes([f'replay-{j}.json','wallet_votes.py']))))
    print({k:v for k,v in doc.items()if k not in ('votes','histogram')})
def recent():
    # No stored updates. Use the market journal still on disk.
    raw=list(reversed(list(p.journal(p.STATE,COHORT))))
    d=summarize([reduce_one(r)for r in raw if r['at']>=COHORT and r['reference_only']is False])
    print('From',n.iso(max(raw[0]['at'],COHORT)),'until',n.iso(raw[-1]['at']))
    print({k:v for k,v in d.items()if k!='votes'})
    print('Yes per role',[(v['name'],v['yes'])for v in d['votes']])
if __name__=='__main__':
    if sys.argv[1]=='current':recent()
    else:capture(int(sys.argv[1]))

