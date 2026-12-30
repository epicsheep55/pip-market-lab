"""Cross-check signal code against the original engine on the reviews actually reached."""
from pathlib import Path
import json,sys,csv,math
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import model
ENGINE=HERE.parent.parent/'engine'
sys.path.insert(0,str(ENGINE))
import rules as original

def score(books,t):
    indicators=[]
    for s in model.SYMS:
        b=books[s]
        try:
            history=[b[h] for h in range(t-168*model.H,t,model.H)]
        except KeyError:
            return 'missing'
        # Conventional row contains trade count and buy-side turnover. Leave both unavailable.
        values=[(float(a.o),float(a.h),float(a.l),float(a.c),float(a.t),math.nan,math.nan) for a in history]
        z=original.row(values)
        assert math.isnan(z[7])
        indicators.append(z)
    j=original.pick(11,indicators,[s+'USDT' for s in model.SYMS],None)
    return '' if j is None else model.SYMS[j]

def synthetic():
    from random import Random
    rng=Random(217)
    freq=Counter()
    for k in range(180):
        books={}
        for s in model.SYMS:
            b={}
            price=100.
            for j in range(-168,0):
                change=rng.uniform(-.025,.025)+(k%3-1)*.007
                new=price*(1+change)
                b[j*model.H]=model.Candle(price,max(price,new),min(price,new),new,100,100*price)
                price=new
            books[s]=b
        x=score(books,0)
        assert x==(model.Picker(books)(0) or '')
        freq[x]+=1
    assert len(freq)==8
    print('180 invented histories matched original rankings',dict(freq))

def audit():
    for receipt in ['Transport.json','Freeze.json','Source.json','ledger/Receipt.json']:
        if receipt.startswith('ledger'):
            for f,h in json.loads((HERE/receipt).read_text('ascii'))['sha256'].items():
                assert model.digest(HERE/'ledger'/f)==h
        else: model.pins(receipt)
    books,meta=model.load()
    reached={}
    cases=Counter()
    with (HERE/'ledger/AdmissionUSD.csv').open('r',encoding='utf8',newline='') as fp:
        for r in csv.DictReader(fp):
            if r['status'] in ['late','cash','full']:
                assert not r['symbol']
                continue
            t=int(r['D'])
            if t not in reached: reached[t]=score(books,t)
            assert r['symbol']==reached[t],(r,reached[t])
            cases[r['case']]+=1
    proof=dict(original_sha256=model.digest(ENGINE/'rules.py'),checker_sha256=model.digest(Path(__file__)),case_reviews=cases,
               total=sum(cases.values()),distinct_hours=len(reached),original_nominations=dict(Counter(reached.values())))
    with (HERE/'RankAgreement.json').open('x',encoding='ascii') as fp:
        json.dump(proof,fp,indent=2)
        fp.write('\n')
    print(proof)

if __name__=='__main__':
    if sys.argv[1:]==['synthetic']: synthetic()
    elif sys.argv[1:]==['released']: audit()
    else: raise ValueError('synthetic or released')
