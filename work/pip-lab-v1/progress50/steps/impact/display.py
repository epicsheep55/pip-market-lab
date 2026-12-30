"""Build only the local review for one pinned and independently reproduced sample."""
from pathlib import Path
from hashlib import sha256
import sys,runpy,json
F=Path(__file__).resolve().parent
def read(p):
    assert p.resolve()==p and p.is_file()
    return p.read_bytes()
def digest(b):return sha256(b).hexdigest()
def model():
    agreement=read(F/'Agreement.json')
    assert digest(agreement)=='7f067fb59a167b991bc194d96a626c0fe8c5101cb93aaa656df0748bad9e8399'
    previous=json.loads(agreement)
    assert previous['comparison']==digest(read(F/'review.py'))
    assert runpy.run_path(str(F/'review.py'))['compare']()==previous
    assert previous['cohorts']['all']['usable']==0 and previous['verified_new_trades']==0 and not previous['execution_permitted']
    source=runpy.run_path(str(F.parent/'diagnosis/observe.py'))
    markets={}
    out=[]
    for r in json.loads(read(F/'Rows.json')):
        idx=markets.setdefault((r['asset'],r['pool']),len(markets)+1)
        amount,rem=divmod(r['principal'],10000)
        assert not rem and amount in (50,75,82)
        eligible=bool(source['verified'](r)and r['migration']and r['rug'])
        assert not r['quote']and not r['macro']
        flag=r['quote_reason']
        if flag=='impact':
            assert r['impact_kind']=='above'and r['band']in ('1to2','2to5')
            assert (r['side'],r['route_also'],r['exit_skipped'])in (('buy',False,True),('sale',True,False))
            flag='buy' if r['side']=='buy'else'sale_route'
        else:
            assert r['band']=='unknown'and r['impact_kind']=='none'
            if flag=='wrong_pool':
                assert r['side']=='buy'
                flag='pool'
            elif flag=='bridge':assert r['side']=='sale'
            else:assert flag in ('safety','no_sale')
        assert eligible==(flag not in ('safety','no_sale'))
        out.append([idx,amount,eligible,flag,r['band']])
    assert len(out)==56 and len(markets)==14
    return json.dumps(dict(rows=out),separators=(',',':'))
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.argv[1:]in (['save'],['verify'])
    seed=model()
    html=read(F/'breakdown.tpl').decode()
    assert html.count('@@DATA@@')==1 and '<' not in seed
    report=html.replace('@@DATA@@',seed).encode()
    dest=F/'Breakdown.html'
    if sys.argv[1:] == ['save']:
        with dest.open('xb')as stream:stream.write(report)
    assert read(dest)==report
    print('observations',digest(seed.encode()),'display',digest(report))
