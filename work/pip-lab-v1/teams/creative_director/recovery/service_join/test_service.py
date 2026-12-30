"""Compare a demonstration control to the original screen, using invented data only."""
from dataclasses import dataclass, replace, asdict
from itertools import combinations
from pathlib import Path
import hashlib, json, re

ROOT = Path(__file__).resolve().parent

@dataclass(frozen=True)
class Row:
    transfer: str
    invoice: str
    amount: int
    accepted_work: str = "D1"
    entity: str = "E1"
    supplier: str = "S1"
    currency: str = "USD"
    cleared: bool = True
    refunded: int = 0

    @property
    def key(self):
        return (self.entity, self.supplier, self.currency, self.accepted_work)

def original(rows):
    def ref(r):
        return re.sub("[^A-Z0-9]", "", r.invoice.upper())
    return any(a.cleared and b.cleared and a.transfer != b.transfer and a.key[:3] == b.key[:3]
               and a.currency == "USD" and a.amount == b.amount and ref(a)
               and ref(a) == ref(b) for a, b in combinations(rows, 2))

def revised(rows, contracts, *, known=False, unresolved_credit=False):
    # Strictly evaluate one independent case at a time. No posting or recovery.
    if known:
        return "prior claim", 0
    if unresolved_credit:
        return "resolve credit", 0
    scope = {r.key[:3] for r in rows}
    if len(scope) != 1 or any(r.currency != "USD" for r in rows):
        return "scope mismatch", 0
    seen, groups = {}, {}
    for r in rows:
        if not all(r.key) or not r.transfer or not r.invoice:
            return "missing scope", 0
        if not r.cleared:
            return "pending transfer", 0
        if r.amount <= 0 or not 0 <= r.refunded <= r.amount:
            return "invalid net settlement", 0
        if r.transfer in seen:
            if seen[r.transfer] != r:
                return "conflicting settlement", 0
            continue
        seen[r.transfer] = r
        cap = contracts.get(r.key)
        if cap is None or cap <= 0:
            return "missing certified total", 0
        groups.setdefault(r.key, []).append(r.amount-r.refunded)
    excess = sum(max(0,sum(nets)-contracts[k]) for k,nets in groups.items() if sum(x>0 for x in nets)>=2)
    return ("review" if excess else "no signal"), excess

a, b = Row("A", "INV-51", 5000), Row("B","INV-52", 5000)
c = replace(b, accepted_work="D2", invoice="inv51")
caps = {a.key:5000, c.key:5000}
def assess(name, pair, expect, amount=0, terms=caps, **opts):
    decision, excess = revised(pair, terms, **opts)
    assert (decision,excess) == (expect,amount), (name,decision,excess)
    assert revised(pair[::-1], terms, **opts) == (decision,excess)
    return dict(name=name, original_flag=original(pair), revised_decision=decision,
                potential_excess_for_review=excess, fee_claimed=0)
results = [
    assess("one wrong digit", [a,b], "review", 5000),
    assess("different reference", [a,replace(b,invoice="STAT-82")], "review",5000),
    assess("over cap split", [replace(a,amount=4000),replace(b,amount=1500)], "review",500),
    assess("valid split", [replace(a,amount=2000),replace(b,amount=3000)], "no signal"),
    assess("different services", [a,c], "no signal"),
    assess("refunded duplicate", [a,replace(b,refunded=5000)], "no signal"),
    assess("same transfer imported twice", [a,a], "no signal"),
    assess("pending", [a,replace(b,cleared=False)], "pending transfer"),
    assess("unresolved credit", [a,b], "resolve credit", unresolved_credit=True),
    assess("prior claim", [a,b], "prior claim", known=True),
    assess("missing total", [a,b], "missing certified total", terms={}),
    assess("missing delivery", [a,replace(b,accepted_work="")], "missing scope"),
    assess("other currency", [a,replace(b,currency="EUR")], "scope mismatch"),
    assess("other supplier", [a,replace(b,supplier="S2")], "scope mismatch"),
    assess("conflicting key", [a,replace(b,transfer="A")], "conflicting settlement"),
    assess("impossible refund", [a,replace(b,refunded=5001)], "invalid net settlement"),
    assess("other legal entity", [a,replace(b,entity="E2")], "scope mismatch")
]
assert [x["name"] for x in results if x["original_flag"]] == ["different services"]
assert sum(x["revised_decision"]=="review" for x in results)==3
assert all(x["fee_claimed"]==0 for x in results)
model = json.loads((ROOT.parent/"Model.json").read_text(encoding="utf-8"))
n = model["cap_active"]
retained = n * model["price"] * (1-model["fee_rate"])
extra_hours = 2*n
expense = model["fixed_cash"]+n*(model["variable_cash"]+model["cac_cash"])
hours = model["fixed_hours"] + n*(model["fulfillment_hours"]+model["cac_hours"])+extra_hours
monthly = retained - expense - hours*40
year = (12-model["lag_months"])*retained - 12*(expense+hours*40) - model["setup_hours"]*40 - model["setup_cash"]
assert (monthly,year) == (3535,28520)
receipt={"scope":"synthetic paired cases only", "results":results, "extra_hours_mature":extra_hours,
         "total_hours_mature":hours,"monthly_net_mature_at_capacity":monthly,"year_one_net_at_capacity":year,
         "sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                   [ROOT/"Plan.md", ROOT/"test_service.py", ROOT.parent/"Model.json"]}}
(ROOT/"Results.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
print("Synthetic checks incl. reversed rows",len(results)*2,"Flags",sum(r["revised_decision"]=="review" for r in results))
print("Net monthly and first year",monthly,year)
