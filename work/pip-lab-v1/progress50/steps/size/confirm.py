"""Independently produced integer thresholds for the exact conditional sample."""
from pathlib import Path
import hashlib,json,sys,runpy
from decimal import Decimal as D
F=Path(__file__).resolve().parent
R=F.parents[1]/'costs/round32'
def digest(p):
    assert p.is_file()and p.resolve()==p
    return hashlib.sha256(p.read_bytes()).hexdigest()
def check():
    a,b=F/'Conditional.json',R/'Result.json'
    assert digest(a)=='65bd219328552fdcf74684fc7dbf9e5f3994576a5df34920ac2034443c0a8f91'
    assert digest(b)=='a3d67b0bb23df3412d8d8e5723b58b06ecae162be339aa504ca52189b382b5ad'
    program=digest(R/'independent.py')
    assert program=='7665a41f3c8850fe2ab531dc8f2433a8cd9f129cca6423aa78e16c7c852f4788'
    source=runpy.run_path(str(F/'conditional.py'))['calculate']()
    assert source==json.loads(a.read_bytes())
    def index(rows):
        result={}
        for row in rows:
            key=tuple(row[k]for k in ('capital_cents','tier_bps','size','bridge'))
            assert all(type(v)is int for v in key)and key not in result
            result[key]=row
        return result
    x,y=index(source['rows']),index(json.loads(b.read_bytes())['rows'])
    assert set(x)==set(y)and len(x)==24
    for k,r in x.items():
        t=y[k]
        for field in ('principal','need95','possible','required','recover'):
            assert type(r[field])is type(t[field]) and r[field]==t[field],(k,field)
        assert D(r['margin'])==D(t['margin']),k
        assert r['possible']==(r['required']is not None)==(D(r['margin'])>0)
    return dict(primary=digest(a),independent=digest(b),checker=program,comparison=digest(Path(__file__).resolve()),
                cases=len(x),values=6*len(x),possible=sum(v['possible']for v in x.values()),
                price_pairs=0,trade_approval=False,verified_trades=0)
if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12)
    assert sys.argv[1:] in (['save'],['verify'])
    out=F/'Agreement.json'
    result=check()
    content=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    if sys.argv[1]=='save':
        with out.open('xb')as f:f.write(content)
    assert out.read_bytes()==content
    print(result['cases'],result['values'],result['possible'],digest(out))
