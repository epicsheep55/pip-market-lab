"""Check the report against sealed local records and the two independent audits."""
import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

root = Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode


def h(file):
    return sha256((root/file).read_bytes()).hexdigest()


def checked(file, expected):
    assert h(file)==expected,file
    return json.loads((root/file).read_bytes())


def table(file):
    with (root/file).open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


e = checked("results/Evidence.json","9684a8994fe4071bab5dbf4997cf64f36c90bb3d6bf35e822877c8e9e4a32cea")
i = checked("independent/Receipt.json","784e946fb05b95b53074bb6f843d717a0fe9bd7accd61f33856a46c31d3547eb")
t = checked("timing/Receipt.json","a77b55bcea03241ef77144403f6e953ac9c6dd0087c14e4fb5b29fd6bda9f77c")
for name,data in e["files"].items():
    assert h("results/"+name+".csv")==data["sha256"]
for name,digest in i["files"].items():
    assert h("independent/"+name)==digest,name
for prefix,section in (("timing/","outputs"),("results/","inputs")):
    for name,digest in t[section].items():
        assert h(prefix+name)==digest,name
checked("timing/ResidualCheck.json","d334dc24a546448f678428b53621312c6352c3544d34cbbb02156adf185ff441")
assert e["attempted"]==2760 and e["failed"]==1 and e["complete"]==2759 and len(e["tests"])==19
assert e["max_gap"]<1e-8 and e["control_fields"]==27620
assert (t["cases"],t["monthly_checks"],t["order_checks"],t["eligible_bills"])==(156,16056,15312,3114)
keys = ("strategy","cost","policy","scenario","start")
def index(file):
    rows = table(file)
    result = {tuple(r[k] for k in keys):r for r in rows}
    assert len(result)==len(rows)==156
    return result
accounts,audit=index("results/Accounts.csv"),index("timing/Audit.csv")
assert accounts.keys()==audit.keys()
for key,r in accounts.items():
    a = audit[key]
    for k1,k2 in (("closing","net"),("realized","realized"),("exit_fee",None),("fees","fees"),
                  ("open_gain","open_gain"),("paid","paid"),("short","unmet"),("protected","locked"),
                  ("full","full"),("partial","partial"),("zero","zeros"),("closures","closed")):
        if k2:
            assert abs(D(r[k1])-D(a[k2]))<D("0.005001"),(key,k1)
    assert abs(D(r["realized"])+D(r["open_gain"])+D("40000")-D(r["paid"])-D(r["closing"]))<D("0.00001")
    assert D(a["request_cap"])+D(a["cash_short"])+D(a["payment_cap"])==D(a["unmet"])
    assert int(r["active"])*4000==D(a["paid"])+D(a["unmet"])
    assert D(a["sales_net"])-D(a["returned_basis"])-D(a["realized"]) in (D("0"),D("-0.01"),D("0.01"))
    assert int(r["closures"])<100

months=table("Statement.csv")
bills=[r for r in months if r["due"]]
assert len(months)==126 and len(bills)==70
assert sum(D(r["paid"]) for r in bills)==D("131396.11")
assert sum(D(r["missed"]) for r in bills)==D("148603.89")
assert sum(D(r["after_cost_gain"])>=4000 for r in bills)==9
assert all(D(r["protected_in_ending"])==80000 for r in bills)
assert bills[33]["month"]=="2023-06" and all(not D(r["paid"]) for r in bills[33:])
assert sum(D(r["paid"])==4000 for r in bills)==22
assert sum(0<D(r["paid"])<4000 for r in bills)==11
assert sum(D(r["soft_paid"]) for r in bills)==D("250285.40")
assert sum(D(r["float_paid"]) for r in bills)==D("128580.10")
assert sum(D(r["eight_paid"]) for r in bills)==D("119066.87")
for r in months:
    assert abs(D(r["opening"])+D(r["after_cost_gain"])-D(r["paid"])-D(r["ending"]))<=D(".01")
links = {}
for page in sorted(root.rglob("*.md")):
    targets = re.findall(r"\[[^\]]*\]\(([^)]+)\)",page.read_text("utf-8"))
    for ref in targets:
        file = (page.parent/unquote(ref.split("#")[0])).resolve()
        assert file.is_relative_to(root.parents[1]) and file.exists(),(page.name,ref)
    links[page.relative_to(root).as_posix()]=len(targets)
release = root/"Release.json"
files = {p.relative_to(root).as_posix():h(p) for p in sorted(root.rglob("*")) if p.is_file() and p!=release}
out = (json.dumps(dict(files=files,links=links,verified=len(accounts),bills=len(bills),orders=t["order_checks"],
                      monthly=t["monthly_checks"],rerun="matched sealed results and reproduced prior stop"),
                  indent=2,sort_keys=True)+"\n").encode("ascii")
if not release.exists():
    with release.open("xb") as f:
        f.write(out)
assert release.read_bytes()==out
print(h(release),len(files),"files",sum(links.values()),"links")
