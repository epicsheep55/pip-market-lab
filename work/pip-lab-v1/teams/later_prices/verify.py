"""Assertions about earlier, already-published broad rows and independent reconstruction."""
import csv
import io
import json
from local import check, LAB, HERE, MONTHS, ts, H, read, encode


def prove_old(cal,portfolio,pins):
    def row(path):
        return json.loads(read(LAB/path,pins[path]))
    def scale(file):
        return row('teams/scale_question/'+file+'.json')
    old=row('run01/arm-11.json')['books']['majors']
    orig,=[r for r in old['outcomes'] if r['phase']=='validation' and r['scenario']=='standard']
    reviews,events=cal['reviews'],cal['events']
    check(len(reviews)==orig['audit']['reviews']==736 and len(events)==orig['n']==124)
    check(sum(r[3] is not None for r in reviews)==orig['audit']['signals']==421)
    for label,why in [('overlap','busy'),('window_end','late')]:
        check(orig['audit'][label]==sum(r[4]==why for r in reviews),label)
    check(orig['audit']['stop']==sum(r[4]=='stop' for r in events)==3)
    controls=scale('Controls')['validation']
    check(cal['sol_ratio']==controls['ratio_hex'])
    original=[r for r in scale('Original') if r['window']=='validation']
    cash=8_000_000
    for e,r,v,old in zip(events,original,portfolio['small|standard']['changes'],orig['trades'],strict=True):
        d,s,b,t,why,ratio=e
        cash+=v
        check([d,s,b,t,why,620000,round(float.fromhex(ratio),12),v,cash]==old,'original sale')
        check(e==[r[x] for x in ['decision','symbol','entry','sale','reason','ratio_hex']],'old hex ratio')
    check(portfolio['small|standard']['account']['sol']==orig['hold_sol'])
    check(portfolio['small|standard']['account']['draw']==orig['draw'])
    book=scale('Accounts')
    month=scale('Monthly')
    extra=scale('Details')
    file='teams/scale_question/Sales.csv'
    all_prices=list(csv.DictReader(io.StringIO(read(LAB/file,pins[file]).decode('ascii'))))
    for key,current in portfolio.items():
        case,rate=key.split('|')
        def keep(rows):
            return [r for r in rows if r['case']==case and r['rate']==rate and r['window']=='validation']
        expected,=keep(book)
        check(encode(current['account'])==encode(expected),'account '+key)
        check(encode(current['monthly'])==encode(keep(month)),'monthly '+key)
        more,=keep(extra)
        check(current['no_sale_end']==more['cuts']['sale']['budget_end'],'sale omission')
        check(current['no_month_end']==more['cuts']['month']['budget_end'],'month omission')
        sales=keep(all_prices)
        check([int(x['net']) for x in sales]==current['changes'],'priced sale '+key)
        funded=[r for r in sales if r['budget_end']]
        check(current['funded']==len(funded) and current['funded_change']==sum(int(x['net']) for x in funded))
    return dict(old_reviews=len(reviews),signals=421,sales=len(events),priced_changes=124*len(portfolio),
                old_accounts=len(portfolio),old_months=len(MONTHS['validation'])*len(portfolio),old_omissions=2*len(portfolio))


def equal(expected,other):
    check(type(expected) is type(other),'value type')
    if isinstance(expected,list):
        check(len(expected)==len(other),'list size')
        return sum(equal(a,b) for a,b in zip(expected,other,strict=True))
    if isinstance(expected,dict):
        check(expected.keys()==other.keys(),'dictionary keys')
        return sum(equal(expected[k],other[k]) for k in expected)
    check(expected==other,'payload')
    return 1


def independent(lead,peer):
    verified={}
    for name in lead:
        l=read(HERE/name,lead[name])
        r=read(HERE/'replay'/name,peer[name])
        verified[name]=dict(values=equal(json.loads(l),json.loads(r)),lead=lead[name],peer=peer[name],identical=l==r)
    return verified
