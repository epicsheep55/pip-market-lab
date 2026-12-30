"""Compare operator and independent dollars, stop reasons, all nominal boundaries and rounding endpoints."""
import csv,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import account as a
D=a.D
K=a.DIR
I=K/'independent'
R=K.parent/'teams'/'fund_reality'
def csvrows(name):
    with (I/name).open(newline='',encoding='utf-8-sig') as z:
        return list(csv.DictReader(z))
def tag(v):
    return v['fund'],{'higher':'adverse','base':'base'}[v['cost']],{'original':'recorded','poor':'poor_start','drop_best':'zero_best','combined':'both'}[v['stress']],v['schedule']
def state(q):
    if q['ok']:return 'pass'
    # In the operator table, the reserve year labels the bills to be paid.
    if q['reason']=='reserve':return 'reserve_'+str(q['year']-1)
    return ('year_end' if q['reason']=='close' else 'restore')+'_'+str(q['year'])
def check():
    obj=json.loads((K/'Results.json').read_bytes())
    a.need(a.lockdata()==json.loads((K/'Prior.json').read_bytes()),'source code')
    m={(q['fund'],q['charge'],q['path'],q['mode']):q for q in obj['cases']}
    seen=set()
    cases=csvrows('Cases.csv')
    witnesses=csvrows('Details.csv')
    paths=a.read()
    counts=Counter()
    funds=json.loads((R/'Results.json').read_bytes(),parse_float=D)
    at=(('minimum','threshold'),('lower_growth','low_threshold'),('higher_growth','high_threshold'))
    for v in cases:
        if v['fund']=='CASH':
            a.need(obj['idle'][v['schedule']]==(int(v['threshold'])if v['threshold']else None),'cash')
            counts['cash']+=1
            continue
        u=tag(v)
        q=m[u]
        a.need(u not in seen,'collision')
        seen.add(u)
        for x,y in at:
            a.need(q[x]==int(v[y]),'boundary')
            counts['thresholds']+=1
        a.need(int(v['passes_in_range'])==4001-q['minimum'],'range')
        for x,y in (('at_thousand','stop_1000'),('shortfall','stop_reduced'),('preceding','stop_below')):
            a.need(state(q[x])==v[y],'off by one')
        a.need(not q['at_zero']['ok'],'zero')
        fund,k,s,mode=u
        if s!='both':
            target=funds[fund]['bills'][k+'_'+s]
            a.need(D(q['at_zero']['pre'])==target['saved'],'prior savings')
            counts['before_spending']+=1
            if mode=='spend':
                a.need(q['minimum']==4000-int(target['limits']['recover_monthly_max']),'allowable income')
                counts['support_only_matches']+=1
    a.need(len(m)==len(seen)==48 and counts['cash']==3,'panels')

    for v in witnesses:
        if v['fund']=='CASH':continue
        fund,k,s,mode=tag(v)
        r,d=a.CHARGES[k]
        series=a.chronology(paths[fund],s,int(v['edge']),d)
        z=a.account(series,r,mode,int(v['amount']),True)
        a.need(state(z)==v['stop'],'stop '+str((tag(v),v['edge'],v['amount'])))
        fields=[('pre','pre_spend')]
        if z['ok']:
            fields+=list(zip(('extra_supplied','original_and_extra','new_earned_spent','prior_cash_spent','from_fund_sales','account_spent','lowest','end','gain_during','above_pre'),
             ('saved_earnings','supplied_principal','direct_for_reserved_months','cash_used','net_fund_sales','portfolio_reserved','worst_mark','ending','spending_gain','ending_change'),strict=True))
        for x,y in fields:
            a.need(abs(D(z[x])-D(v[y]))<=D('.005000001'),x+' '+y)
            counts['money']+=1
        counts['witnesses']+=1
    files=[K/'Prior.json',K/'Results.json',Path(__file__).resolve(),I/'Cases.csv',I/'Details.csv',I/'Receipt.json',R/'Results.json']
    pins={p.parent.name+'/'+p.name:a.sha(p.read_bytes())for p in files}
    return a.serialize({'verified':dict(counts),'paths':len(m),'inputs':pins})
if __name__=='__main__':
    a.need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site,'environment')
    got=check()
    f=K/'Crosscheck.json'
    if sys.argv[1:]==['save']:
        with f.open('xb')as out:out.write(got)
    else:a.need(sys.argv[1:]==['check'],'argument')
    a.need(f.read_bytes()==got,'records changed')
    print(json.loads(got)['verified'],a.sha(got))
