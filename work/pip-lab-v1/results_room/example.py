"""Copy the independently reviewed, synthetic, self-contained screen exclusively."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from values import ROOT,LAB,HERE,source,fresh,check,h
def release(mode):
    check(mode in ('publish','check'))
    preview=LAB/'teams/dashboard_review'
    pub=ROOT/'outputs/Pip-Strategies'
    x=source(preview/'Preview.html','5c74595426363624d05f3533490101e21d6c5574e3372ff8618dba4938905438')
    patch=source(preview/'Dashboard.patch','722262ee1b34f1bc2420b133ca76d1d474f7e59988bb5a6a64cd99ccde4dab1e')
    receipt=json.loads((preview/'PreviewCheck02.json').read_bytes())
    check(receipt['synthetic']and not receipt['network']and receipt['sha256']==h(x))
    check(len(receipt['profiles'])==4 and all(len(p['states'])==7 and not p['requests']and not p['errors']for p in receipt['profiles']))
    target=pub/'Dashboard.html'
    if mode=='publish':fresh(target,x)
    check(target.resolve()==target and target.read_bytes()==x)
    print(target.name,h(x),h(patch))
if __name__=='__main__':release(sys.argv[1])
