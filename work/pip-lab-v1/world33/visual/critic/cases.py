"""In-memory display fixtures only. No observed records, prices or requests."""
from copy import deepcopy

MARKER="data-audit-break"
BREAKOUT='</script><i data-audit-break="1">escaped?</i><script type="application/json">'
ATTRIBUTE='" data-audit-break="1" title="'
HTML='Archive <b data-audit-break="1">West & East</b>'
STAMP="2026-12-30T15:00:00Z"


def row(source,country,venue,symbol,name,kind="common",currency=None,price=None,price_kind="none",**values):
    result=dict(source=source,country=country,venue=venue,symbol=symbol,name=name,kind=kind,
                isin=None,issuer_id=None,sector=None,asof="2026-12-29" if price else None,
                currency=currency,price=price,price_kind=price_kind,prior=None,prior_asof=None,volume=None)
    result.update(values)
    return result


def source(slug,status,count):
    return dict(source=slug,sources=["https://example.invalid/"+slug],retrieved_utc=STAMP,
                asof="2026-12-29" if status=="ok" else None,status=status,rows=count,
                scope="Invented listing sample for layout tests",limitations=["Incomplete coverage"],
                units="Major currency units per share when supplied",hashes={},terms="Synthetic fixtures only")


def example():
    """Same local symbol, separate market and class. No return should be inferred for valuations."""
    rows=[
        row("mockus","US","XNYS","DLTA","North Test A",currency="USD",price="12.50",price_kind="close",
            prior="10",prior_asof="2026-12-28",volume=0,issuer_id="lab:north"),
        row("mockus","US","XNYS","DLTA.B","North Test B",issuer_id="lab:north"),
        row("mockil","IL","XTAE","DLTA","דוגמה & Test",currency="ILS",price="0.048",price_kind="delayed"),
        row("mockil","IL","XTAE","UNKN","Unknown sample",kind="unknown"),
        row("mockfund","JP","XTKS","1234","Tokyo Test",currency="USD",price="7.81",price_kind="holding"),
        row("mockfund","CA","XTSE","REF","Example receipt",kind="adr",currency="CAD",price="1.125",price_kind="reference"),
    ]
    receipts=[source(k,status,n) for k,status,n in
              (("mockus","ok",2),("mockil","partial",2),("mockfund","partial",2),("mocknone","unavailable",0))]
    return dict(mode="synthetic",generated_utc=STAMP,rows=rows,sources=receipts)


def unavailable():
    return dict(mode="synthetic",generated_utc=STAMP,rows=[],sources=[source("mocknone","unavailable",0)])


def attached():
    """Three invented rows, one secondary data panel and no supplemental listings."""
    rows=[row("mockus","US","XNYS","RADA","Invented overlap",currency="USD",price="19.010",
              price_kind="reference",price_source="sec_ftd",asof="2026-11-27",prior="17",prior_asof="2026-11-25"),
          row("mockus","US","XNYS","OTHER","Absent estimate",price_source="sec_ftd"),
          row("openfigi_xtae","IL","XTAE","AXU","Invented inventory"),
          row("twse","TW","XTAI","9999","Test unit",currency="TWD",price="4.5",price_kind="close",kind="fund")]
    sources=[source(k,status,n) for k,status,n in
             (("mockus","ok",2),("sec_ftd","partial",2),("openfigi_xtae","partial",1),("twse","partial",1))]
    sources[-1]["terms"]="Fictional credit "+HTML
    return dict(mode="synthetic",generated_utc=STAMP,rows=rows,sources=sources)


def must_refuse():
    """Test only the boundary that must reject a falsely labeled fixture in memory."""
    for suffix in ("synthetic","test.il","synthetic_us","mock-us","trial.fixture","mockus","fixture"):
        blocked=unavailable()
        blocked["sources"][0]["source"]=suffix
        blocked["mode"]="observed"
        yield suffix,blocked
    for flag in ("fixture","synthetic","test_only"):
        blocked=unavailable()
        blocked["sources"][0].update(source="source_a",**{flag:True})
        blocked["mode"]="observed"
        yield flag,blocked


def mutations(base):
    """Each case changes one field. No changed input is ever saved as an observation."""
    def case(path,value):
        item=deepcopy(base)
        node=item
        for k in path[:-1]:
            node=node[k]
        node[path[-1]]=value
        return item
    for key in ("name","sector","symbol","venue","issuer_id","timing","isin"):
        for num,bad in enumerate((BREAKOUT,HTML,ATTRIBUTE),1):
            yield "unsafe",f"{key}-{num}",case(("rows",0,key),bad)
    for key in ("scope","limitations","terms","units","sources"):
        for num,bad in enumerate((BREAKOUT,HTML,ATTRIBUTE),1):
            yield "unsafe",f"{key}-{num}",case(("sources",0,key),[bad] if key in {"limitations","sources"} else bad)
    for num,v in enumerate(("javascript:alert(0)","//example.invalid","data:text/html,untrusted","file:///sample",
                             "https://example.invalid/?q="+ATTRIBUTE,"https://example.invalid/@"+BREAKOUT),1):
        yield "unsafe",f"scheme-{num}",case(("sources",0,"sources"),[v])
    for k in ("source","price_kind","asof","country","currency","kind","prior_asof"):
        yield "unsafe","row-"+k,case(("rows",0,k),BREAKOUT)
    for k in ("source","status","asof","retrieved_utc"):
        yield "unsafe","receipt-"+k,case(("sources",0,k),BREAKOUT)
    for k in ("mode","generated_utc"):
        yield "unsafe","metadata-"+k,case((k,),BREAKOUT)
    for key in ("price","prior"):
        for i,val in enumerate([0,True,12.5,"0","-1","NaN","Infinity","1e999"," 12","$9","1,200","12.3.4",BREAKOUT]):
            yield "decimal",f"{key}-{i}",case(("rows",0,key),val)
    for num,(k,v) in enumerate((("price_kind","none"),("currency",None),("prior_asof","2026-12-30"),
                               ("prior_asof","2026-12-29"),("prior_asof",None),("asof",None),
                               ("price_kind","holding"),("price_kind","reference"),("volume",-1),
                               ("volume",True),("source","unlisted"))):
        yield "conflict",f"conflict-{k}-{num}",case(("rows",0,k),v)
    for i,(k,v) in enumerate([("status","unavailable"),("rows",True),("rows",1),("status","paid")]):
        yield "conflict",f"receipt-{k}-{i}",case(("sources",0,k),v)
    for k,v in [("asof","2099-01-01"),("asof","2026-02-30"),("currency","GBp"),("price","00.00")]:
        yield "conflict","invalid-"+k,case(("rows",0,k),v)
    for n,v in enumerate(["../Lab.html","./Lab.html","//example.invalid","javascript:x","file:///entry","Lab.html#x",BREAKOUT]):
        yield "unsafe",f"related-{n}",case(("related",),[v])
