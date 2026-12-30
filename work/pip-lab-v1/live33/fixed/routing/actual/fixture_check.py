"""Extra integration probe. Invoke with isolated Python 3.12 and the cached parser dependencies."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import sys


def check():
    here = Path(__file__).resolve().parent
    vector = here/"fixture.py"
    assert __debug__ and sha256(vector.read_bytes()).hexdigest() == (
        "9feaf7cf950e8f7fabd8837947ae3343eb2e2654e2608cb863240c6ae05db3d0")
    probe = run_path(str(here/"proof.py"))
    book = probe["scope"]()
    sys.path.insert(0,str(probe["TRIAL"]))
    from agents.trade import make_plan
    from agents.risk import rug_issues
    from agents.proof import recent_sale
    from data.reference_rate import reference_usdc
    from data.select_preview import disconnected, reference_options
    from data.route_preview import eligible, priced
    case = run_path(str(vector))["case"]
    clock = dict(now=1000.,tick_ns=1_000_000_000)
    a,b = (case(n,**clock) for n in (400000,600000))
    assert a["proof"] == b["proof"] and a["candidate"] != b["candidate"] and a["plan"] != b["plan"]
    assert reference_usdc(b["candidate"],a["proof"],cycle=17,**clock)==1.
    for item in (a,b):
        c,p = item["candidate"],item["proof"]
        assert item["book"] == book and make_plan(c,book) == item["plan"]
        assert item["units"] == round(1_000_000*item["plan"].amount)
        assert item["synthetic"] is True and item["authority"] is False
        assert not rug_issues(c,1000.) and recent_sale(c,1000.)
        assert reference_usdc(c,p,cycle=18,**clock) is None
        assert reference_usdc(replace(c,price=1.01),p,cycle=17,**clock) is None
        assert reference_usdc(c,p,cycle=17,now=1002.,tick_ns=31_000_000_000)==1.
        assert reference_usdc(c,p,cycle=17,now=1002.,tick_ns=31_000_000_001) is None
        chosen = reference_options(book,c,item["plan"].amount,mode="live",watching=True,
                 disarmed=lambda:disconnected(book,"live",True) and book["reference_only"] is True,
                 cycle=17,proof=p,clock=lambda:(1000.,1_000_000_000),
                 reference_usdc=reference_usdc,eligible=eligible,priced=priced)
        assert (chosen is None)==(item["units"]==400000)
    for wrong in (True,400000.,1,0,400001,500000,800000,"600000",None):
        assert case(wrong,**clock) is None


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    check()
    print("PASS. Both native profiles, one shared price proof, independent sizes. No market calls.")
