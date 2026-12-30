"""Static report interpreter. No file discovery or link to an active scanner."""
from json import loads
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
REVIEWED=run_path(str(HERE/"reviewed.py"))
OLD=REVIEWED["OLD"]
START,END=OLD["START"],OLD["END"]
BOUNDS=run_path(str(HERE/"controls/bounds.py"))["bounds"]
FIELDS=set("cycle at counts skipped failed label_totals row_counts projected price_marks quote_health state gate technical_pass".split())
COUNTERS=set("approved entered ballots maximum_yes reference matched unmatched MIGRATION RUG_GUARD MACRO_CHIEF risk_yes preliminary cost_veto pair_50 pair_82 fresh_rows".split())


def decode(raw):
    def strict(pairs):
        d=dict(pairs)
        if len(d)!=len(pairs):
            raise ValueError("Repeated key")
        return d
    def reject(_):
        raise ValueError("Nonfinite number")
    return loads(raw.decode("utf-8"),object_pairs_hook=strict,parse_constant=reject)


def interpret(packet):
    for item in packet.values():
        if item is None or item=={}:
            continue
        if set(item)!=FIELDS or set(item["counts"])!=set(OLD["FIRST"]["counts"]):
            raise ValueError("Unrecognized projection")
        if not set(item["row_counts"])<=COUNTERS:
            raise ValueError("Unexpected row field")
        if type(item["projected"]) is not bool or type(item["technical_pass"]) is not bool:
            raise ValueError("Invalid aggregate check")
        n=item["counts"]["candidates"]
        labels=item["label_totals"]
        if any(type(v) is not int or v<0 for v in labels.values()) or sum(labels.values())!=n:
            raise ValueError("Unreconciled candidate count")
    result=REVIEWED["cases"](packet,BOUNDS)
    totals=result["observed_totals"]
    # The separately retained first summary is not a second cycle. If its
    # richer screen is absent, do not infer unrecorded role or clock counts.
    result["first_overlap"]=START not in result["screen_gaps"]
    result["observed_screen_count"]=len(result["projected_rows"])
    result["all_projected_rows_examined"]=not result["unknown_or_unmatched"]
    result["status"]="independent original required" if totals["preliminary"] else (
        "incomplete coverage" if result["unknown_or_unmatched"] else "no preliminary match")
    return result
