"""Recheck the exact corrected release, with receipts isolated in this directory."""
import json, re, sys, subprocess
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
import verify as v

PIN="a53333af76f34b6f3557b80dd982cb084da7f4bcedc4b4b92b7a7beb7132a9b9"
manifest=v.PUB/"SHA256SUMS"
v.check(v.sha(manifest)==PIN,"different release")
published={name:h for h,name in map(str.split,manifest.read_text("ascii").splitlines())}
v.check(len(published)==9 and all(v.sha(v.PUB/name)==h for name,h in published.items()),"publication")
html=(v.PUB/"Lab.html").read_text("utf-8")
data=json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>',html,re.S)[1])
del html
plan=v.read(v.LAB/"protocol.json")["data"]
screen=v.views(data,plan)
v.check(screen["unresolved_cases_with_legacy_closed_only_without_best"]==0,"partial diagnostic exposed")
split=v.split(data)
long_runs=v.long_run(data,plan)
seen=set()
masked=0
for row in v.table(v.PUB/"Cases.csv"):
    selection="/".join(row[k] for k in ("group","phase","scenario"))
    key=(selection,int(row["id"]))
    v.check(key not in seen,"duplicate")
    seen.add(key)
    q=data["views"][selection][key[1]-1]
    closed=sum(t[6] for t in q["trades"])
    unknown=q["unresolved"] is not None
    best=None if unknown or q["n"]<2 else closed-max(t[6] for t in q["trades"])
    expect=[str(q[k]) for k in ("group","phase","scenario","id","title","hours","start","end","n","wins")]
    expect.extend(v.usd(x) for x in (q["cost_total"],closed,None if unknown else closed,
                  None if unknown else 8000000+closed,best,q["hold_sol"],q["draw"]))
    expect.append(q["unresolved"]["asset"] if unknown else "")
    v.check(list(row.values())==expect,("Cases.csv",key))
    if unknown:
        v.check(all(row[k]=="" for k in ("net_usd","ending_usd","without_best_usd")),"unresolved mask")
        masked+=1
v.check(len(seen)==216 and masked==26,"cases population")
del data
subprocess.run(["node","--max-old-space-size=52",str(BASE/"labels.cjs")],check=True,stdout=subprocess.DEVNULL)
labels=v.read(BASE/"labels.json")
v.check(labels["status"]=="PASS" and labels["captionDateOnly"]==900,"labels")
sourcefiles=[v.LAB/"protocol.json",v.RUN/"receipt.json",v.RUN/"outcomes.json",v.TEAM/"raceaudit/receipt.json",
             v.TEAM/"ratchet/levels.csv",v.TEAM/"core/primary.json",v.TEAM/"core/fragility.json",
             v.LAB/"inputs/majors.bin",v.LAB/"inputs/majors.json",v.DUR/"receipt.json",
             v.DUR/"results.json",v.DUR/"ledgers.csv",v.DUR/"rolling.csv",v.DUR/"protocol.json",
             BASE.parent/"verify.py",BASE/"labels.cjs",BASE/"recheck.py"]
v.check(v.sha(manifest)==PIN and all(v.sha(v.PUB/n)==h for n,h in published.items()),"release changed during review")
doc=dict(status="PASS",manifest_sha256=PIN,published_sha256=published,
         inputs_and_auditors_sha256={p.relative_to(v.LAB).as_posix():v.sha(p) for p in sourcefiles},
         PIP_23=dict(status="PASS",masked_csv_cases=masked,**screen),
         PIP_27=dict(status="PASS",**split,loss_labels=labels["loss_points"],below_tenth=labels["belowTenth"],
                     zero_loss=labels["zeroLoss"],previously_masked_corrected=labels["previouslyMasked"],
                     nonzero_masked=len(labels["masked_positive_losses"])),
         PIP_28=dict(status="PASS",captions=labels["sales_checked"],date_only=labels["captionDateOnly"],
                     exact_utc_hours_in_csv=True,all_ledgers=long_runs))
(BASE/"receipt.json").write_text(json.dumps(doc,indent=2)+"\n",encoding="ascii",newline="\n")
print(doc["status"],PIN,doc["PIP_27"],masked,len(long_runs))
