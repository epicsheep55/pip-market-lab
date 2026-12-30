"""Independent black-box exercise of the lead's research calculation with invented prices."""
import sys,datetime
from pathlib import Path
from decimal import Decimal as D
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import reconcile as ver
import check
sys.path.insert(0,str(here.parent))
import annual_signal as s
date=datetime.date
ds=date.fromisoformat
def challenge():
    ref=ver.readpin()
    rows=check.inputrows()
    filings=[]
    for (sym,year),obs in ref.items():
        if 'financials_pass' not in obs: continue
        x=rows[sym,year]
        def yr(n):
            q=rows[sym,n]
            return s.Annual(n,q['revenue'],q['operating'],q['net'],q['operations_cash'],q['invested_cash'],
                            check.shares(q)//x['split_multiplier'],q['compensation'])
        filings.append(s.Filing(sym,ds(x['fiscal_end']),ds(x['filed']),yr(year),yr(year-1)))
    all_checks={}
    def test(k,a,b):
        assert k not in all_checks and a==b,(k,a,b)
        all_checks[k]=a
    def screen(sym,day,series=filings,amount=None,factor=1,**override):
        price=None if amount is None else s.Close(sym,day,D(amount),'RAW_USD',factor)
        return s.month_screen(sym,day,series,price,**dict({'session_verified':True,'filings_complete':True,
                                                           'actions_complete':True},**override))
    for f in filings:
        key=f.ticker,f.now.year
        obs=ref[key]
        label=str(key)
        test(label+' gates',f.tests(),dict(revenue=obs['sales_up'],margin=obs['margin_held'],cash=obs['cash_per_share_positive_and_up']))
        for tag,k,when in [('as_filed',1,date(f.filed.year,3,31)),('normalized',rows[key]['split_multiplier'],date(f.filed.year,7,31))]:
            cent=obs['illustrative_'+tag+'_price']['max_cents']
            test(label+tag+' price',int(100*f.boundary(k)),cent)
            for delta,outcome in [(0,'RESEARCH_MATCH'),(1,'PRICE_MISS')]:
                test(label+tag+' '+str(delta),screen(f.ticker,when,amount=D(cent+delta)/100,factor=k),
                     outcome if obs['financials_pass'] else 'BUSINESS_MISS')
    base=filings[0]
    assert base.ticker=='NVDA' and base.now.year==2024
    day=ds('2024-07-31')
    test('filing later than review',screen('NVDA',base.end), 'UNKNOWN_FILING')
    test('filing date equal',screen('NVDA',base.filed), 'UNKNOWN_FILING')
    test('prior filing still valid',screen('NVDA',day), 'UNKNOWN_PRICE')
    test('duplicate',screen('NVDA',day,filings+[base]),'UNKNOWN_DUPLICATE')
    test('age 395',screen('NVDA',base.filed+datetime.timedelta(days=395),[base]),'UNKNOWN_PRICE')
    test('age 396',screen('NVDA',base.filed+datetime.timedelta(days=396),[base]),'UNKNOWN_STALE')
    test('financial veto',screen('GOOGL',ds('2026-03-31'),amount='0.01'),'BUSINESS_MISS')
    test('old report on new release date',screen('GOOGL',ds('2026-02-05')),'UNKNOWN_PRICE')
    test('post split correct factor',screen('NVDA',day,amount='40',factor=10),'PRICE_MISS')
    test('post split missing proof',screen('NVDA',day,amount='40',factor=1,actions_complete=False),'UNKNOWN_COVERAGE')
    test('deliberately wrong factor and falsely asserted coverage',screen('NVDA',day,amount='40',factor=1),'RESEARCH_MATCH')
    for k in ['session_verified','filings_complete','actions_complete']:
        test('uncertain '+k,screen('NVDA',day,amount='5',**{k:False}),'UNKNOWN_COVERAGE')
    for label, wrong in [('class C ticker',('GOOG',day,D(1),'RAW_USD',1)),('adjusted close',('GOOGL',day,D(1),'ADJ',1)),
                         ('missing factor',('GOOGL',day,D(1),'RAW_USD',None)),('negative',('GOOGL',day,D(-1),'RAW_USD',1))]:
        try:s.Close(*wrong)
        except ValueError:test(label,True,True)
        else:raise AssertionError(label)
    return dict(script=check.sha(Path(__file__).read_bytes()),
                independent=ver.seal,lead_function=check.sha((here.parent/'annual_signal.py').read_bytes()),
                calendar='Synthetic test dates and invented prices only. No market price or verified session.',
                total_matches=len(all_checks),examples=all_checks)
if __name__=='__main__':ver.save('Challenge.json',challenge())
