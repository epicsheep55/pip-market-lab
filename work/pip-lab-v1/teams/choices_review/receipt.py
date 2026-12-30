"""Assemble the standalone receipt after audit.py and labels.cjs."""
from audit import HERE,ROOT,PUB,RUN,PIN,START,sha,readcsv,doc,ok,utc
import audit,json,re,zipfile
numbers=doc(HERE/"numbers.json")
v=doc(HERE/"viewer.json")
ok(numbers["manifest"]==PIN and numbers["auditor"]==sha(HERE/"audit.py"),"calculation version")
ok(v["page_sha256"]==numbers["published"]["Research.html"] and v["harness_sha256"]==sha(HERE/"labels.cjs"),"viewer version")
if sha(PUB/"SHA256SUMS")!=PIN:PUB=ROOT/"desk2"/"review-43866ce8"
audit.PUB=PUB
ok(sha(PUB/"SHA256SUMS")==PIN and all(sha(PUB/n)==h for n,h in numbers["published"].items()),"frozen publication")
notes=(PUB/"Notes.md").read_text(encoding="utf-8")
tables=[[c.strip() for c in line.strip("|").split("|")] for line in notes.splitlines() if line.startswith("| ") and not line.startswith("| Choice")]
ok(len(tables)==17,"notes table population")
baskets=doc(RUN/"results.json")["outcome"]
as_money=lambda n:"Unknown" if n is None else "$"+format((n+START)/1e6,".2f")
std=["standard","stress","lower"]
note_rows={}
for g in ("majors","solana"):
    rows=tables[:9] if g=="majors" else tables[9:]
    names=["cash","sol","fixed","leader","positive","resilient","proof","retire"]
    if g=="majors":names.append("exclude")
    cols=std if g=="majors" else std[:2]
    for row,mode in zip(rows,names):
        if mode=="sol":
            vals=["1"]+(["\u2014"] if g=="majors" else [])+[as_money(baskets[g]["sol"][k]) for k in cols]
        else:
            lookup={t["scenario"]:t for t in baskets[g]["portfolios"] if t["policy"]==mode and t["division"]=="no_split"}
            counts=[str(lookup["standard"]["closes"])]
            if g=="majors":counts.append(str(lookup["standard"]["skip"]))
            vals=counts+[as_money(lookup[k]["net"]) for k in cols]
        ok(row[1:]==vals,"notes data",row,vals)
        note_rows[g+"/"+mode]=row
process=doc(PUB/"Process.json");run=doc(RUN/"receipt.json")
ok(all(utc(run[k]//10**9)==process[k] for k in ("started","ended")),"published run time")
links=[]
for name in ["Methods.md","Notes.md"]:
    for ref in re.findall(r"\]\(([^)]*)\)",(PUB/name).read_text("utf8")):
        if not (PUB/ref).is_file():links.append([name,ref])
ok(links==[["Methods.md","../round2/Protocol.json"]],"link discrepancies")
with zipfile.ZipFile(PUB/"Replay.zip") as z:
    ok("round2/Protocol.json" in z.namelist(),"alternate protocol reference")
    inner={n:h for h,n in map(str.split,z.read("SHA256SUMS").decode("ascii").splitlines())}
excluded=[q for q in readcsv("Trailing.csv") if q["net_usd"]==""]
ok(len(excluded)==36 and all(not q["chosen_in"] for q in excluded),"selection exclusions")
ok(sum(not q["net_usd"] for q in readcsv("Rehearsals.csv"))==42,"unpriced rehearsals")
ok(sum(bool(q["retirement"]) for q in readcsv("Choices.csv"))==8,"retirements")
openrows=[q for q in readcsv("Accounts.csv") if q["status"]=="unpriced"]
ok(len(openrows)==45 and all(not r["net_usd"] and not r["final_usd"] and not r["omit_best_month_usd"] and not r["omit_best_trade_usd"] for r in openrows),"open masks")
ok(v["noPositiveMonthPhrase"]==15,"omission caveat")
source={n:sha(HERE/n) for n in ["audit.py","labels.cjs","receipt.py","numbers.json","viewer.json"]}
result=dict(status="PASS with presentation notes",scope="PIP-34, frozen Round 2B and monthly decision viewer",material_discrepancies=0,
        audited_release_sha256=PIN,public_files=numbers["published"],replay_files=inner,audit_files=source,
        checked_rows=numbers["public_rows"],published_notes_tables=note_rows,
        counts=dict(complete_with_sales=v["completedWithSales"],always_cash=v["idle"],unpriced=v["missingPaths"],
                    missing_practice_cells=42,unavailable_trailing_scores=36,unavailable_scores_selected=0,one_month_retirements=8,
                    month_panels=v["panels"],explicit_cash=v["chosenCash"],selected_no_signal=v["noSignal"],
                    known_with_sales=v["pricedSales"],first_gap=v["unpriced"],post_gap_only=v["researchOnly"],
                    post_gap_planned_cash=v["cashAfterStop"],gate_cells=v["checks"]),
        examples_microdollars=numbers["baskets"]["majors"]["examples"],missing_price=dict(pair="ORCAUSDC",
        opened_utc="2025-11-12 19:00",price_missing_utc="2025-11-12 22:00",scheduled_exit_utc="2025-11-13 19:00"),
        findings=["The viewer labels a missing held-hour price as a missing sale price.",
          "None of the 15 broad resilient cases has a positive month. The displayed best profitable month comparison therefore subtracts zero.",
          "Opening a policy often selects its best historical month in the chart. This focus occurs after evaluation and cannot alter any trade.",
          "The standalone Methods.md predecessor link is broken. The referenced file is present inside Replay.zip."],
        limits="No layout test. Rebuilt votes from frozen feature records, then priced all practice and account trades independently using frozen hourly tapes. The original markets were reused.")
(HERE/"receipt.json").write_text(json.dumps(result,indent=2)+"\n",encoding="ascii",newline="\n")
print(result["status"],result["counts"])
