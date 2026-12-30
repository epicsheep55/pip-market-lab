"""Post-scoring review of external evidence. Never execute the primary study."""
import csv
from fractions import Fraction as F
from hashlib import sha256
import json
from math import floor, ceil
from pathlib import Path

if not __debug__:
    raise RuntimeError("Requires assertions")
here = Path(__file__).resolve().parent


def read_pinned(p, expected):
    data = p.read_bytes()
    assert sha256(data).hexdigest() == expected
    return data.decode("ascii")


local = json.loads(read_pinned(here / "Checks.json", "b0e674b80f99a4dd3ee247311df52ced42229cd506fc86094980c5f66a7b5309"))
csvrows = list(csv.DictReader(read_pinned(here / "Grid.csv", "573f8772d7e03b35f4da3c38dd5666bb60ebe49c4d384f08faad4a023eeb9022").splitlines()))
primary = here.parents[1] / "price_limits" / "Bounds.json"
operator = json.loads(read_pinned(primary, "6e80b568b7c4c386f94b559f0bd9c01e8e109cda24d060f146c2c2fdb71e71d5"))
assert operator["range"] == [100,11000]
parity = {(row["plan"],row["width"],row["created"]): row for row in operator["grid"]
          if row["rate"] == 10000 and row["fee"] == 50000}
assert len(parity) == len(csvrows) == len(local["cases"]) == 24
transitions = 0
for case,record in zip(local["cases"], csvrows, strict=True):
    name = {"neither":"none", "bridge":"bridge_only", "target":"target", "both":"both"}[case["new_accounts"]]
    key = case["target_cents"]*10000, case["target_bytes"], name
    row = parity.pop(key)
    changes = [[p, {"pass":"possible","stop":"stop","reserve":"preliminary"}[status]]
               for p,status in case["changes"]]
    assert row["changes"] == changes
    assert row["possible"] == int(record["passes"]) == sum(b-a+1 for a,b in case["passes"])
    assert record["new_accounts"] == case["new_accounts"]
    assert int(record["target_bytes"]) == key[1] and int(record["target_cents"]) * 10000 == key[0]
    assert int(record["first_fail"]) == changes[1][0] == int(record["last_pass"]) + 1
    assert len(case["passes"]) == 1 and case["passes"][0][0] == 100
    assert int(record["recoveries"]) == len(case["recovered_at"]) == 0
    assert int(record["same_price_rescues"]) == sum(b-a+1 for a,b in case["same_price_rescues"])
    assert sum(int(record[k]) for k in ("passes","reserve","stop","size","reverse")) == 10901
    transitions += len(changes)-1
assert not parity
print("All 24 parity 50k groups agree, including",transitions,"state changes after the first cent.")


def exact60(case):
    """Rebuild the dollar amounts and reverse minima as fractions."""
    assert case["price"] == 6000 and case["fee"] == 50000 and case["rate"] == 10000
    lamport, micro, cap = F(60,10**9), F(1,10**6), F(82,100)
    fee = 50000 * lamport
    target = case["plan"]
    pair = [754475, {165:754475,170:767350}[case["width"]]]
    actual = dict(none=0,bridge_only=pair[0],target=pair[1],both=sum(pair))[case["created"]]
    provisional = min(target,floor((cap-fee-5000000*lamport)/micro))
    trigger = case["measure"] and provisional < target
    reserved = sum(pair) if trigger else 5000000
    final = min(target, floor((cap-fee-reserved*lamport)/micro))
    debit = final * micro
    cost = debit + actual * lamport + fee
    reverse_need = (F(95,100)*debit + fee*2) / micro
    stop_need = F(85,100)*cost + fee
    mark = F(97,100)*debit
    condition = mark > stop_need
    reverse_units, stop_units = ceil(reverse_need), floor(stop_need / micro) + 1
    assert (reverse_units-1)*micro-2*fee < F(95,100)*debit <= reverse_units*micro-2*fee
    assert (stop_units-1)*micro <= stop_need < stop_units*micro
    return dict(state="possible" if condition else "stop", floor_raw=420000, converted_target_raw=target,
                initial_raw=provisional, measured=int(trigger), reserve_lamports=reserved, final_raw=final,
                changed_from_screen=int(final != target),actual_deposit_lamports=actual,
                low_principal_1e10=debit*10**10,debit_1e10=debit*10**10,cost_1e11=cost*10**11,
                reverse_95_min_raw=reverse_units,reverse_stop_min_raw=stop_units,above_mark_1e13=stop_need*10**13,
                margin_1e13=(mark-stop_need)*10**13,
                necessary_reverse_raw=max(reverse_units,stop_units) if condition else None)


examples = set()
fields = 0
for item in operator["examples"]:
    e = item["example"]
    if e["rate"] == 10000 and e["fee"] == 50000:
        key = e["plan"],e["width"],e["created"],e["measure"]
        assert key not in examples
        examples.add(key)
        assert exact60(e) == item["result"], key
        fields += len(item["result"])
assert len(examples) == 48
print("All",fields,"values across",len(examples),"parity examples at $60 agree.")
