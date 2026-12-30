"""Finite archival read. Fixed seven historical symbols and 49 months."""
from pathlib import Path
import archive as a
import json,sys,time
SYMS=tuple('BCH BNB BTC EOS ETH LTC XRP'.split())
DATES=tuple(f'{y}-{m:02d}' for y in range(2020,2025) for m in range(1,13)if (y,m)<=(2024,1))
HERE=a.ROOT/'origins'
def names():
    a.COINS=SYMS;a.MONTHS=DATES;a.LOCAL=HERE/'archive'
def lookup(s,m):return a.path_for(s,m)
def run(trial):
    names()
    a.LOCAL.mkdir(exist_ok=True)
    a.require(a.LOCAL.resolve()==a.LOCAL and len(DATES)==49)
    with a.httpx.Client(timeout=16,trust_env=False,follow_redirects=False,headers={'User-Agent':'PipResearchArchive/1.0','Accept-Encoding':'identity'})as c:
        p=a.Public(c)
        for m in (DATES[:1] if trial else DATES):
            for s in SYMS:
                path=lookup(s,m);ck=path.with_name(path.name+'.CHECKSUM')
                a.require(path.resolve()==path and ck.resolve()==ck and not path.is_symlink()and not ck.is_symlink())
                if path.exists()and ck.exists():
                    a.verified(s,m);continue
                a.require(path.parent==a.LOCAL)
                rawck=ck.read_bytes()if ck.exists()else p.get(s,ck.name)
                raw=path.read_bytes()if path.exists()else p.get(s,path.name)
                bars,doc=a.parse(s,m,raw,rawck)
                a.write_once(ck,rawck);a.write_once(path,raw)
            if m.endswith(('-01','-04','-07','-10')):print('verified through',m,p.count,'requests',flush=True)
    if not trial:
        table,manifest=a.load_all(SYMS)
        print('archives',len(manifest),[sum(m['hours']-m['bars']for m in manifest if m['symbol']==s+'USDT')for s in SYMS])
        a.write_once(HERE/'manifest.json',(json.dumps(manifest,indent=2)+'\n').encode())
if __name__=='__main__':
    try:
        if sys.argv[1]in ('trial','fetch'):run(sys.argv[1]=='trial')
    except a.Quit as e:raise SystemExit(str(e))
