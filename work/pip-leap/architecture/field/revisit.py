"""Anonymous revisit outcomes. Reconstruct timing arithmetic from the stored changes."""
from statistics import mean,median
from fractions import Fraction as F
from collections import Counter
from prices import START,ok
RATIO=F('0.9680325452380952')
SIZE=724451
GAS=6129
GROUPS=('aligned','weaker')
def avg(seq,fn=mean):
    return str(fn([F(x)for x in seq]))if seq else None
def pairs(rows):
    two=[x for x in rows if x['initial'] is not None]
    def side(k):
        rates=[F(z[k]['gross'])for z in two]
        vals=[z[k]['net']for z in two]
        return dict(mean_pct=avg(rates),net_micro=avg(vals),positive=sum(v>0 for v in vals),median_pct=avg(rates,median))
    ag=[z['delayed']['net'] for z in two]
    edges=[n-z['initial']['net']for n,z in zip(ag,two)]
    keep=list(range(len(two)))
    if ag:keep.remove(max(keep,key=ag.__getitem__))
    return dict(n=len(two),initial=side('initial'),delayed=side('delayed'),outperformed=sum(a>0 for a in edges),
                mean_advantage=avg(edges),delayed_without_best=avg([ag[i]for i in keep]),
                advantage_without_best=avg([edges[i]for i in keep]))

def summary(rows):
    out={'starts':len(rows),'marked':pairs(rows),'dual':pairs([x for x in rows if x['primary']=='kept'])}
    for k,v in [('opened','opening'),('delayed','waiting'),('decision','primary')]:
        out[k]=dict(Counter(x[v]for x in rows))
    for k,v in [('next_rows','followup'),('same','matched_price'),('original_macro','original_macro'),('next_macro','delayed_macro')]:
        out[k]=sum(x[v]is True for x in rows)
    for k,v in [('increased',1),('reduced',-1),('unchanged',0)]:
        out[k]=sum(x['lot_change']==v for x in rows)
    out['matched_sizes']=dict(Counter(str(x['uniform_size'])for x in rows if x['matched_price']))
    out['loss_reasons']=dict(Counter(x['waiting']for x in rows if x['primary']=='lost'))
    out['recovery_reasons']=dict(Counter(x['opening']for x in rows if x['primary']=='recovered'))
    return out

def example(x):
    ok(set(x)==set('group opening waiting original_macro delayed_macro primary size_match matched_price followup uniform_size later lot_change initial delayed'.split()))
    ok(x['group']in GROUPS)
    ok((x['initial']is None)==(x['delayed']is None),'timing match')
    if x['initial'] is not None:
        ok(x['followup']and x['later']=='present')
        for k in ('initial','delayed'):
            info=x[k]
            ratio=1+F(info['gross'])/100
            value=SIZE*ratio*RATIO
            ok(ratio>0 and type(info['net'])is int and info['net']==value.numerator//value.denominator-SIZE-GAS,'net')
    for k in ('followup','size_match','matched_price'):
        ok(type(x[k])is bool)
    ok(x['uniform_size']in (None,500000,750000,820000) and x['size_match']==(x['uniform_size']is not None))
    if x['matched_price']:ok(x['size_match']and x['followup'])
    a=x['opening']=='possible';b=x['waiting']=='possible'
    ok(x['primary']=={(True,True):'kept',(True,False):'lost',(False,True):'recovered',(False,False):'neither'}[a,b],'transition')
    if a:ok(x['group']=='aligned')
    if b:ok(x['size_match']and x['matched_price'])
    if a and b:ok(type(x['lot_change'])is int and x['lot_change']in (-1,0,1))
    else:ok(x['lot_change']is None)
    if not x['followup']:ok(x['waiting']=='absent' and not x['size_match'])

def audit(report,parts):
    n=len(parts);z=report['study']
    ok(1<=n<=6 and n==z['through'])
    for b,p in enumerate(parts):
        ok(p['block']==b+1 and type(p['complete'])is bool)
        if p['complete']:
            ok(p['checks']>0 and 0<=p['max_gap']<=180)
        if 'start' in p:
            ok(p['start']==START+10800*b and p['end']==p['start']+9600)
            ok(0<=len(p['examples'])<=p['checks'] and sum(p['sizes'].values())==p['checks'])
        else:
            ok(not p['complete']and not p['examples']and not p['checks'])
        for row in p['examples']:example(row)
        if 'counts'in p:
            for g in GROUPS:ok(p['counts'][g]==summary([x for x in p['examples'] if x['group']==g]))
    ok(z['complete']==sum(x['complete']for x in parts))
    for j,batch in enumerate([parts,parts[:3],parts[3:]]):
        for g in GROUPS:
            ok(z['groups'][g][j]==summary([x for p in batch for x in p['examples'] if x['group']==g]),'revisit counts')
    all_rows,first,second=z['groups']['aligned']
    checks=dict(complete=z['complete']==6,matches=all_rows['same']>=30,paired=all_rows['dual']['n']>=10,
        net_recovery=all_rows['decision'].get('recovered',0)>all_rows['decision'].get('lost',0))
    for k,span in zip(('early','late'),(first,second)):
        a=span['dual']
        checks[k]=bool(a['n'] and F(a['delayed']['net_micro'])>0 and F(a['mean_advantage'])>0)
    ok(z['tests']==checks and z['passed']is all(checks.values()),'six tests')
    return n
