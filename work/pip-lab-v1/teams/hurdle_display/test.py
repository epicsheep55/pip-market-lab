"""Check the frozen PIP-111 file by closed-form principal bounds and signed integer division."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
PIN="cb0fe90b1d87f8c4cbb40a08c6170bd7cc84ffff66f3d0c204f171a2dfe6f2fc"
BYTES=dict(none=0,target=298,tracker=516,bridge=591,both=809)


def sha(data):
    return sha256(data).hexdigest()


def ticket(planned,deposit2):
    # Reformulate strict 97% and weak 95% tests as integer lower bounds.
    lower=max(420000,(85*(6000+deposit2)+600000)//24+1,120000)
    upper=min(planned,(1634000-deposit2)//2)
    return upper if upper>=lower else None


def first_bp(p,deposit2):
    # First integer gain strictly greater than all costs, then ceil to a basis point.
    gain=(deposit2+12000)//2+1
    return (gain*10000+p-1)//p


def signed(p,deposit2,bp):
    whole=(p*bp)//10000
    return p+whole,2*whole,2*whole-deposit2-12000


def verify():
    frozen=(HERE/"Expected.json").read_bytes()
    assert sha(frozen)==PIN
    data=json.loads(frozen)
    plan=HERE.parents[1]/"chart_cost/Plan.md"
    assert plan.resolve()==plan and sha(plan.read_bytes())==data["plan_sha256"]
    assert [data[k] for k in ("model","from_bp","to_bp","lines_per_case","fees2")]==["marks",-1500,2500,4001,12000]
    assert len(data["cases"])==15
    maker=run_path(str(HERE/"freeze.py"))
    passed=blocked=lines_checked=0
    boundaries={}
    for planned in (420000,620000,820000):
        for name,byte_count in BYTES.items():
            key=f"{planned}_{name}"
            s=byte_count*309
            p=ticket(planned,s)
            entry=data["cases"][key]
            assert entry["p"]==p and entry["setup2"]==s and entry["blocked"] is (p is None)
            pivot,stream,example=maker["vectors"](p,s)
            if p is None:
                blocked+=1
                assert pivot is example is entry["sample70"] is entry["minbp"] is None
            else:
                passed+=1
                threshold=first_bp(p,s)
                assert threshold==entry["minbp"]==pivot
                before=signed(p,s,threshold-1)[2]
                after=signed(p,s,threshold)[2]
                assert before<=0<after
                boundaries[key]=dict(last_nonpositive2=before,first_positive2=after)
                g,c,n=signed(p,s,70)
                assert n<0 and entry["sample70"]==example==dict(gross=g,change2=c,net2=n)
            h=sha256()
            for bp,actual in zip(range(-1500,2501),stream,strict=True):
                if p is None:
                    expected=f"{bp}|blocked\n"
                else:
                    gross,change,net=signed(p,s,bp)
                    assert (net>0)==(bp>=threshold)
                    assert gross*10000<=p*(10000+bp)<(gross+1)*10000
                    expected="|".join(map(str,(bp,p,change,s,net,threshold)))+"\n"
                assert actual==expected,(key,bp)
                h.update(expected.encode("ascii"))
                lines_checked+=1
            assert h.hexdigest()==entry["hash"],key
    assert (passed,blocked,lines_checked)==(9,6,60015)
    # Separate artificial equalities, deliberately outside the 15 frozen settings.
    assert maker["choices"](162000)[620000] is None
    assert maker["choices"](161999)[620000]==620000
    assert maker["vectors"](600000,0)[0]==101 and signed(600000,0,100)[2]==0
    assert signed(725690,182619,-1)==(725617,-146,-194765)
    assert maker["generate"]()==data
    return dict(fixture=PIN,checked=lines_checked,open_cases=passed,blocked_cases=blocked,
                boundaries=boundaries,zero_net_excluded=True,opening_equality_excluded=True,
                half_microdollar_and_negative_floor=True,
                methods={name:sha((HERE/name).read_bytes()) for name in ("freeze.py","test.py")})


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S test.py [--save]")
    report=verify()
    raw=(json.dumps(report,sort_keys=True,indent=2)+"\n").encode("ascii")
    if sys.argv[1:]:
        path=HERE/"Checked.json"
        assert path.resolve()==path and not path.is_symlink()
        if not path.exists():
            with path.open("xb") as out:
                out.write(raw)
        assert path.read_bytes()==raw
    print("PASS",report["checked"],"lines.",report["open_cases"],"open,",report["blocked_cases"],"blocked.")
    print("Expected.json",PIN)
    print("Checked.json",sha(raw))

