"""Read-only PIP-446 verification. Run with Python 3.12 -B -I -S from the lab root."""
import csv, json, re, runpy, sys
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[1]
PIN='b5437abb7774859ff00704ce15ca7bc4e0bcb65b4ff05a48dfdcd130c1fb10cc'
NAMES=set('challenge account availability calendar critic independence lookup novelty overlap prices recount reference timing'.split())

def data(name):
    return json.loads((ROOT/name).read_bytes())

def rows(name):
    with (ROOT/name).open(encoding='ascii',newline='') as f:
        return list(csv.DictReader(f,strict=True))

def check_files():
    assert sha256((ROOT/'Proofs.json').read_bytes()).hexdigest()==PIN
    proofs=data('Proofs.json')
    assert len(proofs)==26
    for name,expected in proofs.items():
        p=ROOT/name
        assert p.resolve()==p and p.is_relative_to(ROOT) and sha256(p.read_bytes()).hexdigest()==expected,name
        if p.suffix=='.md':
            for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
                ref=(p.parent/link).resolve()
                assert ref.is_relative_to(LAB) and ref.is_file(),(name,link)
    people=data('Owners.json')
    assert len(people)==len(NAMES)==len({p['file'] for p in people})==13
    assert {p['id'] for p in people}==NAMES
    assert len({p['task'] for p in people})==13
    for p in people:
        assert set(p)=={'id','file','task'} and p['task'] and p['file'] in proofs
        assert p['id']=='challenge' or p['file'].startswith(p['id']+'/')

def key(r):
    return r['window'],r['feed'],str(r['micro'])

def audit_calendar(review):
    grid=rows('Schedule.csv')
    book=rows('Sales.csv')
    ledger=rows('Reviews.csv')
    assert len(grid)==4872 and len(ledger)==9744 and len(book)==660
    choices={r['decision']:r for r in rows('../../progress50/ideas/round47/breadth/Choices.csv')}
    assert len(choices)==1948
    end=datetime.fromisoformat('2026-12-01T00:00Z')
    for summary in rows('Summary.csv'):
        k=key(summary)
        w,f,m=k
        first=datetime.fromisoformat(('2025' if w=='full' else '2026')+'-08-01T00:00Z')
        schedule=[r for r in grid if (r['window'],r['feed'])==k[:2]]
        group=[r for r in ledger if key(r)==k]
        sales={r['decision']:r for r in book if key(r)==k}
        assert len(sales)==int(summary['sales'])
        assert len(group)==int((end-first)/timedelta(hours=6))
        occupied=first-timedelta(hours=1)
        totals=Counter()
        for i,(r,source) in enumerate(zip(group,schedule,strict=True)):
            t=first+timedelta(hours=6*i)
            original=t-timedelta(days=7)
            prior=original.strftime('%Y-%m-%dT%H:%MZ') if original>=first else ''
            sym=choices[prior][f] if prior else ''
            assert r['decision']==source['decision']==t.strftime('%Y-%m-%dT%H:%MZ')
            assert r['symbol']==source['symbol']==sym
            assert source['source']==r['source']==prior
            assert int(source['unavailable'])==int(not prior)
            assert source['current']==choices[r['decision']][f]
            status=r['status']
            if not prior:
                expected='unavailable'
            elif not sym:
                expected='blank'
            elif occupied>=t:
                expected='busy'
            elif t+timedelta(hours=25)>=end:
                expected='late'
            elif r['decision'] in sales:
                sale=sales[r['decision']]
                assert sale['symbol']==sym and sale['decision']==r['decision']
                occupied=datetime.fromisoformat(sale['exit'])
                assert t+timedelta(hours=1)<=occupied<=t+timedelta(hours=25)<end
                expected='bought'
            else:
                assert status in ('close','open')
                expected=status
            assert status==expected
            totals[status]+=1
        assert all(int(summary[s])==n for s,n in totals.items()) and totals['bought']==len(sales)
        assert not any(D(summary[k]) for k in ['outstanding_debit','pending','unresolved','missing'])
        fields=[first.strftime('%Y'),{'kucoin':'KuCoin','binance':'Binance'}[f],
                'Extra' if m=='200' else 'Base',summary['prior_sales']+' / '+summary['sales'],
                '$'+format(D(summary['prior']),'.4f'),'$'+format(D(summary['cash']),'.4f'),
                format(D(summary['delta'])*100,'+.2f').replace('-','−')+'¢','$'+format(D(summary['no_asset']),'.4f')]
        assert '| '+' | '.join(fields)+' |' in review,fields

def verify():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
            sys.version_info[:2]==(3,12)):
        raise RuntimeError('Use Python 3.12 -B -I -S')
    check_files()
    audit_calendar((ROOT/'Review.md').read_text(encoding='utf-8'))
    assert runpy.run_path(str(ROOT/'availability/check.py'))['check']()==22
    assert runpy.run_path(str(ROOT/'account/check.py'))['verify']()['missing_price_cases']==5
    x=runpy.run_path(str(ROOT/'score.py'))['score']()
    assert x['freeze']=='0f4fe4c3eb917c2db9f0494989020e5d86423cce2d6de0edebc17f1f3fb22ffa'
    assert x['counts']==dict(reviews=9744,nominations=3100,unavailable=224,blank=6420,busy=1160,
        late=4,close=1274,open=2,sales=660,stops=20,missing=0,unresolved=0,pending=0,repeat_full=78)
    assert x['decision']=='HOLD' and not x['authorized'] and x['independent_forward_sales']==0
    assert x['current_ahead']==6 and x['lag_ahead']==2 and x['ties']==0 and not x['uniform_current_advantage']
    assert x['current_ahead_less_first_week']==4 and x['lag_above_start']==5
    assert x['distinct_decision_symbol_pairs']==197 and x['unique_terms']==1500
    assert len(x['source_files'])==67 and sum(p['hours'] for p in x['coverage'].values())==19990
    assert all(s['no_asset']<8 for s in x['accounts'])
    assert all(s['passive']<s['cash']<s['control'] for s in x['accounts'] if s['window']=='full')
    assert all(s['sales']==s['repeat_full'] for s in x['accounts'] if s['window']=='restart')
    runpy.run_path(str(ROOT/'paired.py'))['paired']()
    matches=runpy.run_path(str(ROOT/'recount/check.py'))['verify']()
    assert matches==dict(accounts=8,current_ahead=6,lag_ahead=2,lag_sales=660,prior_sales=678,ties=0)
    return dict(study='PIP-446',checks='pass',decision='HOLD',contributors=len(NAMES),
                repeated_restart=78,unresolved=0,forward_sales=0,**matches)

if __name__=='__main__':
    assert not sys.argv[1:]
    print(json.dumps(verify(),sort_keys=True))
