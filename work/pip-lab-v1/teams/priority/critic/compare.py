"""Compare the separately saved reviewer receipt and anonymous lead aggregates."""
from pathlib import Path
import hashlib
import json

if not __debug__:
    raise RuntimeError("Assertions required")
base = Path(__file__).resolve().parent
mine = json.loads((base/"counts.json").read_bytes())
lead = json.loads((base.parent/"results.json").read_bytes())
assert mine["seal"] == lead["seal"]
a = mine["dec24"]
b = mine["dec26_27"]
checks = 0


def compare(v, w):
    global checks
    assert v == w
    checks += 1


def rows(v, w):
    for x, y in [("n","rows"), ("yes","tagged"), ("mints","mints"), ("cycles","cycles")]:
        compare(v[x], w[y])
    compare(w["approved"], 0)
    compare(w["both_risk"], 0)


rows(a["whole"], lead["coverage"])
compare(a["mint_overlap"], lead["overlap_tokens"])
compare(a["excluded_tail"], lead["partial_tail"])
compare(a["size_shown"], lead["size_reported"])
compare(a["initial_margin_shown"], lead["initial_margin_reported"])
for n, letter in enumerate(["A", "B"]):
    rows(a["half_counts"][n], lead["halves"][letter])
    for key, arm in [("prior","prior"), ("venue","venue"), ("currency","quote")]:
        x = a[key][str(n+1)]
        y = lead["arms"][arm][letter]
        rows(x["unknown"], y["unknown"])
        for label, group in x["groups"].items():
            l = "wSOL" if label == "WSOL" else label
            rows(group["all"], y["all"][l])
            rows(group["first"], y["first_mint"][l])
            if letter == "B":
                rows(group["unseen"], y["unseen_in_A"][l])
        for cat, method in [("strict","distinct"), ("paired","same_scan"), ("spaced","first_in_block")]:
            for k,v in x[cat].items():
                compare(v, y["pairs"][method][k])
    for side in ("aligned","comparison"):
        x = b[letter.lower()][side]
        y = lead["separate_cost_study"][letter.lower()][side]
        for name in ("kept","mints","censored"):
            compare(x[name], y["spaced_starts" if name=="kept" else name])
        groups = [(x, y)]
        if letter == "B":
            z, w = b["b_spaced"][side], y["spaced"]
            groups.append((z, w))
            compare(z["size_flags"], w["complete_size_tags"])
        for u,v in groups:
            for k in ["n","complete","after_impact","after_cost","reasons"]:
                compare(u[k], v[k])
            impact = sum(q for k,q in u["reasons"].items() if "impact" in k or k.startswith("overlap"))
            compare(impact, v["all_impact_including_overlaps"])
            compare(v["other_incomplete_or_unsupported"], u["n"] - impact - u["after_impact"])
            compare(v["risk_clear"], 0)
compare(lead["prior_result"], "insufficient coverage")
compare(lead["exact_size_eligibility"], "unsupported")
print("Matched", checks, "aggregate checks against", hashlib.sha256((base.parent/"results.json").read_bytes()).hexdigest())
