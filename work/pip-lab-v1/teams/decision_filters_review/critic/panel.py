"""PIP-188. Read only the fourth panel's data object and captions. No JS evaluation."""
import hashlib,json,re,sys
from fractions import Fraction as F
from pathlib import Path
from collections import Counter

assert __debug__ and sys.version_info[:2]==(3,12)
here=Path(__file__).resolve().parent
teams=here.parents[1]
ident=sys.argv[1] if len(sys.argv)>1 else '454162539f33'
assert re.fullmatch('[a-f0-9]{12}',ident)
sha=lambda b:hashlib.sha256(b).hexdigest()
b=(teams.parent/'decision_lab'/f'Lab-{ident}.html').read_bytes()
assert sha(b)[:12]==ident
doc=b.decode('utf-8')
source=(here/'Expectations-v1.json').read_bytes()
reference=json.loads(source)
truth=reference['calendars']
totals=json.loads((here/'Totals-v1.json').read_bytes())
assert totals['source_sha256']==sha(source)
for filename,pin in reference['hashes'].items():
    assert sha((teams/filename).read_bytes())==pin,filename
def unique(fields):
    d=dict(fields)
    assert len(d)==len(fields)
    return d
assert doc.count('"filters":')==1
decoder=json.JSONDecoder(object_pairs_hook=unique,parse_float=F)
payload,_=decoder.raw_decode(doc.split('"filters":',1)[1].lstrip())
rows=payload['rows']
article=doc.split('<section id="filters"',1)[1].split('</section>',1)[0]
caption=' '.join(re.sub('<[^>]+>', ' ', article).split())
checks=Counter()
errors=[]
warnings=[]
cases={}
def eq(what,x,y):
    checks[what]+=1
    if x!=y:errors.append(dict(key=key,test=what,observed=str(x),expected=str(y)))
def check(path,x,y):
    if isinstance(y,dict):
        eq('fields '+path,sorted(x),sorted(y))
        for field,val in y.items():
            if field in x:check(path+'.'+field,x[field],val)
    elif path.endswith('.random'):
        assert isinstance(x,(int,F)) and not isinstance(x,bool)
        tolerance=F(1,2000 if '.week.' in path else 20000)
        eq(path+' raw fraction within CSV precision',abs(F(x)-y)<=tolerance,True)
        net=rows[key][path.split('.')[1]]['net']
        for what,v,w in [('average',F(x),y),('difference',net-F(x),net-y)]:
            def round_cents(amt):
                return ((amt>0)-(amt<0),int((abs(amt)+50)//100))
            eq(path+' rounded '+what,round_cents(v),round_cents(w))
    else:
        eq(path,(type(x),x),(type(y),y))
key='all'
eq('selectors',sorted(rows),sorted(truth))
eq('rule names',payload['names'],[truth[f'majors|{n}|later']['label'] for n in range(1,13)])
for key,z in truth.items():
    got=rows[key]
    assert payload['names'][int(key.split('|')[1])-1]==z['label']
    expected=dict(n=z['closed'],canceled=z['canceled'],gap=z['unpriced'],sol=z['standard']['sol'])
    status='excluded cancellation' if z['canceled'] else 'excluded missing' if z['unpriced'] else 'complete'
    if z['strict']:
        expected['base']=z['standard']['original']['closed_net']
        for filt,field in [('week','matched_weekly_closed_only'),('five','memory_expectation')]:
            base=z['standard'][filt]
            higher=z['higher'][filt]
            assert base['status']==higher['status']=='complete' and base['sales']==higher['sales']
            expected[filt]=dict(n=base['sales'],net=base['closed_net'],less=base['without_best_positive'],
                high=higher['closed_net'],random=F(*z[field]))
            eq('random choice present',bool(base['sales']),bool(z['weekly_mixed_groups' if filt=='week' else 'memory_mixed_groups']))
        for scenario in ('standard','higher'):
            limit=z[scenario]['upper']
            expected[scenario]=dict(best=limit['best_net'],count=limit['best_count'],
                 max=limit['maximum_profitable_count'])
        if z['turnover']:
            normal=z['turnover']['standard']
            revised=z['turnover']['higher']['challenge']
            filtered=normal['challenge']
            assert filtered['n']==revised['n'] and normal['base']['net']==expected['base']
            expected['turn']=dict(n=filtered['n'],net=filtered['net'],less=filtered['final_without_best'],
                high=revised['net'],price=normal['closed_price_change'],saved=normal['closed_saved'])
            eq('turnover decomposition',got['turn']['net']-got['base'],got['turn']['price']+got['turn']['saved'])
    before=len(errors)
    check('row',got,expected)
    cases[key]=dict(status=status,closed=z['closed'],verified_fields=len(errors)==before)
for phase,q in totals['phases'].items():
    key=phase
    complete=[v for k,v in rows.items() if k.endswith('|'+phase) and v.get('base') is not None]
    eq('paired comparison total',len(complete),q['weekly_strict']['accounts'])
    eq('enough sales',sum(r['n']>=100 for r in complete),q['higher_bound']['at_least_100'])
    eq('higher profitable',sum((r['higher']['best'] or 0)>0 for r in complete),q['higher_bound']['could_profit_at_100'])
    for tag in ('week','five'):
        origin=q['weekly_strict' if tag=='week' else 'five_strict']
        eq(tag+' retained',sum(r[tag]['n'] for r in complete),origin['retained_sales'])
        eq(tag+' random wins',sum(r[tag]['net']>r[tag]['random'] for r in complete),origin['above_random'])
        eq(tag+' gains',sum(r[tag]['net']>0 for r in complete),origin['gained'])
        eq(tag+' higher gains',sum(r[tag]['high']>0 for r in complete),origin['higher_positive'])
key='captions'
for val in ['0.20%','$0.0031','0.50%','$0.0062','$5','62¢']:
    eq('stated rates, stake and minimum',val in caption,True)
if 'change in gross proceeds' in caption:
    warnings.append('Turnover subtracts stake before computing the difference. Name this the change in gains before charges.')
if not re.search(r'\b(six|6)\b.{0,120}\b(24|twenty.four)\b',caption,re.I):
    warnings.append('No 6-hour versus previous 24-hour turnover criterion in the explanation.')
if 'same 62¢ purchases' in caption:
    warnings.append('The displayed filter sales used 62 cents each. The historical turnover baseline can resize at higher charges.')
report=dict(stage=ident,html_sha256=sha(b),expectation_sha256=sha(source),inputs_pinned=len(reference['hashes']),
    checks=checks,total=sum(checks.values()),errors=errors,wording_review=warnings,cases=cases,
    scope='Fourth section embedded values and selected explanatory text only. No browser or runtime checks.')
target=here/f'Panel-{ident}.json'
if not target.exists():
    with target.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2)
assert json.loads(target.read_text(encoding='utf-8'))==report
print(ident,len(cases),'calendars',report['total'],'comparisons',len(errors),'defects',len(warnings),'wording flags')
print(ascii(errors[:3]))
assert not errors
