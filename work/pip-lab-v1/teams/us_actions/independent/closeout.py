"""Rebuild every withheld original account and challenge the shorter accounting."""
from pathlib import Path
from collections import Counter
from fractions import Fraction as F
from datetime import date
import csv,io,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from diagnostics import inspect,audit_keys,final,DAYS,LOC,ENDS,SYMBOLS,ALLOCATION,entry,BASE,asdate
from action_checks import quarter
from market_source import safe,digest,obj,runtime,encode,check,write_or_check
PINS={'../discrete/Withheld.csv':'e04b934c9d724812e48eb6808619de00e128ad8a33e689398e1b9ac079eeaad8',
      '../discrete/Holds.json':'a323d4cfd7e5535165cd73724a25b271a358beb130058fb5faf7c764bee15baa',
      'ShortMatch.json':'5e6d07a09e23680c17893ac390e0884c3cbeaae48b43336effb128522b0111dc',
      'ShortReview.json':'6eaf107a3139442d47965637d92c19f86be4f85e4c31cf6a66f97a5a5095b8f0',
      'CoverageMatch.json':'81e0460b8a1312abd8abf39ff8b3eae393e908a2426990464a5633a5a7661fdf'}
def read(b):return list(csv.DictReader(io.StringIO(b.decode('ascii')),strict=True))
def amount(q):
    z=F(q)*10**12
    check(z.denominator==1,'exact dollar')
    n=abs(z.numerator)
    return (('-'if z<0 else '')+f'{n//10**12}.{n%10**12:012}').rstrip('0').rstrip('.')
def withheld(files):
    rec,tables=audit_keys()
    final(rec)
    report,gaps,holds,_=inspect(rec,tables)
    calendar={('year',a,b)for a,b in zip(ENDS,ENDS[12:])}
    calendar.add(('continuous',DAYS[0],max(set(DAYS)-set(gaps))))
    price=tables['prices']
    rows=read(files['../discrete/Withheld.csv'])
    cases={(r['period'],asdate(r['start']),asdate(r['end']),r['path'],int(r['capital']),int(r['bp'])):r for r in rows}
    check(len(cases)==len(rows)==2128,'withheld scenarios')
    exposure=Counter()
    active_issues=Counter()
    issues={}
    for s,y,q in report['dividends']['missing_quarters']:
        first=min(d for d in DAYS if quarter(d)==(y,q))
        issues[f'{s} unverified dividend {y} Q{q}']=f'{s} {first} quarterly dividend count'
    for k in report['split_conflicts']:
        s=k['ticker']
        d=k['day']
        issues[f'{s} disputed split {d}']=f'{s} {d} unverified split'
    for phase,a,b in sorted(calendar):
        sequence=DAYS[LOC[a]:LOC[b]+1]
        absent=[d for d in sequence if d in gaps]
        missing=sum(len(gaps[d])for d in absent)
        check(absent,'must withhold')
        for path,wts in ALLOCATION.items():
            selected={s:w for s,w in zip(SYMBOLS,wts)if w}
            seen={(d,s)for d,s in holds if d in sequence[1:] and s in selected}
            if phase=='year' and seen:exposure[path]+=1
            for rate in (5,20):
                for cap in (8,40000):
                    r=cases.pop((phase,a,b,path,cap,rate))
                    check(r['decision']=='withheld','no path')
                    check([int(r[x])for x in ['dates','incomplete_dates','missing_closes']]==[len(sequence),len(absent),missing],'gaps')
                    check((r['first_gap'],r['last_gap'])==(str(min(absent)),str(max(absent))),'gap dates')
                    if any((a,s) not in price for s in selected):
                        expected=['entry unknown']
                    else:
                        owned={s for s,w in selected.items()if entry(cap*BASE*w//10,price[a,s][0],rate)[0]}
                        expected=sorted({issues[label]for d,s in seen if s in owned for label in holds[d,s]})
                    check(expected==sorted(t for t in r['action_issues_if_held'].split(' | ')if t),'ownership')
                    if expected:active_issues[f'{phase}_{cap}']+=1
    check(not cases,'full reconstruction')
    lead=obj(files['../discrete/Holds.json'])
    check(exposure==lead['annual_action_holds_assuming_positive_exposure']==obj(files['CoverageMatch.json'])['eligibility']['action_only_holds_assuming_positive_exposure'],'admissions')
    return dict(annual_starts=132,annual_withheld=2112,continuous_withheld=16,action_flags_or_missing_entry=dict(active_issues),
                action_only_affected_starts_assuming_positive_exposure=dict(exposure),rows=len(rows),differences=0)
def challenge(files):
    report=obj(files['ShortReview.json'])
    for k,v in report['outputs'].items():check(digest(safe(HERE/('Short'+k+'.csv')))==v,'short pins')
    ledger=read(safe(HERE/'ShortLedger.csv'))
    components=read(safe(HERE/'ShortComponents.csv'))
    months=read(safe(HERE/'ShortMonthly.csv'))
    result={}
    for case in ledger:
        k=tuple(case[x]for x in ('path','capital','bp'))
        selector=lambda r:tuple(r[x]for x in ('path','capital','bp'))==k
        assets=list(filter(selector,components))
        m=list(filter(selector,months))
        check(len(m)==7 and len(assets)==3,'individual rows')
        stats=report['accounts']['_'.join(k)]
        raw_move=sum(F(a['exit_value'])-F(a['entry_value'])for a in assets)
        fees=sum(F(a['entry_cost'])+F(a['exit_cost'])for a in assets)
        claims=sum(F(a['gross_claim'])for a in assets)
        net=F(case['net'])
        check(raw_move-fees+claims==net and net==sum(F(row['change'])for row in m),'economic reconciliation')
        if k[1]=='8':
            check(net==fees==claims==raw_move==0 and F(case['proceeds'])==8,'idle')
            continue
        before_costs=net+fees
        without_later=net-F(stats['claims_single_source'])
        end_cash_only=net-claims
        six=F(stats['net_full'])
        check(end_cash_only<=without_later<=net<before_costs<0 and six<0 and max(F(r['change'])for r in m[:-1])<4000,'contrary test')
        result['_'.join(k)]=dict(price_change=amount(raw_move),buy_and_sale_charges=amount(fees),gross_claims=amount(claims),
              net_excluding_all_claims=amount(end_cash_only),net_excluding_single_source_claims=amount(without_later),
              net_including_claims=amount(net),net_before_all_modeled_charges_including_claims=amount(before_costs),
              months_at_target=int(case['hits']),six_complete_change=amount(six),partial_december=amount(F(m[-1]['change'])))
    return result
def main():
    runtime()
    inputs={k:safe((HERE/k).resolve())for k in PINS}
    check({k:digest(b)for k,b in inputs.items()}==PINS,'pins')
    result=dict(script=digest(safe(Path(__file__))),inputs=PINS,withheld=withheld(inputs),fixed_inventory_cost_identity=challenge(inputs))
    print(write_or_check('Closeout.json',encode(result)))
if __name__=='__main__':main()
