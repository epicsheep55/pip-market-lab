"""PIP-292. Combine issuer reports with frozen prior adjusted ranks. No outside trade or price series."""
import datetime as dt, csv, io, json, hashlib, sys, itertools, ast
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
H = lambda b: hashlib.sha256(b).hexdigest()
read = lambda s: list(csv.DictReader(io.StringIO((HERE/s).read_text(encoding="utf-8-sig"))))
assert __debug__ and sys.version_info[:2]==(3,12)
receipt = json.loads((HERE/"Receipt.json").read_bytes())
inputs = ["early/Issuers.csv","middle/Counterexamples.csv","middle/LaterChecks.csv","Recent.csv","Signals.csv","Leaders.csv",
          "Receipt.json","additions.py","../historical_membership/coverage.py"]
hashes = {name:H((HERE/name).read_bytes()) for name in inputs}
for name in ("Signals.csv","Leaders.csv"):
    assert hashes[name] == receipt["outputs"][name]
assert hashes[inputs[-1]] == receipt["files"]["teams/historical_membership/coverage.py"]
tree = ast.parse((HERE/inputs[-1]).read_bytes())
panel = next(node.value.func.value.value.split() for node in tree.body
             if isinstance(node,ast.Assign) and getattr(node.targets[0],"id",None)=="COMPANIES")
assert len(set(panel))==128
with urlopen(receipt["metadata_url"], timeout=25) as r:
    assert r.url == receipt["metadata_url"]
    meta = r.read(54261)
assert H(meta)==receipt["metadata_sha256"]
intervals=list(csv.DictReader(io.StringIO(meta.decode("utf-8-sig"))))
scores=read("Leaders.csv")
reports=[]
for r in read("early/Issuers.csv"):
    half=float(r["display_unit"])/2
    reports.append(dict(signal_year=r["year"],ticker=r["ticker"],tsr_base=r["opening_index"],tsr_end=r["closing_index"],
                        base_half_unit=0 if r["opening_index"]=="100" else half,end_half_unit=half,
                        roster_first_observed=r["first_index_session"],document_date=r["filed"],source=r["filing"]))
reports.extend(read("middle/Counterexamples.csv"))
reports.extend(r for r in read("middle/LaterChecks.csv") if r["ticker"]!="SBNY")
reports.extend(read("Recent.csv"))
out, audit = [], []
assert len(reports)==26
assert len({(r["signal_year"],r["ticker"]) for r in reports}) == len(reports)
for s in read("Signals.csv"):
    signal = s["signal"]
    year = signal[:4]
    pool = {}
    whole = set()
    for row in [r for r in reports if r["signal_year"]==year]:
        name = row["ticker"]
        assert name not in panel and row["document_date"] > s["entry"]
        selected = [r for r in intervals if r["ticker"]==name and r["start_date"]<=signal
                    and (not r["end_date"] or r["end_date"] > signal)]
        assert len(selected)==1 and selected[0]["start_date"]==row["roster_first_observed"], name
        included = selected[0]["start_date"]<=s["first"]
        if included: whole.add(name)
        first,last,a,b = map(float,(row["tsr_base"],row["tsr_end"],row["base_half_unit"],row["end_half_unit"]))
        pool[name] = [100*((last+b*d)/(first-a*d)-1) for d in (-1,0,1)]
        assert pool[name][0]>float(s["fifth_pct"])
        lag=(dt.date.fromisoformat(row["document_date"])-dt.date.fromisoformat(s["entry"])).days
        audit.append(dict(signal_year=year,ticker=name,first_session_in_interval=selected[0]["start_date"],
                          signal=signal,entry=s["entry"],prior_december_member_same_interval=included,
                          lower_pct=pool[name][0],reported_pct=pool[name][1],upper_pct=pool[name][2],
                          fifth_original_pct=s["fifth_pct"],publication_or_document_days_after_entry=lag,source=row["source"]))
    for base in ("original","filtered"):
        start = s[base].split("+")
        initial = {r["ticker"]:float(r["adjusted_pct"]) for r in scores if r["signal"]==signal and r["ticker"] in start}
        assert len(initial)==5
        for scope in ("december","same_interval"):
            active = sorted(pool if scope=="december" else whole)
            def order(modes):
                augmented = dict(initial, **{key:pool[key][mode] for key,mode in zip(active,modes,strict=True)})
                return sorted(augmented,key=lambda k:(-augmented[k], k))[:5]
            center = order([1]*len(active))
            corners = [order(modes) for modes in itertools.product([0,2],repeat=len(active))]
            assert all(set(e)==set(center) for e in corners)
            out.append(dict(signal_year=year,basis=base,outsider_scope=scope,entry=s["entry"],
                            original="+".join(start),added_to_pool="+".join(active),
                            conditional_five="+".join(center),displaced="+".join(x for x in start if x not in center),
                            lost_slots=len(set(start)-set(center)),rounding_corners=len(corners),
                            same_five_all_rounding_corners=True))
assert len(out)==44 and len(audit)==len(reports)
def save(name,b):
    f=HERE/name
    if not f.exists():
        with f.open("xb") as fh:fh.write(b)
    assert f.read_bytes()==b
    return H(b)
def table(name,rows):
    buffer=io.StringIO()
    w=csv.DictWriter(buffer,fieldnames=list(rows[0]),lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return save(name,buffer.getvalue().encode("ascii"))
totals={}
for r in out:
    label = r["basis"]+"_"+r["outsider_scope"]
    totals[label] = totals.get(label,0)+r["lost_slots"]
summary=dict(python=sys.version.split()[0],inputs=hashes,metadata_sha256=H(meta),
             issuer_years=len(audit),unique_labels=len({r["ticker"] for r in audit}),
             prior_close_same_interval=sum(r["prior_december_member_same_interval"] for r in audit),
             conditional_slots_displaced=totals,new_complete_daily_paths_verified=0,
             issuer_returns_sha256=table("Returns.csv",audit),sensitivity_sha256=table("Rerank.csv",out))
save("Additions.json",(json.dumps(summary,sort_keys=True,indent=2)+"\n").encode("ascii"))
print(summary)
