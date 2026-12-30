"""Use the sealed, pure laboratory evidence projection. No application module is loaded."""
from hashlib import sha256
from pathlib import Path
import ast
import runpy

PATH=Path(__file__).resolve().parents[2]/'dataset/field/collector.py'
PIN='205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e'

def verify():
    raw=PATH.read_bytes()
    assert sha256(raw).hexdigest()==PIN
    tree=ast.parse(raw)
    assert [x.name for x in tree.body if isinstance(x,ast.ClassDef)]==['Pair']
    assert not any(isinstance(x,(ast.Import,ast.ImportFrom)) for x in ast.walk(tree))
    Pair=runpy.run_path(str(PATH))['Pair']
    rejected=[]
    def forbid(tag,fn):
        try:fn()
        except ValueError:
            rejected.append(tag)
        else:raise AssertionError(tag)
    def pair(amount=600000):
        return Pair('order',amount,1,0)
    for x in (True,400000,499999,500001,600000.0,1000001):
        forbid('amount_'+repr(x),lambda:pair(x))
    for x in (500000,600000,800000,1000000):
        assert pair(x).last_dispatch is None
    def entry():
        p=pair()
        p.start('entry','order',74,600000,1,0)
        p.receive('entry',600000,610000,605486,100001,100000000)
        return p
    for tag,method,bps,lot,at in [('nominal_lot','order',74,610000,2100000000),
                                  ('off_by_one','order',74,605487,2100000000),
                                  ('wrong_reader','build',75,605486,2100000000),
                                  ('wrong_request_bps','order',75,605486,2100000000),
                                  ('pace_ns','order',74,605486,2099999999)]:
        forbid(tag,lambda:entry().start('sale',method,bps,lot,2100001,at))
    def collect(ok,fresh,end=12000000000):
        p=entry()
        p.start('sale','order',74,605486,2100001,2100000000)
        p.receive('sale',605486,614547,610000,2200001,2200000000)
        result=p.finish(12000001,end,ok,fresh)
        forbid_after_close=False
        try:p.finish(12000001,end,ok,fresh)
        except ValueError:forbid_after_close=True
        assert forbid_after_close
        return result,p.measures()
    forbid('integer_flag',lambda:collect(1,True))
    traces=[]
    for ok,fresh in [(True,True),(False,False),(True,False)]:
        result,measures=collect(ok,fresh)
        assert result['event']=='pair' and result['reason']=='observed'
        assert result['checks_ok'] is ok and result['fresh_now'] is fresh
        assert measures['entry']['minimum']==measures['sale']['amount']==605486
        traces.append([ok,fresh])
    expired,measures=collect(True,True,12000000001)
    assert expired['event']=='expired' and expired['reason']=='pair_elapsed' and measures is None
    return dict(source=PIN,synthetic=True,denied=rejected,observed_with_flags=traces,
                late_by_one_ns='expired',network=0)

if __name__=='__main__':print(verify())
