"""Reconcile the two separately written continuation ledgers at every decision."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixed import *
SIDE=HERE/'evidence/round16/calculator'
LOCAL='7f7de6894280abab20546e6508650d13a84022c5e34d9c88a42b29dca1db082f'
REMOTE='03b91f21d3afca1ad219c10a4694acadebd8c48440217fef98ce46439a6d5a4e'
def stored():
    assert hashed(HERE2/'Receipt.json')==LOCAL and hashed(SIDE/'Receipt.json')==REMOTE
    rec=data(HERE2/'Receipt.json')
    assert rec['seal']==hashed(HERE2/'Inputs.json')
    assert data(HERE2/'Inputs.json')['frozen']==frozen()
    for name,pin in rec['files'].items():assert hashed(HERE2/name)==pin
    ext=data(SIDE/'Receipt.json')
    for name,pin in (ext['code']|ext['outputs']).items():assert hashed(SIDE/name)==pin
    assert ext['inputs']['continuation/Plan.md']==hashed(HERE2/'Plan.md')
    assert not ext['unavailable'] and ext['cleared']==rec['passed']
    return rec
def index(dir,what,keys):
    entire=list(rows(dir/(what+'.csv')))
    result={tuple(r[t]for t in keys):r for r in entire}
    assert len(result)==len(entire)>0
    return result
def match(a,b,same,renames):
    assert all(D(a[k])==D(b[k]) for k in same.split()),same
    for x,y in renames.items():assert D(a[x])==D(b[y]),(x,y,a[x],b[y])
def main(save):
    rec=stored()
    paired={}
    for label,keys in [('Reviews','decision'),('Sales','decision'),('Renewals','decision scheduled'),('Accounts','')]:
        cols=['period','micro']+keys.split()
        aa=index(HERE2,label,cols)
        bb=index(SIDE,label,cols)
        assert aa.keys()==bb.keys() and len(aa)==rec['length'][label]
        paired[label]=aa,bb
    effects=index(HERE2,'Effects',('period','micro'))
    grouped=defaultdict(list)
    checked=Counter()
    paid=Counter()
    closed=Counter()
    reviews,other_review=paired['Reviews']
    transactions,other_tx=paired['Sales']
    renewals,other_renewal=paired['Renewals']
    amounts,other_accounts=paired['Accounts']
    for k,r in reviews.items():
        side=other_review[k]
        assert {'no_pick':'blank','closed':'bought'}.get(r['state'],r['state'])==side['status'] and r['symbol']==side['symbol']
        assert not r['note'] and (r['state']=='closed')==(k in transactions)
        if r['state']=='closed':match(transactions[k],side,'units debit',{})
        if r['source']:checked[r['source']]+=1
    for k,d in renewals.items():
        r=other_renewal[k]
        z=transactions[k[:3]]
        assert d['symbol']==r['symbol']==z['symbol']
        assert d['close_hour']==r['quote_hour'] and d['decision_utc']==r['decision_at']
        assert v.epoch(d['close_hour'])+2*v.H==v.epoch(d['scheduled'])==v.epoch(d['decision_utc'])+v.H
        assert d['action']==('horizon' if r['room']=='0' else 'extend' if r['extended']=='1'else 'flat_or_down')
        match(d,r,'estimate',{'threshold':'hurdle'})
        match(z,r,'units debit',{})
        grouped[k[:3]].append(d)
    highwater=defaultdict(lambda:D(8))
    for k,r in sorted(transactions.items()):
        t=other_tx[k]
        assert all(r[q]==t[q] for q in ('symbol','entry','exit','reason'))
        assert r['first_exit']==t['day_exit'] and r['first_reason']==t['day_reason']
        match(r,t,'units buy sell debit credit net settled',dict(hours='duration',first_sell='day_sell',first_net='day_net',
            first_credit='day_credit',renewals='extended'))
        assert int(t['attempts'])==len(grouped[k])
        assert sum(x['action']=='extend' for x in grouped[k])==int(t['extended'])
        assert D(r['net'])-D(r['first_net'])==D(t['hold_delta'])
        acct=k[:2]
        assert D(r['debit'])<=v.terms(highwater[acct])==D(t['cap'])
        paid[acct]+=D(r['debit'])
        closed[acct]+=D(r['credit'])
        highwater[acct]+=D(r['net'])
        assert D(r['settled'])==highwater[acct]
    for acct,r in amounts.items():
        q=other_accounts[acct]
        assert r['top']==q['best_asset']
        match(r,q,'sales cash control passive no_best no_asset positive stops delta drawdown unresolved',
                        dict(best='best_sale',top_net='asset_net',extended='extended_sales',renewals='extensions'))
        match(effects[acct],q,'added',dict(shared='common',foregone='displaced',sale_effect='hold_delta',
                   new_first_day='added_net',displaced='displaced_net',first_day_change='size_delta',total_change='delta'))
        assert paid[acct]==D(q['paid']) and closed[acct]==D(q['received'])
        assert D(q['cash'])==8+closed[acct]-paid[acct]==highwater[acct]
        assert int(r['clear'])==int(all(rec['checks']['|'.join(acct)].values()))
        assert D(q['missing'])==D(q['unresolved'])==D(q['outstanding_debit'])==0
    assert checked.total()==sum(int(a['reused'])+int(a['calculated'])for a in amounts.values())
    extras=sum(q['action']=='extend'for q in renewals.values())
    proof=dict(program=hashed(HERE2/'check.py'),operator=LOCAL,calculator=REMOTE,coverage=rec['length'],
               passed=rec['passed'],extensions=extras,source_lookups=dict(checked),skipped_unresolved=0)
    print(keep(HERE2/'Agreement.json',pack(proof),save),rec['length'],extras,dict(checked),rec['passed'])
if __name__=='__main__':
    op,=sys.argv[1:]
    assert op in ('save','verify')
    main(op=='save')
