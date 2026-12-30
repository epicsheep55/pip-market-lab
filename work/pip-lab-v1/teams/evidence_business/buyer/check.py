"""Recompute public buyer comparisons from Summary.json. No network by default."""

import argparse
import hashlib
import json
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "Summary.json").read_text(encoding="utf-8"), parse_float=D)


def rounded(x, places=6):
    return D(x).quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP)


def check_numbers():
    assert all(x is None for x in DATA["unobserved"].values())
    va = DATA["virginia"]
    assert va["contract_rate"] == D("0.20")
    assert va["additional_cohort"]["reviewed"] is None
    assert va["additional_cohort"]["duplicate_collections_per_million_reviewed"] is None
    for cohort in va["cohorts"]:
        base = D(cohort["reviewed_approx"]) / 1_000_000
        gross = cohort["buyer_reported_collections"]
        duplicates = cohort["duplicate_collections_approx"]
        fee = va["contract_rate"] * duplicates
        prior = cohort["prior_checkpoint"]
        assert gross - prior["buyer_reported_collections"] == cohort["increase_in_reported_collections"]
        assert 0 < prior["duplicate_collections_approx"] <= duplicates <= gross
        assert rounded(gross / base) == cohort["collections_per_million_reviewed_approx"]
        assert rounded(duplicates / base) == cohort["duplicate_collections_per_million_reviewed_approx"]
        assert rounded(fee / base) == cohort["implied_gross_duplicate_fee_per_million_reviewed_approx"]
        buyer = (duplicates - fee) / base
        assert rounded(buyer) == cohort["buyer_duplicate_collections_less_fee_per_million_before_internal_costs_approx"]

    tx = DATA["texas_fy2009_2010"]
    rows = tx["appendix_d"]
    assert len(rows) == len({r[0] for r in rows}) == 12
    expected = [tx[k] for k in ("reviewed_count", "reviewed", "previously_corrected_issues_sum", "previously_corrected")]
    assert [sum(col) for col in list(zip(*rows))[1:]] == expected
    rec = tx["recoveries"]
    checks = sum(rec["construction_refund_checks_issued"])
    assert checks == 64450
    assert checks + rec["bond_cost_refund_method_unspecified"] == rec["noncredit_ceiling"]
    known_items = rec["noncredit_ceiling"] + rec["price_credit"]
    assert tx["contract_findings"] - tx["disputed_and_unrecovered"] == rec["reported_all_categories"]
    assert rec["reported_all_categories"] - known_items == rec["reported_duplicate_residual"] == 0
    assert D(rec["reported_duplicate_residual"]) * 1_000_000 / tx["reviewed"] == rec["reported_duplicate_residual_per_million_reviewed"]

    later = DATA["texas_2015_2019"]
    interim = later["interim_2021_01"]
    dup, statements = interim["duplicates"], interim["statements"]
    for group in (dup, statements):
        for i in (0, 1):
            assert sum(group[k][i] for k in ("agreed", "disagreed", "pending")) == group["flagged"][i]
            assert 0 <= group["recovered_subset"][i] <= group["agreed"][i]
    for status in ("agreed", "disagreed", "recovered_subset"):
        key = "appendix_c_" + status.removesuffix("_subset")
        assert dup[status][1] + statements[status][1] == interim[key]
    assert dup["flagged"][1] + interim["appendix_b_statement_total"] == interim["appendix_c_gross"]
    diff = interim["appendix_c_gross"] - dup["flagged"][1] - statements["flagged"][1]
    assert diff == interim["gross_excess_over_narrative"] == 3

    end = later["expiry_2021_08_31"]
    recovery = D(end["recovered_all_categories"])
    assert rounded(recovery * 100 / end["valid_all_categories"]) == end["recovered_pct_of_valid_usd"]
    assert rounded(recovery * 1_000_000 / later["eligible"]) == end["recovered_per_million_eligible_blended"]
    assert rounded(recovery * later["contract_rate"], 2) == end["conditional_nominal_gross_fee"]
    assert later["reviewed"] is end["duplicate_only_recovered"] is end["duplicate_only_per_million_reviewed"] is None
    print("Matched two Virginia cohorts, 12 Texas agency rows and two Texas checkpoints.")
    print("Retained the $3 discrepancy and withheld unsupported cash rates.")


def recheck_public_pdfs():
    from urllib.request import urlopen
    from concurrent.futures import ThreadPoolExecutor

    def verify(pair):
        key, src = pair
        assert src["url"].startswith(("https://rga.lis.virginia.gov/Published/", "https://fmx.cpa.texas.gov/fm/audit/recovery/"))
        with urlopen(src["url"], timeout=35) as stream:
            observed = hashlib.sha256(stream.read()).hexdigest()
        if observed != src["sha256"]:
            raise ValueError(f"Public PDF differs for {key}. Recheck the source before using.")
        return key

    with ThreadPoolExecutor(max_workers=3) as pool:
        checked = list(pool.map(verify, DATA["sources"].items()))
    print(f"Matched {len(checked)} public PDF fingerprints.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization so assertions execute.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-pdfs", action="store_true", help="Read and verify the public source PDFs in memory.")
    args = parser.parse_args()
    check_numbers()
    if args.verify_pdfs:
        recheck_public_pdfs()
