"""PIP-458. Reconcile published account comparisons and independently summed sales."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from itertools import product
import json, re, runpy, sys

TEAM=Path(__file__).resolve().parent
PINS={
    'critic/check.py':'e4ecb0d5eb1fd4f14ab054a07d110fc202dc769b96bc6bfa172110c36d85d826',
    'reference/check.py':'38e0881a669849726781086ee3e6d91d2cf464f2ca1f7490cef32af2ef2c5bda',
    'Owners.json':'fb9ee877c08bcfd0bbef5bcce95a35ba02d14be8fd3184f98e605fdaf239b547',
    'Review.md':'53cd82f34bfa74323c05822cbf07438dd5def790ae56c5da6b8f5dbb66556ca5',
}

def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError('Use Python 3.12 -B -I -S')
    for name,h in PINS.items():
        assert sha256((TEAM/name).read_bytes()).hexdigest()==h,name
    owners=json.loads((TEAM/'Owners.json').read_bytes())
    assert {o['id'] for o in owners}=={'challenge','reference','critic'}
    assert len(owners)==len({o['file'] for o in owners})==len({o['task'] for o in owners})==3
    assert all(o['file'] in PINS for o in owners)
    review=(TEAM/'Review.md').read_text(encoding='utf-8')
    for target in re.findall(r'\]\(([^)]+)\)',review):
        p=(TEAM/target).resolve()
        assert p.is_file() and p.is_relative_to(TEAM.parents[1])
    reference=runpy.run_path(str(TEAM/'reference/check.py'))['verify']()
    critic=runpy.run_path(str(TEAM/'critic/check.py'))['verify']()
    assert len(reference)==len(critic['cash'])==8
    cases={'/'.join(r[k] for k in ('window','feed','micro')):r for r in reference}
    assert cases.keys()==critic['cash'].keys()==critic['ranks'].keys()
    names=('switch','current','delayed')
    for k,r in cases.items():
        assert r['rank']==critic['ranks'][k]
        assert all(D(r[n])==D(critic['cash'][k][n]) for n in names)
    for w,f in product(('full','restart'),('kucoin','binance')):
        base,extra=(cases[f'{w}/{f}/{m}'] for m in (0,200))
        assert base['rank']==extra['rank']
        order=' > '.join(n.title() for n in base['rank'])
        top,second,_=base['rank']
        margins=[format(100*(D(r[top])-D(r[second])),'.2f')+'¢' for r in (base,extra)]
        fields=[w.title(),{'kucoin':'KuCoin','binance':'Binance'}[f],order,*margins]
        assert '| '+' | '.join(fields)+' |' in review,fields
    pairs={a+'_beats_'+b:sum(D(r[a])>D(r[b]) for r in reference)
           for a,b in [('switch','current'),('switch','delayed'),('current','delayed')]}
    assert list(pairs.values())==[6,8,6] and not critic['universal_first']
    assert {k for k,r in cases.items() if r['rank'][0]!='switch'}=={'restart/binance/0','restart/binance/200'}
    assert critic['total_sales']==1902 and critic['distinct_decision_symbol_pairs']==394
    assert critic['unresolved']==critic['fresh_sales']==0
    return dict(study='PIP-458',groups=len(cases),balances=len(cases)*3,first=critic['first'],
                universal_first=critic['universal_first'],fresh_sales=0,unresolved=0,**pairs)

if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
