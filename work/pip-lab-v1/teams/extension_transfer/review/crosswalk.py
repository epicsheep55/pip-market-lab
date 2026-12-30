"""Check the released, prepared CSV counts. This does not verify upstream archives."""
from audit import freeze, save
from reconstruct import C,GROUPS,HERE,ensure,tape
from preflight import digest
import json

def crosswalk():
    release = HERE.parents[2]/'sectors'
    known = {'upper.csv':'e22d9e6722899ce023bd8bd2a8d59abac930d5c4751aa5ea90410e60ced6278e',
             'next.csv':'e70e69dbfbe88ad9e5f2142d7322f0752c7db923874c715c5e954e0b85e294cf',
             'Prepared.json':'8221a28fdad1668dcc70d9b2326688741012ef1373939f75c15c2884f2767c86'}
    ensure(all(digest(release/path)==h for path,h in known.items()),'release hash')
    groups = json.loads((release/'Prepared.json').read_bytes())['groups']
    ensure(groups.keys()==GROUPS.keys(),'roster')
    count={}
    for group,syms in GROUPS.items():
        cfg=groups[group]
        path=release/(group+'.csv')
        ensure(set(syms)==set(cfg['coverage']),'membership')
        ensure(cfg['file']==path.name and path.stat().st_size==cfg['length'] and
               known[path.name]==cfg['sha256'],'prepared manifest')
        with path.open('r',encoding='ascii',newline='') as f:
            bars=tape(f,group)
        count[group]={}
        for sym in syms:
            n=C-bars[sym][0].count(0.)
            ensure(cfg['coverage'][sym]['hours']==C and n==cfg['coverage'][sym]['active'],'counts')
            count[group][sym]=dict(active=n,missing=C-n)
    ensure(all(digest(release/path)==h for path,h in known.items()),'release changed')
    print(save('crosswalk.json',dict(adapter=freeze(),driver=digest(HERE/'crosswalk.py'),hashes=known,
                                     prepared_only=True,symbol_hours=count)))
if __name__=='__main__':
    crosswalk()
