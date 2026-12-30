"""PIP-108 static aggregate check. No filesystem access, browser or network."""
from datetime import datetime, UTC
from hashlib import sha256
from html.parser import HTMLParser
import re

METHOD="5bbf858a3a8f17022a5860f3ef50144e8477e31f63d6d3a12cf082938f0f5d2a"
PUBLIC0="a5ca567712be52b20d3f21615b6f16fae44a09b0c7ea714485ead6eb97bc5e16"
FIRST=int(datetime(2026,12,28,0,30,tzinfo=UTC).timestamp())
LENGTH=3*3600
MAX=2**53-1
COLUMNS=("total","first","repeat","old","sol","unresolved","missing")
KINDS=("old","sol","unresolved","ambiguous","absent")
SUBSETS=("all","first","repeat")


def require(condition,reason):
    if not condition:
        raise ValueError(reason)


def costs():
    # Hundred-thousandths of one cent. Each example includes the target.
    def account(size):
        result,remainder=divmod((128+size)*2575*60*100*100_000,10**9)
        require(remainder==0,"non-integral setup illustration")
        return result
    target,bridge,tracker=account(165),account(165),account(90)
    cases=dict(target=target,bridge=target+bridge,tracker=target+tracker,both=target+bridge+tracker)
    require(cases["tracker"]==789495 and cases["both"]==1242180,"published example discrepancy")
    return {name:f"{v//100000}.{v%100000:05d}" for name,v in cases.items()}


def exact(obj,keys,label):
    require(type(obj) is dict and obj.keys()==set(keys),label)


def summarize(periods):
    require(type(periods) is list and len(periods) in (1,2,4,7),"edition requires index 0, 1, 3 or 6")
    seen=set()
    rows={}
    for i,p in enumerate(periods):
        exact(p,("i","from_utc","until_utc","method","public","counts"),"aggregate fields")
        start=FIRST+i*LENGTH
        for k,v in (("i",i),("from_utc",start),("until_utc",start+LENGTH)):
            require(type(p[k]) is int and p[k]==v,"index or UTC window")
        h=p["public"]
        require(p["method"]==METHOD and type(h) is str and re.fullmatch("[0-9a-f]{64}",h)
                and h not in seen,"method or public proof reference")
        seen.add(h)
        buckets=p["counts"]
        exact(buckets,SUBSETS,"approval partitions")
        for row in buckets.values():
            exact(row,KINDS,"raw notice categories")
            require(all(type(x) is int and 0<=x<=MAX for x in row.values()),"invalid integer count")
        all_,first,again=(buckets[k] for k in SUBSETS)
        require(all(all_[k]==first[k]+again[k] for k in KINDS),"first/repeat mismatch by category")
        if i==0:
            require(h==PUBLIC0 and [[buckets[s][k] for k in KINDS] for s in SUBSETS]==
                    [[1,3,0,0,0],[1,1,0,0,0],[0,2,0,0,0]],"published block zero mismatch")
        rows[str(i)]=(sum(all_.values()),sum(first.values()),sum(again.values()),all_["old"],all_["sol"],
                      all_["unresolved"],all_["absent"]+all_["ambiguous"])
    require(sum(r[0] for r in rows.values())<=MAX,"unsafe count")
    # Do not pool descriptive observations with later blocks in a displayed total.
    totals={}
    for group,subset in (("early",list(rows.values())[:2]),("new",list(rows.values())[2:])):
        if subset:
            totals[group]=tuple(sum(col) for col in zip(*subset,strict=True))
    return rows,totals


VOID=set("area base br col embed hr img input link meta param source track wbr".split())
INVISIBLE=set("head script style template title noscript desc".split())
HIDDEN_STYLE=re.compile(r"(?i)(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|content-visibility\s*:\s*hidden)")
TIME=re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)")


class Reader(HTMLParser):
    """Read marked cells and visible text without interpreting CSS or running code."""
    def __init__(self):
        super().__init__()
        self.rows={"data-period":{},"data-total":{}}
        self.costs={}
        self.stack=[]
        self.row=self.cell=self.cost=None
        self.text=[]

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        require(len(a)==len(attrs),"duplicate attribute")
        hidden=bool((self.stack and self.stack[-1][1]) or tag in INVISIBLE or "hidden" in a or
                    (a.get("aria-hidden") or "").lower()=="true" or HIDDEN_STYLE.search(a.get("style") or ""))
        markers=[key for key in ("data-period","data-total","data-cost","data-col") if key in a]
        require(len(markers)<=1 and not (markers and hidden),"overlapping or hidden markers")
        marker=markers[0] if markers else ""
        depth=len(self.stack)
        if marker in self.rows:
            key=a[marker]
            require(tag=="tr" and key and self.row is None and self.cost is None and
                    key not in self.rows[marker] and any(t[0]=="table" for t in self.stack),
                    "duplicate or misplaced row")
            self.row=[]
            self.rows[marker][key]=self.row
        elif marker=="data-cost":
            key=a[marker]
            require(key and self.cost is None and self.row is None and key not in self.costs and tag not in VOID,
                    "duplicate or misplaced setup amount")
            self.cost=key
            self.costs[key]=[]
        elif marker=="data-col":
            require(self.row is not None and tag=="td","orphan column")
        if self.row is not None and marker not in self.rows:
            require(tag not in ("table","tr"),"nested data table")
            if tag in ("th","td"):
                require(depth and self.stack[-1][0]=="tr" and not hidden and self.cell is None,
                        "hidden or nested cell")
                i=len(self.row)
                require((i==0 and tag=="th" and not marker) or
                        (1<=i<=len(COLUMNS) and tag=="td" and a.get("data-col")==COLUMNS[i-1]),
                        "column order or field name")
                self.cell=[]
                self.row.append(self.cell)
        if tag not in VOID:
            self.stack.append((tag,hidden,marker))

    def handle_endtag(self,tag):
        if tag in VOID:
            return
        require(self.stack and self.stack[-1][0]==tag,"unbalanced markup at "+tag)
        _,_,marker=self.stack.pop()
        if tag in ("th","td"):
            self.cell=None
        if marker in self.rows:
            self.row=None
        if marker=="data-cost":
            self.cost=None

    def handle_data(self,data):
        if self.stack and self.stack[-1][1]:
            return
        self.text.append(data)
        if self.cell is not None:
            self.cell.append(data)
        if self.cost is not None:
            self.costs[self.cost].append(data)



def check(html_bytes,periods):
    """Raise ValueError on any mismatch. Return reproducible report metadata on success."""
    rows,totals=summarize(periods)
    require(type(html_bytes) is bytes and 0<len(html_bytes)<=8_000_000,"HTML bytes or size")
    reader=Reader()
    reader.feed(html_bytes.decode("utf-8-sig"))
    reader.close()
    require(not reader.stack,"markup left open")
    visible=" ".join(" ".join(reader.text).split())
    require(re.search(r"(?<!\w)Illustration only(?!\w)",visible),"visible Illustration only label")
    setup=costs()
    require({k:"".join(v).strip() for k,v in reader.costs.items()}==setup,"four exact setup costs in cents")
    for marker,expected in (("data-period",rows),("data-total",totals)):
        actual=reader.rows[marker]
        require(actual.keys()==expected.keys(),"period or group inventory")
        for key,counts in expected.items():
            parts=["".join(p).strip() for p in actual[key]]
            require(len(parts)==8 and parts[0],"row shape or missing label")
            if marker=="data-period":
                start=FIRST+int(key)*LENGTH
                clocks=[(int(h),int(m)) for h,m in TIME.findall(parts[0])]
                require(clocks==[(t//3600%24,t//60%60) for t in (start,start+LENGTH)],"period clock "+key)
            for col,value,printed in zip(COLUMNS,counts,parts[1:],strict=True):
                require(printed==str(value),marker+" "+key+" "+col)
    def records(table):
        return {key:dict(zip(COLUMNS,row,strict=True)) for key,row in table.items()}
    return dict(verified=True,html_sha256=sha256(html_bytes).hexdigest(),last_index=len(periods)-1,
                method=METHOD,public=[p["public"] for p in periods],periods=records(rows),
                groups=records(totals),cost_cents=setup)

