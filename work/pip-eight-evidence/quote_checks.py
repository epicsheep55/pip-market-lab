"""Reason breakdown at the size of each *actual recorded* public quote. No new prices."""
from collections import Counter
from dataclasses import replace
import alignment as a
import native as n
import sys
from native import ok,read
KINDS=('unusable','impact','cost','ok')
def label(proof,issue,impact,before):
    if proof:return 'unusable'
    if issue:
        if impact>1:return 'impact'
        if before:return 'cost'
        return 'unusable'
    ok(impact<=1 and not before,'incorrect pass')
    return 'ok'
def source(j):
    name=f'quote-gap-{j}.json'
    obj=read(name)
    return obj['rows'],n.hashes((name,'quote_checks.py','test_quote_checks.py'))
def summarize(records,rows):
    wanted=[v for v in rows if v['status']=='verified']
    ok(len(records)==len(wanted),'missing quote')
    for r,w in zip(records,wanted):
        ok((r['cycle'],r['hash'],r['raw'],r['lead'])==(w['cycle'],w['hash'],w['raw'],w['lead'])
           and r['result'] in KINDS,'wrong observation')
    def counts(v):
        b=Counter(x['result']for x in v)
        out={k:b[k]for k in KINDS}
        out.update(total=len(v),keep=sum(i['result']=='ok'and a.budget(i['raw'],i['rent'],'8')for i in v))
        return out
    return dict(all=counts(records),leads=counts([v for v in records if v['lead']]))
def audit(j):
    doc=a.result(j);ok(doc is not None,'missing screen')
    rows,files=source(j)
    rec=read(f'checked-prices-{j}.json')
    ok(files==rec['files'],'input changed')
    for group,tests in summarize(rec['rows'],rows).items():
        ok(doc[group]['reasons']['verified']==tests['total'],'public prices')
        doc[group]['tests']=tests
    return doc
def run(j):
    import replay as p
    from agents.proof import quote_problem,route_risk
    from agents.trade import plan_and_limits
    ok(j in (1,2,3,4),'phase')
    p.precheck()
    ok(a.result(j) is not None,'missing check')
    rows,files=source(j)
    base=p.START
    records=[]
    if j>1:
        audit(j-1)
        records=read(f'checked-prices-{j-1}.json')['rows']
        base=read(f'replay-{j-1}.json')['through']
    selected=[x for x in rows if x['status']=='verified'][len(records):]
    lookup={(v['cycle'],v['hash']):v for v in selected}
    ok(len(lookup)==len(selected),'ambiguous point')
    for r in reversed(list(p.journal(p.STATE,base))):
        v=lookup.get((r['cycle'],r['evidence_hash']))
        if v is None:continue
        c=p.evidence(r);t=r['at']
        ok(p.sha(c.mint.encode())==v['tag'] and c.entry_quote_raw==v['raw']and c.quote_status=='verified'
           and c.quote_full is True,'different pair or quantity')
        plan,_=plan_and_limits(c,p.BASE)
        ok(plan.gas_usd==.0031,'gas basis')
        # Only ask the two quote validation functions about that observed pair.
        # No ballots are generated here. An executable size cannot be inferred.
        quoted=replace(plan,amount=v['raw']/10**6)
        proof=quote_problem(c,quoted,t)
        issue=route_risk(c,quoted,t)
        below=False if proof else (c.return_quote_raw-6200)*100<v['raw']*95
        k=label(proof,issue,c.impact_pct,below)
        records.append(dict(cycle=v['cycle'],hash=v['hash'],lead=v['lead'],result=k,raw=v['raw'],rent=v['reserve']))
    z=summarize(records,rows)
    print(n.write(f'checked-prices-{j}.json',dict(files=files,rows=records)),z)
if __name__=='__main__':run(int(sys.argv[1]))

