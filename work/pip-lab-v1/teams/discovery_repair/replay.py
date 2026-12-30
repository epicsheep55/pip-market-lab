"""Re-run PIP-83 without modifying its pinned code. Stage-local, no network."""
import ast
import json
import sys
import hashlib
import runpy
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'direct_admission'


def sha(b):return hashlib.sha256(b).hexdigest()


def compare():
    assert sys.flags.isolated and sys.flags.no_site and __debug__ and sys.version_info[:2]==(3,12)
    assert sha((SOURCE/'compare.py').read_bytes())=='0744a10393d34c41cb48b136dcf4fd44d80b58071082014bbd7cae3a51e3a368'
    tool=runpy.run_path(str(SOURCE/'compare.py'))
    proof=(SOURCE/'Evidence.json').read_bytes()
    assert sha(proof)==tool['RECEIPT']
    fixed=json.loads(proof)
    assert sha((SOURCE/'check.py').read_bytes())==fixed['checker_sha256']
    baseline=(SOURCE/'Before.json').read_bytes()
    assert sha(baseline)==fixed['before_sha256']
    fragments=json.loads(baseline)
    output={}
    cases={'unchanged':(HERE/'control/scratch'),'clock':(HERE/'clock/scratch'),
           'sources':(HERE/'sources/scratch'),'both':(HERE/'scratch')}
    for mode,path in cases.items():
        suite=runpy.run_path(str(SOURCE/'check.py'))
        make=suite['definitions']
        make.__globals__['__name__']=__name__
        codes={}
        def read(name):
            p=path/name
            assert name in fragments and p.resolve()==p
            b=p.read_bytes()
            codes[name]=sha(b)
            return b
        make.__globals__['raw']=read
        env=make()
        # PIP-83's selective AST loader excludes imports. Resolve only these
        # two new local aliases to the original copied pure functions.
        imports=[(n.name,n.asname) for node in ast.parse(read('data/feeds.py')).body
                 if isinstance(node,ast.ImportFrom) and node.module=='data.jupiter_leads'
                 for n in node.names if n.asname]
        if mode in ('sources','both'):
            assert imports==[('_market','_jupiter_market'),('_usable','_jupiter_usable')]
            for n,alias in imports:
                env.MarketFeeds._market.__globals__[alias]=env.popular_listing.reprice.__globals__[n]
        else:assert not imports
        assert set(codes)==set(fragments)
        measured={k:suite[f](env) for k,f in
                  [('clock','parser'),('capacity','budget'),('pool_selection','prices'),
                   ('independent_sources','overlap'),('watch','retention')]}
        start={k:fixed[k] for k in measured}
        target=tool['expected'](start,mode)
        assert measured==target,tool['differences'](target,measured)
        output[mode]=dict(changed=sorted(tool['differences'](start,measured)),
                          files=codes,synthetic_only=True)
    return dict(baseline=tool['RECEIPT'],adapter=sha(Path(__file__).read_bytes()),results=output)


if __name__=='__main__':
    record=compare()
    data=(json.dumps(record,indent=2,sort_keys=True)+'\n').encode()
    p=HERE/'Replay.json'
    if sys.argv[1:]==['--record']:
        with p.open('xb') as f:f.write(data)
    else:assert len(sys.argv)==1
    assert p.read_bytes()==data
    print('PASS',sha(data),{mode:len(x['changed']) for mode,x in record['results'].items()})
