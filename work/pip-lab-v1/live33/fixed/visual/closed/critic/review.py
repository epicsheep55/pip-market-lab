"""Static check of the two study pages. Only the three named local filenames are links."""
from pathlib import Path, PureWindowsPath, PurePosixPath
from runpy import run_path
import re

HERE=Path(__file__).resolve().parent
prior=run_path(str(HERE/"../../results/critic/review.py"))
facts=run_path(str(HERE/"sealed.py"))["facts"]
need,clean=prior["need"],prior["clean"]
COMPARE,EIGHT,PLAN="PriceComparison.html","EightDollars.html","Roadmap.html"


class Local(prior["Report"]):
    def __init__(self,html,sibling):
        self.allowed={sibling,PLAN}
        self.links={}
        self.original=[]
        super().__init__(html)
        self.labels_by_id={key:clean(" ".join(v)) for key,v in self.named.items()}
        need(not self.original and set(self.links)==self.allowed,"missing reciprocal or roadmap link")
        for dest,marker in self.links.items():
            need(self.labels_by_id.get(marker),"hidden or empty link")
            need({EIGHT:"$8",COMPARE:"comparison",PLAN:"roadmap"}[dest] in self.labels_by_id[marker],"caption and target differ")
            for base in [PureWindowsPath("D:/Study copy/Pip-Strategies"),PurePosixPath("/Study copy/Pip-Strategies")]:
                need((base/dest).parent==base,"link outside publication directory")
        need("30 dec 2026" in self.text and "1/4" in self.text and "0/100" in self.text,"date or credit")
        need(not re.search(r"\b(?:pending|awaiting|trading authorized|trading enabled|profit proven|live prices available|build wins|order wins)\b",self.text),"obsolete or unsupported claim")

    def handle_data(self,text):
        # A printed sheet need not include navigation. No screen hiding is allowed.
        if self.stack and self.stack[-1][0]=="style":
            text=text.replace("@media print{nav{display:none}}","")
        super().handle_data(text)

    def handle_starttag(self,tag,attrs):
        if tag=="a":
            d=dict(attrs)
            dest=d.pop("href",None)
            need(len(attrs)==len(d)+1 and dest in self.allowed and dest not in self.links,"unexpected link")
            need(set(d)<={"class","title","aria-label","id"} and "a" not in self.original,"active or nested link")
            self.links[dest]=d.setdefault("id","checked-"+dest)
            attrs=list(d.items())
        if tag not in prior["base"]["VOID"]:
            self.original.append(tag)
        super().handle_starttag({"a":"span","nav":"div"}.get(tag,tag),attrs)

    def handle_endtag(self,tag):
        if tag not in prior["base"]["VOID"]:
            need(self.original and self.original.pop()==tag,"unbalanced original elements")
        super().handle_endtag({"a":"span","nav":"div"}.get(tag,tag))


def check(comparison,eight):
    groups=facts()
    study,context=Local(comparison,EIGHT),Local(eight,COMPARE)
    need("14:35:46–14:41:17 utc" in study.text,"wrong window")
    need([k for k in study.labels if type(k) is int]==list(range(1,13)),"shifted positions")
    expected={(rnd,side,size) for rnd in (1,2,3) for side in "AB"
              for size in ({500000,750000} if rnd<3 else {500000})}
    need({k for k in study.labels if type(k) is tuple}==expected,"wrong amount or side")
    for key in expected:
        n=groups[key]
        cell=study.labels[key]
        if n:
            need(cell.startswith("0/"+str(n)+" ") and f"{n} failed" in cell and f"buy refused {n}" in cell and
                 "0 late" in cell and "0 missing" in cell,"wrong denominator or outcome")
        else:
            need(cell=="no assignments","absent rate mistaken for failure")
    need("partial" in study.text and "0.74%" in study.text and "0.75%" in study.text,"coverage or tolerance")
    summary=study.labels_by_id.get("summary","")
    need(all(x in summary for x in ("12 screens","partial discovery","36 slots","8 distinct coins","28 repeats",
        "3 coins before pricing","5 entry checks","4 with order and 1 with build","no reverse quote")),"summary counts")
    need(all(x in study.text for x in ("no fair ranking","different coins in different rounds","disconnected $10",
        "no price for the $8","no trading permissions changed","late or missing")),"study limitations")
    need(all(x in study.text for x in ("two exceeded the price impact limit","one route was refused",
        "one used the wrong pool","one check has no specific reason on record")),"invented refusal reason")
    new=context.labels_by_id.get("study","")
    need(all(x in new for x in ("closed","12 reference screens","5 entry checks","separate $10","refused",
        "no round tested both methods","no market checks or paper sales")),"wrong summary or credited study")
    earlier=context.labels_by_id.get("evidence","")
    pilot=context.labels_by_id.get("pilot","")
    need(all(x in earlier for x in ("12 watch-only scans","31 candidate reviews","22 skipped","9 failed")),"earlier scans")
    need("17738–17749" in context.text and "not started" in pilot and "no sales" in pilot,"pilot or prior boundary")
    need("cannot carry over" in pilot and "no trading permissions changed" in context.text,"pilot limits")
    return True


def negative(html,sibling):
    Local(html,sibling)
    replacements=[path+sibling for path in ("../","/","./","file:///","javascript:","//example.invalid/","D:/moved/","..\\","%2e%2e/")]
    replacements.extend([sibling+"?old",sibling+"#other",sibling.lower(),PLAN])
    broken=[html.replace('href="'+sibling+'"','href="'+bad+'"',1) for bad in replacements]
    for bad in ['<base href="../">','<script>void 0</script>','<form></form>','<img src="pixel.png">',
                '<style>nav {display:none}</style>','<style>p{background:url(other.png)}</style>',
                '<meta http-equiv="refresh" content="1">','<a href="other.html">more</a>',
                '<p>Awaiting independent review</p>','<p>Trading enabled</p>']:
        broken.append(html.replace("</body>",bad+"</body>",1))
    for attr in ["hidden","aria-hidden=\"true\"","target=\"_blank\"","onclick=\"go()\"","download"]:
        broken.append(html.replace("<a ","<a "+attr+" ",1))
    for i,altered in enumerate(broken):
        try:
            Local(altered,sibling)
        except ValueError:
            continue
        raise AssertionError(f"accepted unsafe or ambiguous change {i}")
    return len(broken)


def run():
    comparison,eight=((HERE.parent/f).read_text(encoding="utf8") for f in (COMPARE,EIGHT))
    check(comparison,eight)
    n=negative(comparison,EIGHT)+negative(eight,COMPARE)
    print("PASS both independent linked pages and",n,"link, resource or claim alterations rejected")
    return True


if __name__=="__main__":
    run()
