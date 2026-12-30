"""Freeze isolated scanner trial from allowlisted sources."""
from pathlib import Path
import hashlib,json,sys,re
here=Path(__file__).resolve().parent
stage=here/"staged"
baseline=json.loads((here/"Baseline.json").read_bytes())
def check(cond,msg):
    if not cond: raise RuntimeError(str(msg))
def sha(b):return hashlib.sha256(b).hexdigest()
def write(p,b):
    check(p.resolve()==p and p.is_relative_to(here),"unapproved target")
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("xb") as f:f.write(b)
    check(p.read_bytes()==b,"mismatch")
def allowed(k):
    return k in {"core/quote_monitor.py","core/health.py","core/pipeline.py","data/market_checks.py","data/feeds.py","data/review_memory.py","dashboard/server.py","dashboard/web/app.js","dashboard/web/index.html","dashboard/health.py"} or (
        k not in baseline and re.fullmatch(r"tests/test_[a-z0-9_]+[.]py",k))
def freeze(trial):
    check(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12),'python')
    check(re.fullmatch('trial[0-9]{2}',trial) and not (here/trial).exists(),trial)
    check(len(baseline)==330 and sha((here/"Baseline.json").read_bytes())=="0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae","baseline")
    manifest={}
    files={}
    for p in stage.rglob("*"):
        k=p.relative_to(stage).as_posix()
        check(p.resolve()==p,"links")
        if p.is_dir():
            check(p.name not in (".venv","runtime",".git","__pycache__"),p)
            continue
        check(k in baseline or allowed(k),k)
        data=p.read_bytes()
        if k.endswith(".py"):compile(data,k,"exec")
        check(sha(data)==baseline.get(k) or allowed(k),k)
        manifest[k]=sha(data)
        files[k]=data
    check(set(baseline)<=manifest.keys(),"missing baseline")
    for k,data in files.items():write(here/trial/k,data)
    b=(json.dumps(manifest,indent=2,sort_keys=True)+"\n").encode()
    write(here/(trial+".json"),b)
    print(trial,len(manifest),"files",sha(b))
    for k,h in sorted(manifest.items()):
        if h!=baseline.get(k):print(k,h)
if __name__=="__main__":freeze(sys.argv[1])
