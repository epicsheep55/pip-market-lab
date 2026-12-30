"""After the GEPlan lock, the lead flagged a July 2025 hit. All rolling starts remain included."""
import sys
from decimal import Decimal as D
from pathlib import Path
import json,itertools
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H))
import replay as c
def load():
    c.use(H/'GEPlan.md','160cb0a3d2253925f9666da0052ed3eeef31f1c8d744a7cd6c15dafb759dcac2')
    c.use(H.parent/'Distribution.md','755985a5b01adaaa6d175db93529ff002c832f4d317579892f45dd3887c604e4')
    c.use(H/'ge.py')
    stocks,prices=c.read()
    reports=c.loadreported()
    rows,book,_=c.qualify(stocks,prices,reports['Signals'])
    return reports,rows,book,prices
def combo(rows):
    def ratio(shift,rounded=False):
        def value(usd,shares,sign):
            val=(D(usd)+sign*shift)/shares
            return val.quantize(D('0.01')) if rounded else val
        before=value(10030569,78591,-1)
        after=value(2269667979,13607938,1)
        distributed=value(1139964478,3465675,1)
        return (4*after+distributed)/(4*before)-1
    x=[r for r in rows if r['year']=='2025']
    c.must(x[4]['ticker']=='META' and x[4]['sixth']=='GE','membership')
    lo=ratio(D('-0.5')); hi=ratio(D('0.5'))
    c.must(lo>x[4]['prior'],'fails condition')
    ranks={sum(v['prior']>r for v in x)+1 for r in [lo,hi,ratio(0,True)]}
    c.must(len(ranks)==1,'unstable order')
    return dict(rank=ranks.pop(),META=x[4]['prior'],GE_adjusted=x[4]['sixth_return'],
                gross_combined=ratio(0),gross_cent=ratio(0,True),low=lo,high=hi,
                lower_advantage_pp=(lo-x[4]['prior'])*100)
def play(prices,months,book,start,n,fee):
    periods=list(months)
    j=periods.index(start); stop=periods[j+n-1]; terminal=months[stop][-1]
    cash=D(40000)
    units={}; charges=D(0); buys=sales=closed=0; crossing={}; monthly={}; positions={}
    def market(s,d):return units[s]*prices[d][s]
    def sell(s,q,d):
        nonlocal cash,charges,sales,closed
        v=q*prices[d][s];cost=v*fee+1
        charges+=cost;cash+=v-cost;sales+=1
        units[s]-=q
        if not units[s]:
            del units[s]
            closed+=1
    for i in range(j,j+n):
        m=periods[i]; days=months[m]
        prev=months[periods[i-1]][-1]
        for s in units:c.must(all(s in prices[d] for d in days[:1]),'missing held at start')
        if i==j or m.endswith('-01'):
            names=book[m[:4]]
            c.must(len(set(names))==5 and 'GEV' not in names,'roster')
            target=(cash+sum(market(s,prev) for s in units))/5
            sale={}
            for s,q in units.items():
                diff=market(s,prev)-target
                if s not in names:sale[s]=q
                elif diff>=25:sale[s]=diff/prices[prev][s]
            if m=='2026-01' and 'GE' in units:
                crossing=dict(sale_day=days[0],december_Ge_value=market('GE',prev),target=target,
                              sold_value=sale.get('GE',0)*prices[days[0]]['GE'],buys_day=days[3])
            for s,q in sale.items():sell(s,q,days[0])
            valuation,entry=(days[2],days[3]) if sale else (prev,days[0])
            for s in units:c.must(all(s in prices[d] for d in days),'missing retained price')
            if crossing:
                c.must('GE' in units,'GE should be retained')
                crossing.update(retained_value=market('GE',valuation))
            budget=(cash+sum(market(s,valuation) for s in units))/5
            shortage={s:budget-units.get(s,D(0))*prices[valuation][s] for s in names}
            demand={s:v for s,v in shortage.items() if v>=25}
            multiplier=min(D(1),max(D(0),cash-len(demand))/(1+fee)/sum(demand.values())) if demand else 0
            if crossing:crossing['additional_ge_purchase']=demand.get('GE',0)*multiplier
            for s,v in demand.items():
                if not multiplier:continue
                payment=v*multiplier
                c.must(all(s in prices[d] for d in days if d>=entry),'missing purchased price')
                units[s]=units.get(s,D(0))+payment/prices[entry][s]
                cost=payment*fee+1
                cash-=payment+cost; charges+=cost; buys+=1
            c.must(cash>=D('-1e-19'),'overdraft')
        else:
            for s in units:c.must(all(s in prices[d] for d in days),'missing held price')
        monthly[m]=cash+sum(market(s,days[-1])*(1-fee)-1 for s in units)
    for s,q in list(units.items()):
        positions[s]=market(s,terminal)*(1-fee)
        sell(s,q,terminal)
    c.must(abs(cash-monthly[stop])<D('1e-20'),'terminal')
    return dict(cash=cash,fees=charges,buys=buys,sales=sales,closures=closed,positions=positions,
                last_reset=crossing,months=monthly)
def run():
    reports,rows,book,quotes=load()
    lock=c.emit('GESeal.json',dict(inputs=c.USED))
    if sys.argv[1:]==['freeze']:
        print(lock)
        return
    months={m:list(g) for m,g in itertools.groupby(quotes,key=lambda d:d[:7])}
    baseline={};errors=[]
    tests=[r for r in reports['Accounts'] if int(r['months']) in (126,12,16)]
    for row in tests:
        case=row['cost'];s=row['start'];n=int(row['months'])
        r=play(quotes,months,book,s,n,c.CHARGES[case])
        baseline[case,s,n]=r
        for k in ('cash','fees'):errors.append(abs(r[k]-D(row[k])))
        for k in ('buys','sales','closures'):c.must(r[k]==int(row[k]),k)
    c.must(len(tests)==454 and max(errors)<D('1e-5'),'original match')
    evidence=combo(rows)
    revised={**book,'2025':[s if s!='META' else 'GE' for s in book['2025']]}
    output={};events=[];summary={}
    for case,fee in c.CHARGES.items():
        summary[case]={}
        for n in (126,12,16):
            cases=sorted(s for lab,s,h in baseline if lab==case and h==n)
            c.must(len(cases)=={126:1,12:115,16:111}[n],'window count')
            fresh=[];diff=0
            for s in cases:
                old=baseline[case,s,n]
                r=play(quotes,months,revised,s,n,fee)
                impact=r['cash']-old['cash']
                changed=any(d.startswith('2025-') for d in old['months'])
                c.must(changed==(abs(impact)>D('1e-5')),'late impact')
                diff+=changed
                hit=n!=126 and r['cash']>=40000+4000*n
                if hit:fresh.append(s)
                events.append(dict(cost=case,start=s,months=n,old=old['cash'],new=r['cash'],difference=impact,
                                 fees=r['fees'],buys=r['buys'],sales=r['sales'],closures=r['closures'],hit=hit))
                if hit or n==126 or (s,n) in [('2025-01',12),('2025-03',16),('2025-07',12)]:
                    result=dict(cash=r['cash'],original_cash=old['cash'],fees=r['fees'],difference=impact,
                                buys=r['buys'],sales=r['sales'],closures=r['closures'],
                                january_2026=r['last_reset'])
                    if hit:
                        surplus=r['cash']-40000-4000*n
                        p=r['positions']
                        result.update(surplus=surplus,drop_all=surplus/sum(p.values()),
                                      drop_chips=surplus/(p['MU']+p['INTC']),monthly=r['months'])
                    output[f'{case}_{s}_{n}']=result
            summary[case][n]=dict(count=len(cases),changed=diff,hits=fresh)
    result=dict(inputs=lock,signal=evidence,original_error=max(errors),accounts=output,windows=summary,
                table_sha256=c.emit('GECases.csv',events))
    print(c.emit('GE.json',result))
    print(json.dumps(evidence,default=str))
    for k,v in output.items():print(k,v['cash'],v.get('drop_chips'),v['closures'])
    print(summary)
if __name__=='__main__':run()
