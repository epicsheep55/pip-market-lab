"""Local document-integrity and corporate-action examples, never opens a socket."""
from pathlib import Path
from fractions import Fraction as F
import hashlib, json, re, sys
from urllib.parse import urlsplit

folder=Path(__file__).resolve().parent
papers=("README.md","Checks.md","independent/Review.md")
def require(test,message):
    if not test:
        raise ValueError(message)
def digest(blob):
    return hashlib.sha256(blob).hexdigest()
def returns(raw_before,raw_after,new_shares=1,income=0):
    return F(new_shares*raw_after+income,raw_before)-1
def verify():
    require(returns(100,50,2)==returns(50,50)==0,"split")
    require(returns(50,50,2)==1,"duplicated split")
    require(returns(100,99,income=1)==returns(100,100)==0,"distribution")
    require(returns(100,100,income=1)==F(1,100),"duplicated dividend")
    require(returns(100,49,2,2)==0,"mixed event")
    require(40_000+4000*12==88_000 and 4000*12==F(6,5)*40_000,"target")
    result={"task":"PIP-223","source_review":"Documentation only","documents":{},
            "external_links_syntax_only":0,"internal_links_checked":0,
            "examples_checked":6,"scores":0,"prices_requested":0,"authors":["equity_source","coverage_check"]}
    used=set()
    for paper in papers:
        p=folder/paper
        b=p.read_bytes()
        s=b.decode("utf8")
        require("PIP-223" in s and all(t in s for t in ("SPY","NVDA","GOOGL","QQQ")),paper)
        result["documents"][paper]=digest(b)
        for ref in re.findall(r"\[[^\]]+\]\(([^)]+)\)",s):
            link=urlsplit(ref)
            if link.scheme:
                require(link.scheme=="https" and link.netloc and link.username is None
                        and link.password is None and not re.search(r"\s",ref),paper)
                used.add(link.hostname)
                result["external_links_syntax_only"]+=1
            else:
                require((p.parent/link.path).resolve() in [(folder/x).resolve() for x in papers],paper)
                result["internal_links_checked"]+=1
    require(result["documents"][papers[2]]=="b51fe815b5c5f46b607437be37ea3a242ee804d9f713506483e589f3436d72a7","review changed")
    require({"github.com","www.dolthub.com","help.yahoo.com","www.sec.gov"}<=used,"sources")
    result["external_hosts"]=len(used)
    result["checker"]=digest(Path(__file__).read_bytes())
    return (json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
if __name__=="__main__":
    require(sys.version_info[:2]==(3,12),"Use Python 3.12")
    require(sys.argv[1:] in ([],["save"]),"Use save once or no argument to verify")
    b=verify()
    f=folder/"Review.json"
    if sys.argv[1:]:
        with f.open("xb") as out:
            out.write(b)
    require(f.read_bytes()==b,"changed")
    print(digest(b))
