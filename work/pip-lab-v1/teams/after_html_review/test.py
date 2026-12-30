"""PIP-84 memory-only aggregate and HTML controls. No release files or browser."""
import base64
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
V=SimpleNamespace(**run_path(str(HERE/"verify.py")))
SOURCE=V.LAB/"teams/approval_path_check"
PROOF="518098841dc023e05fbff9e3c2392dae8db419dbf9ad91c0d0ec14a325e18da9"
FONT=b"wOF2 fictional bytes for page tests"
FONT64=base64.b64encode(FONT).decode()
BAD="0"*64
CLOCK=1798417800


def examples():
    seals=V.decode(V.raw_file(SOURCE/"Synthetic.json",PROOF))
    assert seals["synthetic_only"] is True and seals["design"]==V.DESIGN
    for name in ("examples.py","oracle.py"):
        V.raw_file(SOURCE/name,seals["files"][name])
    before=sys.path[:]
    try:
        demo=SimpleNamespace(**run_path(str(SOURCE/"examples.py")))
        assert Path(demo.ref.__file__)==SOURCE/"oracle.py"
    finally:
        sys.path[:]=before
    once=demo.independent({demo.POOL:[demo.row(),demo.row(demo.A+1000,back=630000,mark=1007)]})
    many=demo.independent(demo.many())
    empty=demo.independent({})
    assert once["approvals"]==1 and once["quarter"]["all"]["none"]["exact"]=={"over":1}
    assert many["approvals"]==4 and many["pools"]==2 and many["quarter"]["largest"]==2
    assert many["later"]["all"]["quantity"]["partial"]==2
    assert many["quarter"]["all"]["quantity"]["more"]==1
    assert many["later"]["all"]["none"]["exact"].get("over",0)==0
    return [once,many,empty]


def combine(blocks):
    # Separate implementation from both the producer and independent checker.
    def add(left,right):
        for key,value in right.items():
            if isinstance(value,dict):
                add(left.setdefault(key,{}),value)
            elif key=="largest":
                left[key]=max(left.get(key,0),value)
            else:
                left[key]=left.get(key,0)+value
    if blocks:
        merged={}
        for item in blocks:
            add(merged,item)
        return merged


def document(obj):
    return (V.encode(obj)+"\n").encode("ascii")


def fixture(n,missing=(),zero=False):
    files={}
    payload=dict(mode="published",n=n,discovery=None,fresh=None,links=[])
    def link(label,path,h):
        payload["links"].append(dict(label=label,path=path,sha=h))
    def save(name,body,caption):
        raw=document(body)
        h=V.sha(raw)
        source="approval_path/"+name
        checked="teams/approval_path_check/Checked-"+name
        files[source]=raw
        proof=dict(verified=True,design=V.DESIGN,checks=V.CODE,release=name,sha256=h,
                   parts=body.get("parts",[h]),missing=body.get("missing",[]))
        files[checked]=document(proof)
        link(caption,source,h)
        link(caption+" verification",checked,V.sha(files[checked]))
        return h
    def block(i,which):
        t=CLOCK+i*10800
        return dict(index=i,pin=V.DESIGN,start=t,end=t+10800,through=t+14400,
                    result=deepcopy(SETS[which]))
    for label,path in (("Study and definitions","approval_path/Plan.md"),
                       ("Frozen study design","approval_path/Design.json"),
                       ("Independent verification method","teams/approval_path_check/README.md")):
        link(label,path,V.sha((V.LAB/path).read_bytes()))
    payload["discovery"]=block(0,2 if zero else 0)
    save("Block-0.json",payload["discovery"],"Discovery")
    if n:
        present={i:block(i,2 if zero else 1 if i%3 else 0) for i in range(1,n+1) if i not in missing}
        parts=[V.sha(document(present[i])) if i in present else None for i in range(1,n+1)]
        total=combine([p["result"] for p in present.values()])
        payload["fresh"]=dict(pin=V.DESIGN,count=n,parts=parts,missing=list(missing),total=total)
        save(f"Summary-{n}.json",payload["fresh"],"New periods combined")
        for i,body in present.items():
            save(f"Block-{i}.json",body,f"Period {i}")
    return SimpleNamespace(payload=payload,files=files,n=n,now=CLOCK+(n+1)*10800+3630,
                           font=V.sha(FONT),live=False,change=lambda b:b,pin=None,d=None,s=None,path=None)


HTML="""<!doctype html><html><head>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; font-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; object-src 'none'">
<style>@font-face{font-family:Demo;src:url("data:font/woff2;base64,@@FONT@@")}</style>
</head><body><a href="#findings">Results</a>
<div id="findings"></div><div id="details"></div><div id="math"></div><div id="sources"></div><div id="refs"></div>
<label for="size">Size</label><input id="size" type="range" min="42" max="82" step="1">
@@PICKS@@
<script type="application/json" id="evidence">@@DATA@@</script>
<script>const data=JSON.parse(document.getElementById('evidence').textContent);
for (const row of data.links) {const a=document.createElement('a');a.href='../../work/pip-lab-v1/'+row.path;}</script>
</body></html>"""
PICKS=""
for key,options in (("set","discovery"),("delay","quarter later"),("subset","all first repeat"),("setup","both target none")):
    PICKS+=f'<label for="{key}">{key}</label><select id="{key}">'
    PICKS+=''.join(f'<option value="{v}">{v}</option>' for v in options.split())+"</select>"


def verify(d):
    body=HTML.replace("@@FONT@@",FONT64).replace("@@PICKS@@",PICKS)
    d.page=d.change(body.replace("@@DATA@@",V.encode(d.payload))).encode()
    pin=d.pin or V.sha(d.page)
    name=V.FILES[d.n]
    path=d.path or ("outputs/Pip-Day/"+name if d.live else "after_view/proof-"+pin[:12]+"/"+name)
    disc=d.d or V.sha(d.files["approval_path/Block-0.json"])
    summary=d.s or (V.sha(d.files[f"approval_path/Summary-{d.n}.json"]) if d.n else None)
    return V.verify_page(path,pin,disc,summary,demo=d)


def relink(d,name,body):
    """Change the release, independent checksum references and both page links together."""
    rel="approval_path/"+name
    proof="teams/approval_path_check/Checked-"+name
    d.files[rel]=document(body)
    doc=V.decode(d.files[proof])
    doc.update(sha256=V.sha(d.files[rel]),parts=body.get("parts",[V.sha(d.files[rel])]),
               missing=body.get("missing",[]))
    d.files[proof]=document(doc)
    for link in d.payload["links"]:
        if link["path"] in (rel,proof):
            link["sha"]=V.sha(d.files[link["path"]])


def summary_change(d,transform):
    fresh=d.payload["fresh"]
    transform(fresh)
    relink(d,f"Summary-{d.n}.json",fresh)


def discovery_change(d,transform):
    first=d.payload["discovery"]
    transform(first)
    relink(d,"Block-0.json",first)


def controls():
    success=[]
    rejected={}
    # Source slots are independent, ordinary integers. Distinguish no approvals
    # from no readings. Keep the same three opening periods for both editions.
    for n,missing,zero in (
        (0,(),False),(0,(),True),(3,(),False),(3,(2,),False),(3,(1,2,3),False),
        (3,(),True),(6,(),False),(6,(1,3,5),False),(6,tuple(range(1,7)),False),
    ):
        case=fixture(n,missing,zero)
        for live in (False,True):
            case.live=live
            r=verify(case)
            assert r["mode"]=="synthetic controls" and r["n"]==n
            assert r["discovery"]["totals"]["approvals"]==int(not zero)
            assert r["earliest_utc"]=="2026-12-28T"+{0:"04",3:"13",6:"22"}[n]+":30:30Z"
            assert len(r["links"])==5+(2+2*(n-len(missing)) if n else 0)
            assert not any(f"Block-{j}.json" in path for path in r["links"] for j in missing)
            assert not (n==6 and any("Summary-3.json" in path for path in r["links"]))
            if n:
                rows=[j for j in range(1,n+1) if j not in missing]
                assert r["fresh"]["recorded"]==len(rows) and r["fresh"]["missing"]==list(missing)
                total=r["fresh"]["totals"]
                assert (total is None)==(not rows)
                if rows:
                    single=sum(j%3==0 for j in rows)
                    multi=len(rows)-single
                    assert total["approvals"]==(0 if zero else 4*multi+single)
                    assert total["first"]==(0 if zero else 2*multi+single)
                    assert total["repeat"]==(0 if zero else 2*multi)
                    quarter=total["delays"]["quarter"]
                    assert quarter["max_within_period_reuse"]==(0 if zero else 2 if multi else 1)
                    assert quarter["paired"]==(0 if zero else 3*multi+single)
                    assert quarter["distinct_endpoints_per_period"]==(0 if zero else 2*multi+single)
            else:
                assert r["fresh"] is None
            success.append(dict(n=n,live_path=live,missing=list(missing),zero_approvals=zero,
                                links=len(r["links"]),evidence_sha256=r["payload_sha256"],
                                earliest_utc=r["earliest_utc"]))
    base=fixture(3)
    def fail(name,change,initial=base):
        assert name not in rejected
        d=deepcopy(initial)
        change(d)
        try:
            verify(d)
        except ValueError as e:
            rejected[name]=str(e)
        else:
            raise AssertionError("accepted "+name)
    for n in (0,3,6):
        fail("early "+str(n),lambda d:setattr(d,"now",d.now-.001),fixture(n))
    for label,key,value in (
        ("wrong page hash","pin",BAD),("wrong discovery hash","d",BAD),("wrong summary hash","s",BAD),
        ("hash case","d","F"*64),("short hash","s","0"*63),
        ("wrong proof directory","path","after_view/proof-000000000000/FirstApprovals.html"),
        ("fake page","path","outputs/Pip-Day/Fixture.html"),
        ("renamed as discovery","path","outputs/Pip-Day/Discovery.html"),
        ("renamed as six","path","outputs/Pip-Day/Approvals.html"),
        ("escape path","path","outputs/Pip-Day/other/../FirstApprovals.html"),
        ("network path","path","//example.invalid/out/FirstApprovals.html"),
        ("different font","font",BAD)):
        fail(label,lambda d:setattr(d,key,value))
    fail("discovery and summary same digest",lambda d:setattr(d,"s",V.sha(d.files["approval_path/Block-0.json"])))
    fail("summary hash for discovery",lambda d:setattr(d,"s",BAD),fixture(0))
    fail("old summary pin",lambda d:setattr(d,"s",V.sha(base.files["approval_path/Summary-3.json"])),fixture(6))
    for label,mutate in (
        ("synthetic label",lambda p:p.update(mode="mixed")),
        ("extra data field",lambda p:p.update(other={})),
        ("edition float",lambda p:p.update(n=3.0)),
        ("no cumulative data",lambda p:p.update(fresh=None)),
        ("changed discovery count",lambda p:p["discovery"]["result"].update(entries=0)),
        ("changed cumulative count",lambda p:p["fresh"]["total"].update(approvals=10)),
        ("missing source",lambda p:p["links"].pop()),
        ("duplicate source",lambda p:p["links"].__setitem__(0,p["links"][1])),
        ("broken label",lambda p:p["links"][1].update(label="Other")),
        ("altered link sha",lambda p:p["links"][2].update(sha=BAD)),
        ("undeclared link field",lambda p:p["links"][0].update(extra=True))):
        fail(label,lambda d:mutate(d.payload))
    for name,target in (("traversal","approval_path/../path"),("encoded path","approval_path/%2e%2e/Plan.md"),
                        ("backslash",r"approval_path\Design.json"),("file scheme","file:///C:/invalid"),
                        ("remote URL","https://example.invalid/file"),("unc","//example.invalid/file"),
                        ("cross edition","approval_path/Summary-6.json"),("query","approval_path/Plan.md?v=1"),
                        ("drive","C:/invalid.json"),("unknown method","teams/approval_path_check/verify.py")):
        fail(name,lambda d:d.payload["links"][0].update(path=target))
    for name in ("Block-0.json","Block-2.json","Summary-3.json"):
        key="teams/approval_path_check/Checked-"+name
        fail("no proof "+name,lambda d:d.files.pop(key))
        fail("noncanonical proof "+name,lambda d:d.files.update({key:d.files[key]+b"\n"}))
    def forge_check(d):
        key="teams/approval_path_check/Checked-Block-1.json"
        proof=V.decode(d.files[key])
        proof["checks"]["counts.py"]=BAD
        d.files[key]=document(proof)
        next(link for link in d.payload["links"] if link["path"]==key)["sha"]=V.sha(d.files[key])
    fail("forged check and matching link",forge_check)
    fail("absent period",lambda d:d.files.pop("approval_path/Block-1.json"))
    fail("present period called missing",lambda d:d.files.update({"approval_path/Block-2.json":base.files["approval_path/Block-2.json"]}),fixture(3,(2,)))
    fail("all unavailable counted as zero",lambda d:summary_change(d,lambda f:f.update(total=SETS[2])),fixture(3,(1,2,3)))
    for label,mutate in (
        ("changed design",lambda f:f.update(pin=BAD)),
        ("wrong part duplicated",lambda f:f["parts"].__setitem__(1,f["parts"][0])),
        ("discovery as new part",lambda f:f["parts"].__setitem__(0,V.sha(base.files["approval_path/Block-0.json"]))),
        ("false missing marker",lambda f:f.update(missing=[1])),
        ("sum ignores one observation",lambda f:f["total"].update(retained=f["total"]["retained"]-1)),
        ("discovery added to fresh",lambda f:f.update(total=combine([f["total"],SETS[0]]))),
        ("added reuse maxima",lambda f:f["total"]["quarter"].update(largest=5))):
        fail(label,lambda d:summary_change(d,mutate))
    for label,mutate in (
        ("short follow-up",lambda b:b.update(through=b["end"]+3599)),
        ("wrong discovery window",lambda b:b.update(index=1)),
        ("boolean count",lambda b:b["result"].update(approvals=True)),
        ("unverified field",lambda b:b["result"].update(detail=[])),
        ("credit to wrong setup",lambda b:b["result"]["quarter"]["all"]["both"].update(exact={"over":1})),
        ("invalid endpoint maximum",lambda b:b["result"]["quarter"].update(largest=2))):
        fail(label,lambda d:discovery_change(d,mutate))
    def partial_credit(d):
        def alter(b):
            b["result"]=deepcopy(SETS[1])
            b["result"]["later"]["all"]["none"]["exact"]={"over":2,"unavailable":2}
        discovery_change(d,alter)
    fail("partial sales credited as original quantity",partial_credit)

    for name,old,new in (
        ("duplicate script","</body>","<script></script></body>"),
        ("duplicate evidence","</body>",'<script type="application/json" id="evidence">{}</script></body>'),
        ("unquoted data mode",'"mode":"published"','"mode":NaN'),
        ("duplicate data field",'"n":3','"n":3,"n":3'),
        ("noncompact","</script>"," </script>"),
        ("no CSP","connect-src 'none'","connect-src *"),
        ("remote stylesheet","</style>",'@import "bad.css";</style>'),
        ("unsafe css","</style>",'p{background:url(//bad)}</style>'),
        ("external script","<script>",'<script src="local.js">'),
        ("refresh","</head>",'<meta http-equiv="refresh" content="0"></head>'),
        ("embedded image","<body>",'<body><img src="local.png">'),
        ("event handler","<body>",'<body onload="void(0)">'),
        ("second link redirect","row.path;","row.path;a.href='other';"),
        ("bad script source","const data=",'fetch("local.json");const data='),
        ("browser storage","const data=",'sessionStorage.getItem("demo");const data='),
        ("unknown action","const data=",'signTransaction();const data='),
        ("broken navigation",'href="#findings"','href="#absent"'),
        ("disabled control",'<select id="set"','<select disabled id="set"'),
        ("wrong range",'min="42"','min="41"'),
        ("wrong report destination","../../work/pip-lab-v1/","../work/pip-lab-v1/"),
        ("wrong linked property","row.path;","row.label;")):
        def tamper(d):
            def modified(s):
                assert old in s and new!=old,name
                return s.replace(old,new,1)
            d.change=modified
        fail(name,tamper)
    for invalid in ("../Escaped.json","Local/Proof.json","PRN.json","Proof.HTML","proof.json.txt"):
        try:
            V.save_proof(invalid,b"{}")
        except ValueError as e:
            rejected["receipt name "+invalid]=str(e)
        else:
            raise AssertionError("invalid proof name")
    # Exercise production proof-to-publication byte comparisons without touching
    # any real folder. Install a memory reader only for this self-contained test.
    copies=[]
    for n in (0,3,6):
        page=b"memory only, edition "+str(n).encode()
        pin=V.sha(page)
        name=V.FILES[n]
        stage=V.STAGED/("proof-"+pin[:12])/name
        live=V.LIVE/name
        note=b"illustrative font license"
        memory={stage:page,live:page,live.with_name("manrope-LICENSE.txt"):note,
                stage.with_name("manrope-LICENSE.txt"):note}
        def memory_file(path,expected):
            V.check(path in memory and V.sha(memory[path])==expected,"missing or changed copy")
            return memory[path]
        with patch.dict(V.read_edition.__globals__,raw_file=memory_file,LICENSE=V.sha(note)):
            for target in (stage,live):
                assert V.read_edition(target,pin)==page
                assert V.location(target,pin,BAD,"1"*64 if n else None)==(target,n)
                assert V.location(target.relative_to(V.ROOT),pin,BAD,"1"*64 if n else None)==(target,n)
                copies.append(target.relative_to(V.ROOT).as_posix())
            assert V.location(stage.relative_to(V.LAB),pin,BAD,"1"*64 if n else None)==(stage,n)
            for item in memory:
                original=memory[item]
                memory[item]=b"changed"
                try:
                    V.read_edition(live,pin)
                except ValueError as e:
                    rejected["copy mismatch "+str(n)+" "+item.relative_to(V.ROOT).as_posix()]=str(e)
                else:
                    raise AssertionError("copy mismatch")
                memory[item]=original
    return dict(scope="Invented in-memory counters and synthetic page only. No public observation.",
                method=V.sha((HERE/"verify.py").read_bytes()),suite=V.sha((HERE/"test.py").read_bytes()),
                fixture_method=PROOF,passed=success,copy_checks=copies,refused=rejected)


def compatibility():
    # Render only a made-up payload with a placeholder font. Never call the
    # builder, inspect its fixture folder, load an app or execute JavaScript.
    base=V.LAB/"after_view"
    html,css,js=((base/name).read_bytes().decode("utf-8") for name in ("page.html","page.css","page.js"))
    for n in (0,3,6):
        d=fixture(n)
        body=html.replace("@@STYLE@@",css).replace("@@FONT@@",FONT64)
        body=body.replace("@@DATA@@",V.encode(d.payload)).replace("@@JS@@",js)
        page=V.Page()
        assert page.read(body.encode(),d.font)==d.payload
        pins=V.templates(body.encode(),page)
        d.change=lambda _:body
        verify(d)
        try:
            V.templates((body+" ").encode(),page)
        except ValueError:
            pass
        else:
            raise AssertionError("template drift")
    return pins


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"],["--templates"])):
        raise SystemExit("Use Python 3.12 -I -B -S test.py [--save|--templates]")
    SETS=examples()
    if sys.argv[1:]==["--templates"]:
        print("PASS current template structure",V.encode(compatibility()))
    else:
        result=controls()
        receipt=document(result)
        if sys.argv[1:]==["--save"]:
            V.save_proof("Synthetic.json",receipt)
            V.save_proof("Synthetic.json",receipt)
            try:
                V.save_proof("Synthetic.json",b"conflict")
            except ValueError as exc:
                assert str(exc)=="existing receipt differs"
            else:
                raise AssertionError("overwrote receipt")
            assert (HERE/"Synthetic.json").read_bytes()==receipt
        print("PASS",len(result["passed"]),"page cases,",len(result["copy_checks"]),"copy checks and",
              len(result["refused"]),"rejections",V.sha(receipt))

