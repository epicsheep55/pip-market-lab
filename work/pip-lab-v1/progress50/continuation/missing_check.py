"""Identity, lot, decision and cash checks, plus one evaluation of the prior bounds."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fractions import Fraction as F
from missing import *
C=HERE/'evidence/round17/calculator'
FIRST='a19d3fb278dcc5ef2353762f1cdbc1aadb106c1cbbd121f250b3c5da536bef6e'
SECOND='313c254c1de03fd74106d862e33802ad50d52ea7a81cf52b8bef86635ac078d9'
def verify():
    src,choices=original()
    assert hashed(HERE2/'Missing-receipt.json')==FIRST
    assert hashed(C/'Receipt.json')==SECOND
    a=data(HERE2/'Missing-receipt.json')
    b=data(C/'Receipt.json')
    assert a['pins']==hashed(HERE2/'Missing-input.json') and src==data(HERE2/'Missing-input.json')
    for path,h in a['files'].items():assert hashed(HERE2/path)==h
    for path,h in b['outputs'].items():assert hashed(C/path)==h
    assert b['inputs']['continuation/Missing.md']==src['plan'] and not b['missing'] and not b['unresolved']
    assert b['source_sha256']==hashed(C/'reuse.py')
    coverage={}
    def index(path,columns):
        seq=list(rows(path))
        table={tuple(r[x]for x in columns):r for r in seq}
        assert len(table)==len(seq)>0
        return table
    k1=['period','omitted','micro']
    k2=k1+['decision']
    ac=index(HERE2/'Missing-accounts.csv',k1)
    ac2=index(C/'Accounts.csv',k1)
    ledger=index(HERE2/'Missing-sales.csv',k2)
    ledger2=index(C/'Sales.csv',k2)
    assert ac.keys()==ac2.keys() and len(ac)==32
    assert ledger.keys()==ledger2.keys()and len(ledger)==a['sales']==b['sales']
    cash=defaultdict(lambda:D(8))
    count=Counter()
    identities=set()
    busy={}
    for k,r in sorted(ledger.items()):
        q=ledger2[k]
        z=k[:3]
        p,omitted,m,decision=k
        assert r['symbol']==q['symbol']==choices[p,omitted][decision] and r['symbol']not in omitted.split('+')
        assert decision>busy.get(z,'')
        busy[z]=r['exit']
        assert all(r[f]==q[f] for f in ('entry','exit','reason'))
        assert all(D(r[f])==D(q[f])for f in ('units','buy','sell','debit','credit','net','settled'))
        assert int(r['renewals'])==int(q['extended'])
        assert D(r['debit'])<=v.terms(cash[z])
        cash[z]+=D(r['credit'])-D(r['debit'])
        assert cash[z]==D(q['settled'])
        count[z]+=1
        identities.add((p,m,decision,r['symbol'],D(r['units'])))
    reviews=0
    for k,r in ac.items():
        q=ac2[k]
        assert count[k]==int(r['sales']) and cash[k]==D(r['cash'])
        assert all(D(r[f])==D(q[f]) for f in ('sales','cash','no_best','no_asset','daily','full','unresolved','busy','blank','late'))
        assert int(r['refusals'])==int(q['failed_close'])+int(q['failed_open'])
        assert not D(q['outstanding_debit']) and not D(q['missing']) and not D(q['unresolved'])
        assert sum(int(r[f])for f in ('blank','busy','late','refusals','sales'))==int(q['reviews'])
        reviews+=int(q['reviews'])
    assert reviews==2*src['review_rows']==57344
    return dict(nominations=src['review_rows'],checks=reviews,sales=len(ledger),lots=len(identities),
                 repeated=len(ledger)-len(identities),accounts=len(ac))
def bounds_check():
    base=HERE/'mix/Result.json'
    support=DIR/'Extension.json'
    assert hashed(base)=='0ba69d1f4a626ba084e076cc031f3109e6cac0940569d4e868e1895640d850db'
    assert hashed(support)=='4bbbd14559abdaa3f0593d9dd361572ad51abaa068b1a43e2c4ab92c5fcb822d'
    assert all(a['old_simple_holds'] and a['old_tight_holds']for a in data(support)['checks'])
    gains=defaultdict(Counter)
    for r in rows(HERE2/'Sales.csv'):
        if r['period']=='later':gains[r['micro']][r['symbol']]+=F(r['net'])
    assert len(gains)==4
    out=[]
    for m,values in gains.items():
        tested=data(base)['tests'][m]
        net=sum(values.values())
        for w,n in ((F(19,20),'simple'),(F(tested['weight_zec']),'upper')):
            amount=net-values['ZEC']*w-values['SOL']*(1-w)
            assert amount<=F(tested[n])
            out.append(dict(micro=m,method=n,weight=w,net=amount,prior=F(tested[n])))
    return out
def main(save):
    report=verify()
    proof=dict(calculation=hashed(HERE2/'missing_check.py'),first=FIRST,second=SECOND,
                coverage=report,prior_limits=bounds_check())
    print(keep(HERE2/'Missing-agreement.json',pack(proof),save),report)
if __name__=='__main__':
    op,=sys.argv[1:]
    assert op in ('save','verify')
    main(op=='save')
