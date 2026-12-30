"""Four additional monthly SOLUSDT public archives for the separate transfer comparison."""
import archive as a
from inventory import MONTHS
import httpx
def run():
    more=[m for m in MONTHS if m not in a.MONTHS]
    a.require(more==[f'2026-{n:02d}'for n in (8,9,10,11)])
    a.MONTHS+=tuple(more)
    with httpx.Client(timeout=15,trust_env=False,follow_redirects=False,headers={'User-Agent':'PipResearchArchive/1.0','Accept-Encoding':'identity'})as c:
        p=a.Public(c)
        for m in more:
            f=a.path_for('SOL',m);ck=f.with_name(f.name+'.CHECKSUM')
            a.require(not ck.is_symlink() and not f.is_symlink()and f.parent==a.LOCAL)
            ch=ck.read_bytes()if ck.exists()else p.get('SOL',ck.name)
            raw=f.read_bytes()if f.exists()else p.get('SOL',f.name)
            bars,s=a.parse('SOL',m,raw,ch)
            a.require(s['hours']==len(bars))
            a.write_once(ck,ch);a.write_once(f,raw)
            print(m,len(bars),p.count)
if __name__=='__main__':run()
