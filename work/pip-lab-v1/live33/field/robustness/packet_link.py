"""Reconcile twelve screens and show why the single omission has no known cause."""
from pathlib import Path
import json, hashlib
from acceptance import check, load, EXPECTED, FIRST
from peer_drop.packet import run as jury
from critic.packet import run as challenge

SHARED = Path(__file__).resolve().parents[1]/"dataset"/"Receipt.json"
RECEIPT = "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"

def attribution():
    # Witnesses for observed coverage, without assuming either actually happened.
    r = load("screens/17743.json")
    check(r["gate"]=="partial_reports" and r["label_totals"]=={"safety":3},"omission labels")
    check("timeout" not in json.dumps(r).lower(),"updated receipt may identify cause")
    c = r["counts"]
    observed = (c["reports"], c["omissions"], c["risk_outage"])
    variants = {}
    for reason in ("ConnectTimeout","invalid report"):
        statuses = ("OK","OK",reason)
        has_report = [s=="OK" for s in statuses]
        macro = [True,True,True]
        projected=(sum(has_report), len(statuses)-sum(has_report),
                   not any(a and m for a,m in zip(has_report,macro)))
        check(projected==observed,"projection changed")
        variants[reason] = statuses.count("ConnectTimeout")
    return {"cycle":17743,"counts_alone_allow":variants,
            "distinct_timeout_omissions_min":min(variants.values()),
            "distinct_timeout_omissions_max":max(variants.values()),
            "retry_result_observable":False}

def verify(batch):
    data = SHARED.read_bytes()
    check(hashlib.sha256(data).hexdigest()==RECEIPT,"shared receipt hash")
    s = json.loads(data)
    check(s["aggregate_complete"] and not s["discrepancies"] and s["scope"]=="final","screen packet")
    check(s["files"]=={**batch["hashes"], **{k:EXPECTED[k] for k in ("First.json","ready.json")}},"screen links")
    a,b = jury(),challenge()
    x = batch["scans"]
    check(a["cycles"]==s["cycles"]==list(range(FIRST,FIRST+12)),"cycles")
    for i in a["cycles"]:
        screen = load(f"screens/{i}.json")
        check(screen["failed"]==screen["label_totals"].get("entry_split_refused",0),"failure label")
    for k,n in s["totals"].items():
        if k in x["totals"]:
            check(x["totals"][k]==n,k)
    for k in ("candidates","reports","omissions"):
        check(a[k]==x["totals"][k],k)
    check(a["partial"]==x["coverage"]["partial"] and a["no_report"]==x["coverage"]["none"]
          and a["risk_outage"]==x["risk_outage"], "independent gap tally")
    check(a["first_unchanged"] and a["covered_through_end"] and
          a["after_gap"]["cycles"][0]==x["first_complete_after_gap"][0],"gap recovery")
    for key in ("candidates","reports","omissions","skipped","requested","complete"):
        check(b["full"][key]+b["incomplete"][key]==x["totals"][key],"coverage split "+key)
    check(b["full"]["cycles"]==len(x["coverage"]["complete"]), "complete coverage")
    return dict(receipt=RECEIPT,tally=a,split=b,identifiability=attribution())
