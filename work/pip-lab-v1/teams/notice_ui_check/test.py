"""PIP-108 synthetic tables. Only block zero is a published aggregate."""
from copy import deepcopy
from hashlib import sha256
import inspect
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
V=run_path(str(HERE/"verify.py"))
check=V["check"]
PINS={"notice/Period-0.json":"36faf66e9425c6c4dbde827c1a96d8ab6cd87ffe8b2af771dd6c870934409948",
      "notice/Plan.md":"3f81c898a33264c2dda0b40162fbebe4183970bad2ccea89afe6185c28f3e421",
      "sol_difference/README.md":"6ca87c0f5707807bd0af2d25bbacca18c7d97d16064a707c55d6f604c409bb18"}
COLS="total first repeat old sol unresolved missing".split()
EXPECTED=[(4,2,2,1,3,0,0),(9,5,4,2,1,2,4),(0,0,0,0,0,0,0),
          (12,7,5,1,2,4,5),(1,1,0,0,0,1,0),(5,2,3,3,0,0,2),(13,5,8,1,6,2,4)]
GROUPS={0:{"early":EXPECTED[0]},1:{"early":(13,7,6,3,4,2,4)},
        3:{"early":(13,7,6,3,4,2,4),"new":(12,7,5,1,2,4,5)},
        6:{"early":(13,7,6,3,4,2,4),"new":(31,15,16,5,8,7,11)}}
COSTS={"target":"4.52685","bridge":"9.05370","tracker":"7.89495","both":"12.42180"}


def sha(b):
    return sha256(b).hexdigest()


def make_periods():
    for rel,h in PINS.items():
        p=LAB/rel
        assert p.resolve()==p and not p.is_symlink() and sha(p.read_bytes())==h
    opening=json.loads((LAB/"notice/Period-0.json").read_bytes())
    result=[opening]
    fixtures=[
        ([2,0,1,0,2],[0,1,1,1,1]),([0]*5,[0]*5),([0,1,3,1,2],[1]*5),
        ([0,0,1,0,0],[0]*5),([2,0,0,0,0],[1,0,0,0,2]),([1]*5,[0,5,1,2,0])]
    def row(values):
        return dict(zip(("old","sol","unresolved","ambiguous","absent"),values,strict=True))
    for i,(f,r) in enumerate(fixtures,1):
        counts=dict(first=row(f),repeat=row(r),all=row([x+y for x,y in zip(f,r,strict=True)]))
        start=1798417800+10800*i
        result.append(dict(i=i,from_utc=start,until_utc=start+10800,counts=counts,
                           method=opening["method"],public=sha(f"synthetic-{i}".encode())))
    return result


def line(marker,key,label,values):
    cells="".join(f'<td data-col="{name}">{v}</td>' for name,v in zip(COLS,values,strict=True))
    return f'<tr class="row" data-{marker}="{key}"><th scope="row">{label}</th>{cells}</tr>'


def period(i):
    return line("period",i,f"{3*i:02d}:30\u2013{3*i+3:02d}:30 UTC",EXPECTED[i])


def page(n):
    summary="".join(line("total",name,name,v) for name,v in GROUPS[n].items())
    costs="".join(f'<span data-cost="{k}">{v}</span>\u00a2' for k,v in COSTS.items())
    return ('<!doctype html><html lang="en"><head><title>Example</title></head><body>'+
            '<table><thead><tr><th>Custom wording</th></tr></thead><tbody>'+
            "".join(period(i) for i in range(n+1))+'</tbody><tfoot>'+summary+
            '</tfoot></table><h2>Illustration only</h2>'+costs+'</body></html>')


def suite():
    source=make_periods()
    good,bad={},{}
    for n in (0,1,3,6):
        report=check(page(n).encode(),source[:n+1])
        assert report["cost_cents"]==COSTS and report["last_index"]==n
        assert report["groups"]=={k:dict(zip(COLS,v)) for k,v in GROUPS[n].items()}
        assert report["periods"]=={str(i):dict(zip(COLS,EXPECTED[i])) for i in range(n+1)}
        good[str(n)]=report["html_sha256"]
    base=page(6)
    def reject(label,html=base,documents=None):
        try:
            check(html.encode(),source if documents is None else documents)
        except ValueError as e:
            bad[label]=str(e)
        else:
            raise AssertionError("accepted "+label)
    def mutate(label,before,after):
        assert before!=after and before in base,label
        reject(label,base.replace(before,after,1))
    for key,v in zip(COLS,EXPECTED[0],strict=True):
        mutate("altered "+key,f'data-col="{key}">{v}',f'data-col="{key}">{v+1}')
    for key,v in COSTS.items():
        mutate("wrong "+key+" amount",v,"0.00000")
    early=line("total","early","early",GROUPS[6]["early"])
    fresh=line("total","new","new",GROUPS[6]["new"])
    pooled=tuple(a+b for a,b in zip(GROUPS[6]["early"],GROUPS[6]["new"],strict=True))
    for label,before,after in (
        ("tentative categories pooled",period(1),period(1).replace('unresolved">2','unresolved">6')),
        ("count absent only",period(1),period(1).replace('missing">4','missing">3')),
        ("extra former column",period(1),period(1).replace("</tr>",'<td data-col="other">2</td></tr>')),
        ("wrong column order",'data-col="first"','data-col="repeat"'),
        ("wrong period clock","00:30","03:30"),
        ("wrong summary suffix",'data-total="new"','data-total="combined"'),
        ("missing early",early,""),("missing new",fresh,""),("repeated early",early,early+early),
        ("new totals pool early",fresh,line("total","new","new",pooled)),
        ("missing empty row",period(2),""),("duplicate period",period(3),period(3)*2),
        ("hidden field",'data-col="sol"','hidden data-col="sol"'),
        ("invisible row",'data-period="0"','style="display:none" data-period="0"'),
        ("duplicate cost",'data-cost="target"','data-cost="tracker"'),
        ("wrong precision","12.42180","12.4218"),
        ("symbol inside","4.52685","4.52685\u00a2"),
        ("fifth amount","</body>",'<b data-cost="extra">0.00000</b></body>'),
        ("label in script","Illustration only","<script>Illustration only</script>"),
        ("label in title","Illustration only","<span title='Illustration only'>Details</span>"),
        ("label in comment","Illustration only","<!-- Illustration only -->"),
        ("label invisible","Illustration only","<span aria-hidden='true'>Illustration only</span>"),
        ("wrong label case","Illustration only","illustration only")):
        mutate(label,before,after)
    for n in (0,3,5,6,8):
        reject("invalid list length "+str(n),documents=(source+[source[0]])[:n])
    for label,change in (
        ("repeated input index",lambda p:p[1].update(i=0)),
        ("changed zero observation",lambda p:p[0]["counts"]["first"].update(sol=2)),
        ("source replaced",lambda p:p[0].update(public="f"*64)),
        ("repeated source",lambda p:p[1].update(public=p[2]["public"])),
        ("method replaced",lambda p:p[3].update(method="a"*64)),
        ("boolean index",lambda p:p[1].update(i=True)),
        ("altered boundary",lambda p:p[4].update(until_utc=p[4]["until_utc"]+1)),
        ("string count",lambda p:p[1]["counts"]["repeat"].update(sol="1")),
        ("boolean count",lambda p:p[1]["counts"]["repeat"].update(sol=True)),
        ("float count",lambda p:p[2]["counts"]["all"].update(sol=0.0)),
        ("negative count",lambda p:p[1]["counts"]["all"].update(old=-1)),
        ("unsafe count",lambda p:p[2]["counts"]["all"].update(sol=2**53)),
        ("hidden inconsistent partition",lambda p:p[1]["counts"]["repeat"].update(ambiguous=0,absent=2)),
        ("unexpected aggregate field",lambda p:p[1].update(extra={})),
        ("incomplete partition",lambda p:p[1]["counts"]["first"].pop("absent")),
        ("invalid old name",lambda p:p[1]["counts"]["all"].update(other=2))):
        p=deepcopy(source)
        change(p)
        reject(label,documents=p)
    return dict(synthetic_markup=True,only_published_period=0,inputs=PINS,editions=good,refused=bad,
                verify_sha256=sha((HERE/"verify.py").read_bytes()),check_sha256=sha(inspect.getsource(check).encode()),
                test_sha256=sha((HERE/"test.py").read_bytes()),illustrative_cents=COSTS)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S test.py [--save]")
    result=suite()
    body=(json.dumps(result,sort_keys=True,indent=2)+"\n").encode("ascii")
    if sys.argv[1:]:
        dest=HERE/"Synthetic.json"
        assert dest.resolve()==dest and not dest.is_symlink()
        if not dest.exists():
            with dest.open("xb") as f:
                f.write(body)
        assert dest.read_bytes()==body
    print("PASS",len(result["editions"]),"editions,",len(result["refused"]),"rejections")
    print("verify.py",result["verify_sha256"],"check source",result["check_sha256"],"receipt",sha(body))

