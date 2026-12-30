"""Round-trip test of the manual release adapter. Generated fixtures only."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from release import *
from tempfile import TemporaryDirectory


def check():
    checked()
    with TemporaryDirectory(dir=ROOT,prefix='synthetic-') as tmp:
        here=Path(tmp).resolve()
        src=here/'Invented.csv'
        raw=cases.sample()
        src.write_bytes(raw)
        expected=ROOT/'Invented.json'
        opened=ROOT/'InventedRisk.json'
        need(digest(src.read_bytes())==digest(raw),'invented')
        fixture_dir=ROOT/'InventedScope.json'
        stamp=encode(dict(test='local plumbing only',artificial=True,prices=digest(raw),as_of='2025-03-31'))
        save(fixture_dir,stamp)
        read('Invented',src,digest(raw),'2025-03-31')
        pin,riskpin=map(lambda f:digest(f.read_bytes()),[expected,opened])
        a=open_doc(expected,pin)
        b=open_doc(opened,riskpin)
        paths=[]
        for key,path in b['outcomes'].items():
            c,s=key.split('/')
            values = dict(cost=c,strategy=s)
            for k,item in [('close_only','daily'),('with_entry','with_entries')]:
                r=path[item]
                values[k]=dict(max_pct=r['percent']['decline'],
                               max_usd=r['dollars']['decline'],marks=r['points'])
            paths.append(values)
        parts=[]
        for name,payload in [('scan',dict(instruments=a['instruments'])),
                             ('trial',dict(months=a['months'])),('risk', dict(paths=paths))]:
            f=here/(name+'.json')
            record=encode(payload)
            f.write_bytes(record)
            parts.extend([str(f),digest(record)])
        compare_files('Invented',pin,riskpin,*parts)


if __name__=='__main__':
    check()
