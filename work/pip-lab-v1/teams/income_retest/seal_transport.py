"""One-way local seal for the calculator or released records."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import *
def bind(name,files):
    with (ROOT/name).open('x',encoding='ascii',newline='\n') as f:
        json.dump(dict(utc=datetime.now(UTC).isoformat(),python=sys.version,sha256={x:digest(ROOT/x) for x in files}),f,indent=2)
        f.write('\n')
    print(name,digest(ROOT/name))
if __name__=='__main__':
    pins('Transport.json')
    if sys.argv[1:] == ['code']:
        frozen=json.loads((ROOT/'independent/Frozen.json').read_text('ascii'))
        for f,h in frozen['sha256'].items(): assert digest(ROOT/'independent'/f)==h
        assert b'All 68 synthetic checks passed' in (ROOT/'Examples.log').read_bytes()
        bind('Freeze.json',['Protocol.json','independent/Frozen.json','seal.py','model.py','study.py','examples.py','Examples.log'])
    elif len(sys.argv)==3 and sys.argv[1]=='released':
        pins('Freeze.json')
        archive='../../venue_public/'
        f=archive+'Manifest.json'
        assert digest(ROOT/f)==sys.argv[2].lower()
        release=json.loads((ROOT/f).read_text('ascii'))
        assert sorted(release['files'])==[s+'.csv' for s in SYMS]
        for path,h in release['files'].items(): assert digest(ROOT/archive/path)==h
        bind('Source.json',[f]+[archive+s+'.csv' for s in SYMS])
    else:
        raise SystemExit('seal.py code or seal.py released <operator manifest digest>')
