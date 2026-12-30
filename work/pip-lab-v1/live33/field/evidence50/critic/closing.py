"""Count-only disproof from the twelve summaries pinned by Dataset."""
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path


LAB = Path(__file__).resolve().parents[4]
RECEIPT = "live33/field/dataset/Receipt.json"
SOURCES = {RECEIPT: "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"}


def read(name, expected):
    raw = (LAB / name).read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Changed summary")
    return json.loads(raw)


def proof():
    receipt = read(RECEIPT, SOURCES[RECEIPT])
    if receipt["cycles"] != list(range(17738, 17750)):
        raise ValueError("Wrong interval")
    counts, reasons = Counter(), Counter()
    lower, upper = 0, 0
    for cycle in receipt["cycles"]:
        filename = f"screens/{cycle}.json"
        report = read("live33/operator/"+filename, receipt["files"][filename])
        rows, statuses = report["row_counts"], report["label_totals"]
        n = report["counts"]["candidates"]
        if not (cycle == report["cycle"] and rows["matched"] == rows["reference"] == n
                and sum(statuses.values()) == n and rows["ballots"] == 12*n):
            raise ValueError("Incomplete membership")
        # Macro YES is explicitly recorded. The sparse preliminary counter
        # alone would not suffice to exclude an unexamined original.
        if rows["MACRO_CHIEF"] != 0 or rows.get("risk_yes", 0) or rows.get("preliminary", 0):
            raise ValueError("Preliminary exclusion no longer supported")
        counts.update({k: rows[k] for k in ("matched","reference","ballots","MIGRATION",
                                           "RUG_GUARD","MACRO_CHIEF","approved","entered")})
        reasons.update(statuses)
        rug = rows["RUG_GUARD"]
        rejected = statuses.get("entry_split_refused", 0)
        if rug != rejected:
            raise ValueError("The equality of totals changed")
        # Hold one subset fixed, enumerate the possible positions of the
        # other. This is a counting argument, not a scanner simulation.
        positions = set(range(rug))
        sizes = {len(positions.intersection(ids)) for ids in combinations(range(n), rejected)}
        lower += min(sizes)
        upper += max(sizes)
    for key in ("matched", "reference", "ballots", "approved", "entered"):
        if counts[key] != receipt["totals"][key]:
            raise ValueError("Dataset totals differ")
    if (lower, upper) != (2, 9):
        raise ValueError("Changed overlap bounds")
    return dict(checks=12, counts=dict(counts), labels=dict(reasons),
                count_only_rug_yes_and_split_refusal=[lower, upper],
                preliminary=0, first_eligible_ordinal=None, official_credit=0,
                decision="Keep 1/4. All 31 rows matched. Zero Macro Chief YES votes excludes every preliminary row independently of entry approvals.",
                disproof="The nine Rug Guard YES votes and nine split-entry refusals have matching totals by cycle. Those counts alone permit 2 to 9 shared rows. Scanner rules might narrow that range. Individual reasons cannot be assigned from these summaries.",
                next_test="Independently verify the first qualifying original in order, including market and migration evidence, all three named YES votes and no veto.")
