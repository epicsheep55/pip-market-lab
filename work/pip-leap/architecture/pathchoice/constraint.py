"""No statistical inference. Diagnose a constraint that can force the direct ranking."""
from report import *
from referee import compare
ARMS=F(397,400)**2
R=F(19,20)
DELTA=ARMS-R
BASE=F(754475,1000)
CEIL=F(155895,100)
TURN=DELTA*820000/(BASE+100+DELTA*CEIL)
EXAMPLE='2b14ded717bee149c6baf2677d25af77732d39c3c573ad1149b2c2ea90a432f2'
def sample():
    file=(HERE if LOCAL else DEPTH/'normalized')/'2a.json'
    require(digest(file)==EXAMPLE,'old example')
    a=payload(file)
    sample=decisions(a,proof());stats=Counter()
    compare(a,sample,stats)
    record,alt=[row for row in sample['rows']if row['asset']=='RAY'and row['plan']==820000][:2]
    require(record['accounts']=='fresh'and alt['accounts']=='wrapped')
    d,b=(record['paths'][k]for k in PATHS)
    require(d['passed']and b['passed']and record['selected']=={'tokens':'bridge','cash':'direct'}
        and alt['selected']=={'tokens':'bridge','cash':'bridge'},'illustration')
    extra=b['minimum']-d['minimum']
    deposit=F(b['deposit'])-F(d['deposit'])
    saved=F(d['net_now'])-F(b['net_now'])
    require(saved==deposit-extra and 0<extra<deposit,'comparison')
    return dict(sha=EXAMPLE,direct=d['quantity'],bridge=b['quantity'],principal=record['principal'],
         extra=extra,storage=str(deposit),avoided=str(saved),mark=sample['mark'])
def comparison(group,items,marks):
    plan,state=group['plan'],group['accounts']
    n=reject=weak=limited=changed=0
    for r in items:
        if r['plan']!=plan or r['accounts']!=state or r['selected']is None:continue
        n+=1
        key=(r['asset'],r['pair'])
        sibling=next(q for q in items if q['accounts']=='wrapped'and q['plan']==plan and (q['asset'],q['pair'])==key)
        require(sibling['principal']==r['principal']and sibling['selected']is not None)
        d,b=(r['paths'][k]for k in PATHS)
        changed+=r['selected']['cash']!=sibling['selected']['cash']
        reject+=not d['passed']
        weak+=not d['tests']['rounded']
        mark=F(marks[r['pair']])
        q=r['principal']
        require(q<=820000-CEIL*mark,'sizing ceiling')
        require(b['minimum']<ARMS*q,'reciprocal pool bound')
        if state=='fresh'and d['tests']['rounded']:
            m=2*d['rounded']
            upper=DELTA*q-m-BASE*mark
            bound=DELTA*820000-(BASE+100+DELTA*CEIL)*mark
            require(F(b['net_now'])-F(d['net_now'])<upper<=bound,'bound')
            if mark>=TURN:require(upper<=0,'upper price')
            if upper<=0:
                require(r['selected']['cash']=='direct','direct must rank first')
                limited+=1
    require(n==group['methods']['screen']['entry'],'constraint coverage')
    require(state=='fresh'or (changed==0 and limited==0))
    return dict(paired=n,failed=reject,bad_rounding=weak,forced=limited,changed=changed)
def enrich(doc):
    marks={r['id']:r['entry']for r in doc['series']}
    for group in doc['totals']:group['constraint']=comparison(group,doc['comparisons'],marks)
    return doc|dict(example=sample(),cutoff=str(TURN))
if __name__=='__main__':
    doc=enrich(synthetic())
    print(float(TURN),doc['totals'][0]['constraint'],doc['example']['avoided'])
