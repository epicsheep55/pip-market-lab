"""Preserve the failed text check and compare signed costs without early rounding."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import crosscheck, digest, LEAD, LENSES, OURS, RULES, unique


def expected_closures(ours):
    accounts = ours["accounts"]
    for view, label in LENSES.items():
        for rule, name in RULES.items():
            groups = {"accounts." + k.lower(): [k] for k in accounts}
            groups["independent_sleeves"] = ["Breezy", "Bizzy", "Boozy"]
            for group, keys in groups.items():
                rows = [accounts[k]["rules"][rule][view] for k in keys]
                if any(r["endpoint_cents"] is None for r in rows):
                    continue
                raw = sum(r["endpoint_cents"]-accounts[k]["principal_cents"] for k,r in zip(keys, rows))
                fee_shares = [Fraction(4235, 1 if k == "Total" else 3) for k in keys]
                fees = {"zero":Fraction(0), "full":sum(fee_shares),
                        "uniform":sum(f*r["endpoint_hour"]/720 for f,r in zip(fee_shares, rows))}
                decisions = sum(r["status"]=="next_hour_mark" for r in rows)
                prefix = f"paths.{label}.{name}.{group}"
                if group != "independent_sleeves":
                    prefix += ".summary"
                for schedule, fee in fees.items():
                    for extra in (1,5):
                        yield f"{prefix}.costs.{schedule}.change_extra_{extra}", raw-fee-100*extra*decisions


def lead_value(lead, field):
    value = lead
    for key in field.split("."):
        value = value[key]
    return value


def process():
    archive = HERE / "Match-1.json"
    first = json.loads(archive.read_bytes(), object_pairs_hook=unique)
    if first != crosscheck():
        raise ValueError("Original raw comparison changed")
    repeated = {f"paths.{lens}.trail_1.accounts.bizzy.summary.costs.uniform.change_extra_1":
                {"independent":"-0.00", "lead":"0.00"} for lens in LENSES.values()}
    if first["mismatches"] != repeated:
        raise ValueError("Unexpected original differences")
    mine = json.loads(OURS.read_bytes(), object_pairs_hook=unique)
    lead = json.loads(LEAD.read_bytes(), object_pairs_hook=unique)
    exact = {}
    hidden = {}
    signs = Counter()
    for field, gain in expected_closures(mine):
        if field in exact:
            raise ValueError("Duplicate accounting field")
        path = field.rsplit(".", 1)[0]
        group = field.split(".costs.")[0]
        quoted_gain = Fraction(lead_value(lead, path+".change_cents_exact"))
        billed = int(field[-1])*100*lead_value(lead, group+".decisions")
        printed = Fraction(lead_value(lead, field))*100
        if gain != quoted_gain - billed:
            raise ValueError("Signed amount mismatch at " + field)
        if abs(gain-printed) > Fraction(1,2) or printed.denominator != 1:
            raise ValueError("Displayed amount differs by more than half a cent at " + field)
        if not printed and gain:
            hidden[field] = str(gain)
        exact[field] = str(gain)
        signs["gain" if gain > 0 else "loss" if gain < 0 else "flat"] += 1
    if len(exact) != 204 or hidden != {name:"-29/108" for name in repeated}:
        raise ValueError("Additional rounded-away difference", hidden)
    return dict(raw_fields=first["checked"], text_mismatches_retained=len(repeated),
                signed_charge_checks=len(exact), numerical_mismatches=0, direction_counts=signs,
                subcent_loss_cents=hidden, extra_cost_results_in_cents=exact,
                digests={p.name:digest(p) for p in (archive,OURS,LEAD,HERE/"Subcent.md",Path(__file__))})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    report = process()
    rendered = json.dumps(report, sort_keys=True, indent=2) + "\n"
    destination = HERE / "Signed.json"
    if args.record:
        with destination.open("x", encoding="utf-8", newline="\n") as f:
            f.write(rendered)
    if destination.read_text(encoding="utf-8") != rendered:
        raise SystemExit("Signed receipt changed")
    print(report["signed_charge_checks"], "exact signed comparisons passed")
    print(report["subcent_loss_cents"])
