"""First release scan: independent visible-claims check. No browser or application imports."""
import hashlib
import json
import re
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
shared = runpy.run_path(str(ROOT / "visual_roadmap/critic/review.py"))
Static = shared["Static"]
require = shared["require"]
FIRST_HASH="ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517"


def flat(value):
    return " ".join(value.casefold().replace(chr(0x2011),"-").replace(chr(0x2010),"-").split())


class Claims(Static):
    def __init__(self):
        super().__init__()
        self.ids=set()
        self.article=0
        self.records=[]

    def handle_starttag(self,tag,attrs):
        properties=dict(attrs)
        ident=properties.get("id")
        if ident:
            require(ident not in self.ids,"Duplicate ID")
            self.ids.add(ident)
        require(properties.get("role","") not in {"alert","status","log","timer"},"Dynamic role")
        require(tag!="nav","Navigation is unnecessary in a fixed report")
        super().handle_starttag(tag,attrs)
        if tag=="article":
            self.article+=1
            self.stack[-1][2].add("@article"+str(self.article))

    def handle_data(self,text):
        old=len(self.parts)
        super().handle_data(text)
        if len(self.parts)>old:
            self.records.append(self.parts[-1])

    def select(self,marker):
        return flat(" ".join(s for s,tags in self.records if marker in tags and not tags.intersection(self.rules)))


def verified_first():
    data=(ROOT/"operator/First.json").read_bytes()
    require(hashlib.sha256(data).hexdigest()==FIRST_HASH,"First receipt changed")
    first=json.loads(data)
    c=first["counts"]
    require(first["cycle"]==17738 and first["published"]<first["at"],"Wrong first scan or reversed clock")
    require((c["reports"],c["candidates"],c["requested"],c["complete"],c["workers"])==(3,3,0,0,12),"First counts")
    require((first["skipped"],first["vetoed"],first["approved"],first["failed"])==(3,3,0,0),"First outcomes")
    return first


def check(html: str):
    require(type(html) is str and 0<len(html)<500000,"Expected fixed HTML")
    receipt=verified_first()
    doc=Claims()
    doc.feed(html)
    doc.close()
    text=flat(doc.words())
    require(not re.search(r"https?://|\bwww\.|(?:auto[ -]?(?:updates?|refresh)|updates? (?:every|automatically|live)|live (?:updates?|dashboard|feed)|real.time updates?|next refresh|refreshes every|streaming now)\b",text),"External or live-update claim")
    require(re.search(r"\bwatch[- ]only\b",text),"Missing watch-only context")
    require(re.search(r"\bno trading permissions? changed\b|\btrading permissions? (?:are |remain )?unchanged\b",text),"Permissions statement missing")
    require(re.search(r"\b(?:a )?technical check cannot establish a cause or approve a trade\b",text),"Causation or approval limit missing")
    require(not re.search(r"\b(?:release|repair|patch|update) (?:caused|restored|recovered|fixed|enabled|improved)|\b(?:swaps enabled|trading authorized|orders? approved|trade approved|ready to trade|permissions? (?:granted|expanded)|released for trading)\b",text),"Unsupported attribution or permission")
    require("before the release" in text and re.search(r"price checks resumed before the release",text),"Recovery chronology")
    require("natural recovery" in text or "returned on their own" in text,"Misleading recovery attribution")
    if "window" in doc.ids or "first cycle" in text:
        require(re.search(r"\b(?:the )?first cycle is included once in (?:the )?12\b",text),"First cycle must be inside the twelve")
    require(re.search(r"market checks complete\s+1\s*(?:/|of)\s*4\b",text),"Official market measure")
    require(re.search(r"qualifying paper sales\s+0\s*(?:/|of)\s*100\b",text),"Official paper measure")
    require(len(re.findall(r"market checks complete\b",text))==1 and len(re.findall(r"qualifying paper sales\b",text))==1,"Conflicting milestone labels")
    require({"first-scan","first-evidence"}<=doc.ids,"First scan or supporting evidence absent")
    cards=[doc.select("@article"+str(n)) for n in range(1,4)]
    expected=[(17664,"before release","0/3","0/3","0"),(17683,"natural recovery","2/2","1/2","1"),(receipt["cycle"],"first after release","3/3","0/3","0")]
    for card,(cycle,heading,reports,checked,pairs) in zip(cards,expected):
        require(heading in card and re.findall(r"\bcycle\s+([0-9]+)\b",card)==[str(cycle)],"Cycle order or count")
        for label,value in [("rugcheck reports",reports),("candidates checked",checked),("quote pairs",pairs)]:
            require(card.count(label)==1 and re.search(label+r"\s+"+value+r"(?![\d/.])",card),"Mismatched "+label+" in "+str(cycle))
    require("macro veto" in cards[1],"Missing pre-release veto")
    require(cards[2]==doc.select("#first-scan"),"First label is on the wrong card")
    require("awaiting the first scan" not in text,"First result is known")
    support=doc.select("#first-evidence")
    require(support and "veto" in support,"Missing veto evidence")
    times=re.findall(r"\b\d\d:\d\d:\d\d\.\d{3} utc\b",support)
    require(times==["03:06:30.540 utc","03:06:30.654 utc"],"Published and observed times must match the separate clocks")
    require(re.search(r"publish\w*[^0-9]{0,10}03:06:30\.540",support)
            and re.search(r"observ\w*[^0-9]{0,10}03:06:30\.654",support),"Clock labels")
    require(re.search(r"\bveto\w*\s*[:\u00b7]?\s*3\b",support),"Wrong number vetoed")
    require(re.search(r"\bapprov\w*\s*[:\u00b7]?\s*0\b",support),"Wrong number approved")
    for item in ("skipped 3","failed checks 0","workers 12"):
        require(item in support and len(re.findall(r"\b"+item+r"\b",support))==1,"Missing or incorrect "+item)
    require(re.search(r"votes per candidate 12\s*\u00b7\s*12\s*\u00b7\s*12\b",support),"Voting counts are separate from approvals")
    require("quote availability untested" in cards[2] and "no risk outage or separate hold" in support,"First technical result misclassified")
    require(not re.search(r"\b(?:expired|stale|unobserved|missing scan|technical pass(?:ed)?|approved [1-9]|quotes? unavailable)\b",cards[2]+" "+support),"First cycle was observed, but prices were untested")
    require(text.index(cards[2])<text.index(support)<text.index("research milestone"),"Misplaced first evidence")
    if "window" in doc.ids:
        win=doc.select("#window")
        require(win and text.index(support)<text.index(win)<text.index("research milestone"),"Misplaced window")
        require("technical passes" in win,"Name the technical measure")
        def pass_count(label,total):
            matches=re.findall(r"\b"+label+r"\s+(\d+)\s*(?:/|of)\s*"+str(total)+r"\b",win)
            require(len(matches)==1 and int(matches[0])<=total,"Incorrect "+label+" denominator or count")
            return int(matches[0])
        overall=pass_count("all scans",12)
        later=pass_count("later scans",11)
        require(overall==later,"The first no-check cannot add a technical pass")
        require(not re.search(r"\b(?:technical passes? (?:approve|authorize)|approved trades?|trades? approved|trading enabled|confirmed profit|the repair worked)\b",win),"Technical totals overstate entry or profit")
    else:
        require(doc.article==3,"Unconfirmed additional cycles")
        require(re.findall(r"\bcycle\s+(\d{5})\b",text)==["17664","17683","17738"],"Duplicate or unrelated scan")
    require("timeout replay" in text,"Replay missing")
    replay=text.split("timeout replay",1)[1]
    require(re.search(r"original rule\s+227\b",replay) and re.search(r"revised rule\s+5\b",replay),"Replay counts")
    inherited="carry over" in replay or "no labels carried over in this sample" in replay
    require(re.search(r"repeat labels? in 307 timeout(?:-tagged)? reviews",replay) and inherited and "no recovered trades" in replay,"Inherited labels or replay limitation lost")
    require(not re.search(r"\b222\s+(?:(?:recovered|new|saved|avoided) )?(?:slots?|trades?|sales?|penalties|markets?)|\b(?:227|5) new penalties",text),"Unsupported replay gain")
    return True
