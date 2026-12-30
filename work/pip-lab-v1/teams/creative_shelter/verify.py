"""Verify PIP-171 source, ledgers, independent reconstruction, publication, and shocks."""
import csv
import re
import subprocess
import sys
from datetime import date
from urllib.parse import unquote
from freeze import HERE, check, digest, read, seal


def rows(name):
    with (HERE/name).open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def money(value,signed=False):
    if value=="":
        return "Unknown"
    n = int(value)
    if n==0:
        return "$0"
    sign = "−" if n<0 else ("+" if signed else "")
    return f"{sign}${abs(n)//1_000_000}.{abs(n)%1_000_000:06d}"


def day(value):
    d = date.fromisoformat(value[:10])
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{d.day} {months[d.month-1]} {d.year}"


def publication():
    text = (HERE/"README.md").read_text(encoding="utf8")
    accounts = rows("Accounts.csv")
    indexed = {(r["source"],r["cost"],r["arm"]):r for r in accounts if r["variant"]=="full"}
    names = {"btc":"BTC","majors":"Broad","no_zec":"Broad without ZEC","solana":"Solana-linked"}
    checked = []
    for src,name in names.items():
        for cost in ("standard","stress"):
            none,early,late,brake = [indexed[src,cost,a] for a in ("none","early","delayed","brake")]
            check(late["total"]==none["total"],"Delayed totals")
            checked.append([name+" · "+cost,none["sales"],money(none["total"]),money(early["total"]),
                            money(early["core"]),money(late["core"]),money(none["hold_total"])])
            short = "Without ZEC" if src=="no_zec" else name
            if early["first_lock"]:
                checked.append([short+" · "+cost,day(early["first_lock"]),money(early["first_transfer"]),
                        early["after_sales"],money(early["after_net"],True),money(early["after_min"]),
                        money(early["after_draw"])])
            if int(brake["braked"]):
                checked.append([short+" · "+cost,brake["braked"],money(brake["total"]),
                        money(brake["vs_none"],True),money(brake["draw_vs_none"],True)])
    for record in checked:
        line = "| "+" | ".join(record)+" |"
        check(text.count(line)==1,line)
    check(len(checked)==19 and sum(l.startswith("| ") for l in text.splitlines())==22,"Table coverage")
    ids = ("early","delayed","early_brake")
    effects = [int(r["effect_of_lock"]) for r in indexed.values() if r["arm"] in ids]
    check(sorted(effects)==[-2652]+[0]*23,"Matched comparisons")
    counts = [int(r["vs_none"]) for r in indexed.values() if r["arm"]=="brake"]
    check((sum(v>0 for v in counts),sum(v<0 for v in counts),counts.count(0))==(2,3,3),"Brake")
    ledger = rows("Ledger.csv")
    check(len(ledger)==6960 and sum(r["status"]=="sale" for r in ledger)==6920 and
          sum(r["status"]=="omitted" for r in ledger)==40, "Opportunity counts")
    check(all(r["unpriced"]==r["denied"]=="0" and r["small_buys"]==r["small_sales"]==r["sales"]
              for r in accounts), "Minimums and denials")
    gaps = [int(r["hold_gaps"]) for r in indexed.values() if r["arm"]=="none" and not r["hold_total"]]
    check(gaps==[28,28],"Unresolved holds")
    audit = read(HERE/"independent/Receipt.json")
    check(audit["status"]=="passed" and audit["total_checked_cells"]==191280 and
          audit["independently_sealed_cells"]==127120 and audit["accounts"]["differences"]==0 and
          audit["slots"]["differences"]==0,"Independent receipt")
    shock = read(HERE/"challenge/Reconciliation.json")
    check(shock["matched_original_anchors"]==2066 and len(shock["new_anchors"])==22 and
          shock["terminal_difference_vs_none"]==-2652, "Shock reconciliation")
    links=0
    for path in HERE.rglob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf8")):
            dest = (path.parent/unquote(target.split("#")[0])).resolve()
            check(dest.is_file() or dest==HERE/"Release.json",str(dest))
            links+=1
    return dict(published_rows=len(checked),local_links=links,independent_cells=audit["total_checked_cells"],
                reserve_pairs_full=len(effects),reserve_improvements=sum(x>0 for x in effects),
                live_trades=0,approved_policy=False)


def main():
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,"Use Python 3.12 -B")
    tasks = ["source_audit/audit.py","source_audit/overlap.py","checks.py","attribute.py",
             "independent/reconstruct.py","independent/compare.py","challenge/shocks.py","challenge/reconcile.py"]
    for file in tasks:
        subprocess.run([sys.executable,"-B",str(HERE/file)],check=True)
    checks=publication()
    paths = {p.relative_to(HERE).as_posix():digest(p) for p in sorted(HERE.rglob("*"))
             if p.is_file() and p!=HERE/"Release.json" and p.suffix in {".md",".json",".py",".csv"}}
    seal(HERE/"Release.json",dict(task="PIP-171",files=paths,checks=checks,reruns=tasks))
    print("PIP-171 verified",len(paths),"files",checks,digest(HERE/"Release.json"))


if __name__=="__main__":
    main()
