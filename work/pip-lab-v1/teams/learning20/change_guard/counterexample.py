"""Post-test challenge. Can an author supply their own evidence pin? Synthetic only."""
from copy import deepcopy
import json
from pathlib import Path
import runpy

here = Path(__file__).resolve().parent
test = runpy.run_path(str(here / "verify.py"))
history, plan, full, _ = test["fixture"]()
for row in full["rows"]:
    row["net_micro_usd"] = 1
full["rows"].insert(100, dict(event="extra_loss", inputs_known=3198, decision=3199,
                              settled=3200, net_micro_usd=-300))
independent = test["seal"](history, plan, full)
edited = deepcopy(full)
edited["rows"].pop(100)
self_issued = test["seal"](history, plan, edited)
report = {}
for label, register, pins, expected in (
    ("complete", full, independent, "chronology_only"),
    ("omitted_loss_external_pin", edited, independent, "hold"),
    ("omitted_loss_replaced_pin", edited, self_issued, "chronology_only"),
):
    result = test["inspect"](history, plan, register, pins)
    if result["state"] != expected or result["promotion"] is not False:
        raise RuntimeError(result)
    report[label] = dict(check=result, closures=len(register["rows"]),
                         synthetic_net_micro_usd=sum(r["net_micro_usd"] for r in register["rows"]))
raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("ascii")
target = here / "Counterexample.json"
if not target.exists():
    with target.open("xb") as out:
        out.write(raw)
if target.read_bytes() != raw:
    raise ValueError("preserve original counterexample")
print(raw.decode("ascii"))
