"""Present already aggregated and independently reproduced public counts."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone
from collections import Counter
import json
import sys

HERE=Path(__file__).resolve().parent
PLAN='76d7c7c056d39e135261ecd6106d9db5ef40d53f5d6743f130377cd7d6f9af6e'
EARLY='4ed895cad19e58cdc5529070192f68b67c73658f15be1fc6617b010396eec345'
SOURCE={'arithmetic.py':'04ce04f2873c6590df814ebf337c4c682c43783b3fddbb058de76a2aaaf09a72',
        'verify.py':'adf03e139a920096eacf7607f8f69716ef4f8e94d60bab713e815a03f65194c5'}
NAMES={'initial':'First 20 minutes, already seen','underway':'Next 90 minutes, underway at design',
       'prior_followup':'Next 4½ hours','additional':'Later observations','complete':'All available periods'}

def digest(p):
    return sha256(p.read_bytes()).hexdigest()

def checked(p,h):
    assert not p.is_symlink() and digest(p)==h,p
    return json.loads(p.read_bytes())

def check(group):
    t=group['totals']
    assert group['recorded']==len(group['windows'])==group['periods']-len(group['missing'])
    assert group['regular']+group['empty']<=group['recorded']
    if not t:
        assert group['recorded']==0
        return
    assert t['rows']==sum(group['causes'].values())==t['repeats']+t['first_pool']==t['gate_no']+t['gate_yes']
    assert t['approved']<=t['required']<=min(t['ten'],t['both'])
    assert t['gate_yes']==group['causes'].get('positive',0)
    assert len(group['negative'])==12
    assert group['observed_seconds']==sum(w['seconds']for w in group['windows'])
    for w in group['windows']:
        assert len(w['histogram'])==13 and sum(w['histogram'])==w['totals']['rows']
        assert sum(w['histogram'][10:])==w['totals']['ten']
        assert sum(w['negative'].values())==sum(n*(12-j)for j,n in enumerate(w['histogram']))
    assert all(sum(w['totals'][k]for w in group['windows'])==t[k] for k in t)

def row(k,s):
    a=[NAMES[k],str(s['recorded'])+'/'+str(s['periods'])]
    if s['totals'] is None:a+=['—']*7
    else:a+=[f"{s['totals'][t]:,}"for t in ['rows','repeats','both','ten','required','approved','verified']]
    return '| '+' | '.join(a)+' |'

def make(n,h,proof):
    assert __debug__ and n in (5,14)
    d=checked(HERE/f'Summary-{n}.json',h)
    a=checked(HERE/f'Audited-{n}.json',proof)
    assert d['pin']==a['design']==PLAN and a['source']==h and a['check']=='independent counts matched'
    assert a['method']==SOURCE and len(d['ids'])==n and d['complete']['periods']==n
    for file,expect in SOURCE.items():
        assert digest(HERE.parent/'teams'/'day_audit'/file)==expect
    assert a['inputs']==d['complete']['recorded']
    x=checked(HERE/'Summary-5.json',EARLY)
    assert x['ids']==d['ids'][:5] and all(x[k]==d[k]for k in ['initial','underway','prior_followup'])
    assert d['through']==int(datetime(2026,12,28,5 if n==5 else 23,30 if n==5 else 0,tzinfo=timezone.utc).timestamp())
    for k in NAMES:
        check(d[k])
    c=d['complete']
    cols=['initial','underway','prior_followup']+(['additional']if n==14 else[])
    assert [v for k in cols for v in d[k]['windows']]==c['windows']
    assert {j for j,v in enumerate(d['ids'])if v=='missing'}==set(c['missing'])
    t=c['totals']
    assert t and t['rows']>0
    date='05:30' if n==5 else '23:00'
    counts='\n'.join(row(k,d[k])for k in cols+['complete'])
    ranked=sorted(((v,k)for k,v in c['causes'].items() if k!='positive'),key=lambda x:(-x[0],x[1]))
    reasons='\n'.join(f"| {cause.replace('_',' ')} | {v:,} |" for v,cause in ranked)
    missing=', '.join(map(str,c['missing'])) or 'none'
    report=f"""# What the scanner approved

**{t['approved']:,} scanner approvals in {t['rows']:,} public reviews.** There were {t['ten']:,} reviews at ten YES votes or better. Of these, {t['required']:,} had the required pattern. The vote is only the first step. This public study cannot establish whether a transaction was sent or what it earned.

From 23:10 UTC on 27 December through {date} UTC on 28 December 2026, exclusive. [Method](Plan.md) · [Summary](Summary-{n}.json) · [Verification](Audited-{n}.json) · [Independent checks](../teams/day_audit/README.md)

| Period | Windows | Reviews | Repeats | Both vetoes clear | 10+ | Required pattern | Approved | Full quote |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
{counts}

The required pattern includes both vetoes, all other mandatory roles and at least ten votes. The two earlier columns count overlapping groups, so do not add them. Full quotes are counted across all reviews. A quote is a snapshot and does not show a later sale. Repeats mean the pool appeared earlier within the same window. Each new interval starts the count again. A repeated review is not independent evidence of a new opportunity.

## Risk Gate

{t['gate_yes']:,} Risk Gate approvals and {t['gate_no']:,} refusals. Each refusal is assigned one primary category. Three route voters can object to the same evidence. These counts are not independent objections. A skipped check can mean a prerequisite was missing.

| Recorded reason group | Reviews |
| --- | ---: |
{reasons}

## Coverage

{c['regular']} of {n} windows met the regularity test. Measured empty windows numbered {c['empty']}. Unavailable window indices, starting at zero, were {missing}. Within the available windows the longest bounded gap was {c['longest_bound']} seconds. A gap across a boundary could be longer. These counts cannot verify uninterrupted trading, wallet connectivity or a cash outcome.

The first 20 minutes were already known and the next interval was underway at design. Different code versions can affect later outcomes. A changed scanner decision needs fresh evidence at its own time. No old approval is reusable.

Summary SHA-256 \x60{h}\x60. Audit SHA-256 \x60{proof}\x60.
"""
    return report.encode('utf8'),dict(rows=t['rows'],tens=t['ten'],both=t['both'],required=t['required'],approved=t['approved'],
        quotes=t['verified'],regular=c['regular'],recorded=c['recorded'],absent=c['missing'])

if __name__=='__main__':
    n,h,proof=sys.argv[1:]
    data,headline=make(int(n),h,proof)
    p=HERE/('First.md' if n=='5' else 'README.md')
    if not p.exists():
        with p.open('xb')as f:f.write(data)
    assert p.read_bytes()==data
    print(json.dumps(dict(page=digest(p),**headline)))
