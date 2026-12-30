"""Offline display of the frozen next-session remittance calculations only."""
from pathlib import Path
from csv import DictReader
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
import json
import sys

folder=Path(__file__).resolve().parent
assert sys.version_info[:2]==(3,12)
digests=json.loads((folder/"Receipt.json").read_bytes())["sha256"]

def table(name):
    assert sha256((folder/name).read_bytes()).hexdigest()==digests[name]
    with (folder/name).open(encoding="utf8") as file:
        return list(DictReader(file))

rates={r["date"]:D(r["ils_per_usd"]) for r in table("Derived.csv")}
fees={"example":(5,D(".995")),"none":(0,D("1")),"high":(15,D(".99"))}
data={fee:[] for fee in fees}
for row in table("Payments.csv"):
    if (row["start"],row["cost"],row["delay_sessions"])!=("2016-01","standard","1"):
        continue
    key,day=row["transfer"],row["reference_date"]
    fixed,net=fees[key]
    assert D(row["paid_usd"])==4000
    amount=(4000-fixed)*net*rates[day]
    assert amount.quantize(D(".01"),rounding=ROUND_HALF_UP)==D(row["net_ils"])
    data[key].append([row["pay_date"],day,float(amount)])
assert all(len(t)==30 for t in data.values())
for r in table("Remittances.csv"):
    if (r["start"],r["cost"],r["delay_sessions"])==("2016-01","standard","1"):
        series=data[r["transfer"]]
        assert round(sum(x[2] for x in series),2)==float(r["ils_net_subtotal"])
        assert sum(x[2]>=15607.97 for x in series)==int(r["ils_goal_count"])

template=(folder/"View.template").read_text(encoding="utf-8")
html=template.replace("@@DATA@@",json.dumps(data,separators=(",",":")))
(folder/"Receipts.html").write_bytes(html.encode("utf-8"))
