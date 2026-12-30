"""PIP-175 repeatable offline verification, including independent calculations and printed tables."""
from datetime import date
from concurrent.futures import ThreadPoolExecutor
import re
import subprocess
import sys
from urllib.parse import unquote
from seal import HERE,SOURCE,need,load,records,digest,lock,freeze
from test_resize import tests


def dollars(value,sign=False):
    n=int(value)
    prefix="−" if n<0 else ("+" if sign else "")
    return f"{prefix}${abs(n)//1_000_000}.{abs(n)%1_000_000:06d}"


def day(s):
    d=date.fromisoformat(s)
    month="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[d.month-1]
    return f"{d.day} {month} {d.year}"


def published():
    full={(r["window"],r["cost"],r["mode"],int(r["haircut"])):r for r in records(HERE/"Accounts.csv")
          if not r["excluded"]}
    expected=[]
    for w,period in (("early","Earlier"),("later","Later")):
        for cost,label in (("standard","standard"),("stress","higher")):
            a,b,c=[full[w,cost,m,0] for m in ("Fixed62","Fixed42","Flexible")]
            expected.append([period+" · "+label,dollars(a["final"]),dollars(b["final"]),dollars(c["final"]),
                             c["sales"],dollars(c["hold62"]),dollars(c["hold42"])])
            need(int(c["final"])<int(c["hold62"]) and int(b["final"])<int(c["hold42"]),"Hold")
    groups=load(HERE/"challenge/Verified.json")["entry_sizes"]
    total={name:sum(groups[k][name] for k in ("smaller","full")) for name in
           ("sales","positive","gross","fixed","proportional","net")}
    for name,r in (("Five at 60¢ and one at 59¢",groups["smaller"]),("Subsequent 62¢ purchases",groups["full"]),
                   ("All additional purchases",total)):
        expected.append([name,str(r["sales"]),str(r["positive"]),dollars(r["gross"],True),dollars(r["fixed"]),
                        dollars(r["proportional"]),dollars(r["net"],True)])
    for m,name in (("Fixed62","Fixed 62¢"),("Fixed42","Fixed 42¢"),("Flexible","Flexible")):
        a,b=[full["later","stress",m,h] for h in (0,15)]
        expected.append([name,dollars(a["final"]),f'{float(a["drawdown_pct"]):.2f}%',day(a["from_peak"]),
                        day(a["trough"]),dollars(b["final"])])
        need(a["recovery"]=="","Recovery")
    report=(HERE/"README.md").read_text(encoding="utf8")
    for cells in expected:
        row="| "+" | ".join(cells)+" |"
        need(report.count(row)==1,row)
    need(sum(line.startswith("| ") for line in report.splitlines())==len(expected)+3,"Published table coverage")
    links=0
    for path in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",path.read_text(encoding="utf8")):
            target=(path.parent/unquote(link.split("#")[0])).resolve()
            valid_directory=(target==SOURCE/"prices" and target.is_dir() and len(list(target.glob("*.csv")))==12)
            need(target.is_file() or valid_directory or target==HERE/"Release.json",str(target))
            links+=1
    return dict(checked_rows=len(expected),local_links=links)


def script(file):
    flags=["-I","-S","-B"] if file.startswith("source_audit/") else ["-B"]
    result=subprocess.run([sys.executable,*flags,str(HERE/file)],capture_output=True)
    need(result.returncode==0,(file,result.stdout.decode(errors="replace"),result.stderr.decode(errors="replace")))
    print("Verified",file,flush=True)


def main():
    frozen=freeze()
    checks=tests()
    script("score.py")
    script("attribute.py")
    script("independent/boundaries.py")
    files=["source_audit/audit.py","source_audit/groups.py","independent/compare.py",
           "challenge/cuts.py","challenge/verify.py","readback.py"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(script,[files[0],files[2],files[3]]))
        list(pool.map(script,[files[1],files[4],files[5]]))
    pub=published()
    independent=load(HERE/"independent/Receipt.json")
    need(independent["total_lead_cells"]==864751 and independent["differences"]==0 and
         independent["sealed_cells"]==726524 and independent["original_fields"]==157886,
         "Independent cells")
    critic=load(HERE/"challenge/Receipt.json")
    need(critic["boundaries"]==42 and critic["sales"]==1178 and critic["refused"]==147,"Failure tests")
    screens=records(HERE/"Screens.csv")
    need(len(screens)==12 and all(r["all_screens"]=="0" for r in screens),"Decision gates")
    boundary=load(HERE/"independent/Boundaries.json")
    need(freeze()==frozen and len(checks)==33 and boundary["count"]==225,"Seal and edge checks")
    manifests={p.relative_to(HERE).as_posix():digest(p) for p in sorted(HERE.rglob("*"))
               if p.is_file() and p!=HERE/"Release.json" and p.suffix in (".md",".py",".csv",".json")}
    h=lock("Release.json",dict(task="PIP-175",files=manifests,verification=pub,
               checked_fields=independent["total_lead_cells"],lead_boundaries=checks,critic_boundaries=42,
               independent_boundaries=boundary["count"],confirmed_trades=0,policy_changed=False))
    print("PIP-175",len(manifests),"verified files",pub,"SHA256",h)


if __name__=="__main__":
    main()
