"""Check the fixed synthetic method and references. No external activity."""
import hashlib,json,re,subprocess,sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
BOUND = LAB.parents[1]
FILES = ("Agreement.json","Hurdles.json","Hurdles.py","Method.json","Plan.md","rule.py","Synthetic.json",
         "Tests.md","verify.py","release.py","independent/Challenge.md","independent/Match.json",
         "independent/Review.md","independent/rule.py","independent/Seal.json","independent/seal.py",
         "independent/tests.py","independent/verify.py","../../multi_asset/Interface.md")


def require(test, label):
    if not test:
        raise ValueError(label)


def pins():
    return {n:hashlib.sha256((HERE/n).read_bytes()).hexdigest() for n in FILES}


def inspect():
    before = pins()
    require(before["Method.json"] == "bc738cb137aa2592303264e5da9f77469be991bcd71fecae573950faa584afbf", "lead")
    require(before["independent/Seal.json"] == "278a3a9c2b2cc2888b996f80e9276b79246989e9105a9b5c2cb103dfe4718567","review")
    commands = [["verify.py","lead"],["verify.py","both"],["independent/seal.py","check"],
                ["independent/tests.py"],["independent/verify.py"],["Hurdles.py"]]
    for cmd in commands:
        subprocess.run([sys.executable,"-B","-I","-S",*cmd],cwd=HERE,stdout=subprocess.PIPE,check=True)
    links=0
    for f in FILES:
        if f.endswith(".md"):
            entry=HERE/f
            for path in re.findall(r"\]\(([^)]+)\)",entry.read_text(encoding="utf-8")):
                ref=(entry.parent/path).resolve()
                require(ref.is_relative_to(BOUND) and ref.is_file(),(f,path))
                links+=1
    require(before == pins(),"changed source")
    return dict(task="PIP-227", limited_to="synthetic checks and arithmetic",economic_score=None,
                author="ai_companies",independent="challenge",rerun=commands,
                links_checked=links,sha256=before)


if __name__ == "__main__":
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
            sys.version_info[:2] == (3,12) and __debug__,"Python 3.12 -B -I -S")
    require(sys.argv[1:] in (["record"],["check"]),"record or check")
    results=inspect()
    data=(json.dumps(results,indent=2,sort_keys=True)+"\n").encode()
    out=HERE/"Release.json"
    if sys.argv[1]=="record":
        with out.open("xb") as f:
            f.write(data)
    require(out.read_bytes()==data,"changed release")
    print("Checked",len(FILES),"sources and",results["links_checked"],"local links")
    print("Release",hashlib.sha256(data).hexdigest())
