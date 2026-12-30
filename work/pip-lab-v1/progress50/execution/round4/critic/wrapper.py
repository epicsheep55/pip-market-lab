"""First extra-field counterexample and required recovery state."""
from decimal import Decimal as D
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_pair as ex
sys.path.pop(0)
p = ex.p
case = ex.fixture()
key = p.seal(case["prior"])
case["extra_sale"] = case.pop("sale")
used = set()
first = p.check(case, key, used)
registered = key[0] in used
retry = p.check(ex.fixture(), key, used)
print(first, registered, retry)
assert first == ("unresolved", D(".61061"), None)
assert registered and retry == ("rejected", None, None)

# A second named field (including a competing sale) must never replace a receipt.
cases = 1
for scope, field in (("root","sale2"),("root","buy2"),("root","misc"),
                     ("held","lows2"),("sale","price2"),("buy","price2"),
                     ("prior","decision2")):
    row, used = ex.fixture(), set()
    destination = row if scope=="root" else row[scope]
    destination[field] = destination.get(field[:-1], None)
    answer = p.check(row,key,used)
    if scope in ("buy","prior"):
        assert answer == ("rejected",None,None)
    else:
        assert answer == ("unresolved",D(".61061"),None)
    assert used == (set() if scope=="prior" else {key[0]})
    if scope!="prior":
        assert p.check(ex.fixture(),key,used) == ("rejected",None,None)
    cases += 1
print(cases, "envelope cases, 7 consumed IDs refused retries, invalid prior did not consume")

# Duplicate spellings vanish on conversion to a dict. This external demonstration
# is separate from the in-memory checker. It tests no market ingestion code.
import json
def unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate")
    return obj

for raw in ('{"sale":null,"sale":{}}',
            '{"sale":{"units":0.60,"units":0.61}}'):
    assert isinstance(json.loads(raw),dict)
    try:
        json.loads(raw, object_pairs_hook=unique)
    except ValueError as err:
        assert str(err)=="duplicate"
    else:
        raise AssertionError("lost duplicate key")
print("2 separate demonstrations of duplicate-key loss before dictionary validation")
