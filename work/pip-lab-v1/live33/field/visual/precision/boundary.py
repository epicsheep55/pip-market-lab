"""Check visible captions and chronological positions independently from the page generator."""
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
import runpy


first = runpy.run_path(str(Path(__file__).with_name("first.py")))
require = first["require"]
BaseLabels = first["FirstLabels"]
CAPTIONS = {
    "reports":"RugCheck reports", "checked":"Candidates checked", "pairs":"Quote pairs",
    "skipped":"Skipped", "failed":"Failed checks", "vetoed":"Vetoed",
    "approved":"Approved", "workers":"Workers", "votes":"Votes per candidate",
}


class Element:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.parts = []

    def text(self):
        return " ".join("".join(p if type(p) is str else p.text() for p in self.parts).split())

    def inside(self, parent):
        return self is parent or self.parent is not None and self.parent.inside(parent)


class BindingTree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.nodes = []
        self.node = Element("root",[],None)

    def handle_starttag(self, tag, attrs):
        item = Element(tag,attrs,self.node)
        self.node.parts.append(item)
        self.nodes.append(item)
        if tag not in BaseLabels.VOID:
            self.node = item

    def handle_data(self, data):
        self.node.parts.append(data)

    def handle_endtag(self, tag):
        while self.node.parent is not None:
            matched = self.node.tag == tag
            self.node = self.node.parent
            if matched:
                break

    def single(self, tag, identifier=None):
        matches = [n for n in self.nodes if n.tag==tag and
                   (identifier is None or n.attrs.get("id")==identifier)]
        require(len(matches)==1, "Missing or ambiguous first scan region")
        return matches[0]


def check_binding(html):
    first["check"](html)
    tree = BindingTree()
    tree.feed(html)
    tree.close()
    fields = {n.attrs["data-first"]:n for n in tree.nodes if "data-first" in n.attrs}
    scan = tree.single("article","first-scan")
    evidence = tree.single("section","first-evidence")
    header = tree.single("header")
    f = first["labels"]()
    require(list(fields)==["date","cycle","reports","checked","pairs","published","observed",
                           "skipped","failed","vetoed","approved","workers","votes"],"First field order")
    date = fields["date"].parent
    stamp = datetime.fromtimestamp(int(first["receipt"]()["published"]),timezone.utc)
    require(date.tag=="time" and date.inside(header) and date.attrs.get("datetime")==stamp.date().isoformat()
            and date.text()==f["date"],"Date and machine time differ")
    cycle = fields["cycle"].parent
    require(cycle.inside(scan) and cycle.tag=="h3" and cycle.text()=="Cycle "+f["cycle"],"Cycle label")
    for key in ("published","observed"):
        p = fields[key].parent
        require(p.inside(evidence) and p.text()==key.title()+" "+f[key],"Clock label "+key)
    for key,caption in CAPTIONS.items():
        section = scan if key in ("reports","checked","pairs") else evidence
        value = fields[key].parent
        require(value.tag=="dd" and value.inside(section) and value.text()==f[key],"Value position "+key)
        siblings = [s for s in value.parent.parts if isinstance(s,Element)]
        require(len(siblings)==2 and siblings[0].tag=="dt" and siblings[1] is value
                and siblings[0].text()==caption,"Caption mismatch "+key)
    return True


def check_slots(cycles):
    """The first cycle is mandatory. Missing subsequent positions stay in place."""
    start = first["receipt"]()["cycle"]
    require(type(cycles) in (list,tuple) and len(cycles)==12,"Exactly twelve ordered slots required")
    for index,value in enumerate(cycles):
        require((index>0 and value is None) or (type(value) is int and value==start+index),
                "Repeated, shifted or missing first cycle")
    return True


class WindowLabels(BaseLabels):
    def handle_starttag(self, tag, attrs):
        adapted = [("data-first" if k=="data-window" else k,v) for k,v in attrs if k!="data-first"]
        super().handle_starttag(tag,adapted)


def window_labels(values):
    """The operator supplies integer totals. Never derive any source rows from these."""
    keys = {"pass","later","reports","candidates","requested","skipped","failed","pairs",
            "approved","vetoed","full_worker_slots","stale","outage"}
    require(type(values) is dict and values.keys()==keys and all(type(v) is int and v>=0 for v in values.values()),
            "Expected exact nonnegative integer totals")
    c = values["candidates"]
    require(c<=6*12 and values["reports"]<=c and values["vetoed"]+values["approved"]<=c,
            "Candidate counts disagree")
    require(values["requested"]+values["skipped"]==c and values["failed"]+values["pairs"]==values["requested"],
            "Candidate quote partition disagrees")
    # The pinned first cycle had no pair, so cannot add a positive service pass.
    require(values["pass"]==values["later"]<=11 and values["full_worker_slots"]<=12,
            "Window or worker denominator differs")
    rendered={k:str(values[k]) for k in ("skipped","failed","pairs","approved","vetoed","stale","outage")}
    rendered.update({"pass":f"{values['pass']}/12","later":f"{values['later']}/11",
                     "reports":f"{values['reports']}/{c}","checked":f"{values['requested']}/{c}",
                     "workers":f"{values['full_worker_slots']}/12"})
    return rendered


def check_window(html, values):
    require(type(html) is str,"Expected HTML text")
    parser=WindowLabels(window_labels(values))
    parser.feed(html)
    parser.close()
    require(parser.active is None and parser.seen==parser.expected.keys(),"Missing window fields")
    return True
