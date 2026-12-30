"""Offline independent comparisons. Reads lead data files and no lead code."""
import csv
import json
from fractions import Fraction as F
from itertools import product
from collections import Counter
import sys
from check import (
    ALL_FUNDS, ELIGIBLE, MILLION, TIMES, EFFORT, FEE, YEAR, MATURE, YIELDS,
    HERE, DIGEST, appendix, decimal_text, digest, ledger, rollup, targets, study
)

ROOT = HERE.parent
checked = Counter()
variance = []


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8-sig"), parse_float=F)


def rounded(val, precision=2, mode="near"):
    return None if val is None else F(decimal_text(val, precision, mode))


def compare(section, index, observed, expected, strict=True):
    if strict:
        assert set(observed) == set(expected), (section, set(observed) ^ set(expected))
    for field, value in expected.items():
        actual = observed[field]
        if actual != value:
            variance.append([section, str(index), field, str(actual), str(value)])
        else:
            checked[section] += 1


def csv_rows(name):
    def parsed(value):
        if value == "":
            return None
        if value in ("True", "False"):
            return value == "True"
        try:
            return F(value)
        except ValueError:
            return value
    with (ROOT / (name + ".csv")).open("r", encoding="utf-8-sig", newline="") as src:
        rows = [{k: parsed(v) for k,v in r.items()} for r in csv.DictReader(src)]
    return rows


def receipts(src, fact, summary, pairs):
    assert src["sources"]["texas"]["sha256"] == DIGEST
    buyer = src["data"]["purchaser"]
    assert buyer["totals_cents"] == [ALL_FUNDS * 100, ELIGIBLE * 100]
    for i, (raw,(all_,e)) in enumerate(zip(buyer["rows_cents"], pairs, strict=True)):
        assert raw == [all_ * 100, e * 100], i
        checked["Appendix A amount cells"] += 2
    # Values transcribed independently from 10-K consolidated statements and
    # Q3 2020 10-Q (9-month columns), not companyfacts or lead code.
    statements = [
        ("2017-12-31", 161620, 46941, 6707, 4556, 3184, 13464, 9355),
        ("2018-12-31", 171776, 50456, 7358, 3351, 4593, 2426, 10398),
        ("2019-12-31", 169758, 57599, -11286, -14328, -13720, 10500, 15027),
        ("2019-09-30", 123068, 43209, -6807, -9959, -9317, 3208, 11679),
        ("2020-09-30", 117382, 41941, 3069, -431, -431, 22349, 8321),
    ]
    numeric = ("revenue", "overhead", "operating", "continuing_net", "consolidated_net",
               "cash_from_operations", "capital_spend")
    annual = [
        (2017, [113122,44372,4126,0], [68963,26930,6159,0], [29163,11700,-7942,-23864],
         9057, F("36.6"),12,102052,4569,3634,2283,0,13460),
        (2018, [115920,49526,6330,0], [69897,27767,7161,0], [26602,12413,-5231,-27449],
         6335, F("35.4"),12,104825,7370,3395,1628,0,2431),
        (2019, [116708,47283,5767,0], [64864,27618,7694,0], [27118,10440,-9142,-39997],
         -11581, F("36.6"),10,100176,9981,3465,250,10073,10500),
    ]
    col = ("year","revenue","cost_revenue","ebit","total_ebit","top_five_pct","largest_pct",
           "reported_cost","depreciation","amortization","acquisition_income","impairment",
           "management_operating_cash")
    assert len(fact["prgx"]["years"]) == len(annual)
    assert len(summary["issuer"]["prgx"]) == len(statements)
    assert src["data"]["issuer"]["latest_10k_filed"] == "2020-03-12"
    for i,(r, d) in enumerate(zip(src["data"]["issuer"]["records"], statements, strict=True)):
        mo = 12 if i < 3 else 9
        assert r["start"] == d[0][:4] + "-01-01"
        assert r["end"] == d[0]
        assert (r["form"], r["accession"]) == (
            ("10-K","0001007330-20-000003") if i < 3 else ("10-Q","0001007330-20-000013")
        )
        compare("Statement facts", i, r, dict(zip(numeric, d[1:], strict=True)), False)
        out = dict(period_end=d[0], months=mo, consolidated_revenue=d[1],
                   consolidated_operating=d[3], operating_pct=rounded(F(100*d[3], d[1])),
                   continuing_net=d[4], consolidated_net=d[5], operating_cash=d[6],
                   capex_net_disposals=d[7], operating_cash_less_capex=d[6]-d[7])
        if i < 3:
            raw = annual[i]
            compare("PRGX segment and other fields", i, fact["prgx"]["years"][i],
                    dict(zip(col, raw, strict=True)))
            sales = sum(raw[1][:2])
            direct = sum(raw[2][:2])
            assert sum(raw[3]) == raw[4] and sum(raw[2]) == raw[7] and sum(raw[1]) == d[1]
            out.update(audit_sales=sales, audit_cost_of_revenue=direct,
                       audit_cor_pct=rounded(F(100*direct,sales)), audit_ebit_pre_corporate=sum(raw[3][:2]),
                       consolidated_sga=d[2], consolidated_cor=raw[7], top_five_pct_approx=raw[5],
                       largest_pct_approx=raw[6], impairment=raw[11], management_cash_minus_statement=raw[12]-d[6])
        compare("PRGX summary", i, summary["issuer"]["prgx"][i], out)
    compare("PRGX disclosures", 0, fact["prgx"], {
        "americas_fy2012_retention_pct_management_claim":100,
        "employees_2019_approx": 1500, "billed_2019":38201, "unbilled_2019":4911,
        "refund_liabilities_2019":4513, "initial_contract_years":[1,3],
        "typical_transaction_age_months":[3,15], "claim_recovery_months":[2,4],
        "provider_cash_lag_months":None, "supplier_dollars_reviewed":None,
        "incremental_duplicate_cash":None, "annual_customer_retention":None,
    }, False)
    cot = [(2015,72060,2239,74299,12284),(2016,70656,2465,73121,10036),
           (2017,71437,1996,73433,10958)]
    assert len(summary["issuer"]["cotiviti"]) == len(fact["cotiviti"]["years"]) == len(cot)
    for i, (year, retro, other, sales, op) in enumerate(cot):
        exp = dict(year=year, retrospective=retro, other=other, revenue=sales, operating=op)
        assert sales == retro + other
        if year == 2017:
            exp.update(loss_of_client_impairment=1322)
        compare("Cotiviti segment", i, fact["cotiviti"]["years"][i], exp)
        exp.update(operating_pct=rounded(F(100*op, sales)))
        compare("Cotiviti summary", i, summary["issuer"]["cotiviti"][i], exp)
    compare("Cotiviti disclosures", 0, fact["cotiviti"], {
        "retail_clients_2017_approx":30, "top_ten_us_retailers_served_2017":8,
        "retail_average_tenure_years_greater_than":10, "retail_2017_savings_greater_than":550000,
        "annual_customer_retention":None, "retail_claims_dollars_reviewed":None,
        "incremental_duplicate_cash":None
    }, False)


def check_buyers():
    b = read("buyer/Summary.json")
    va = b["virginia"]["cohorts"]
    assert len(va) == 2
    for i, (base, recovered, dup, prior) in enumerate(
        ((22_300_000_000,502517,401000,454892), (14_400_000_000,304750,279000,244719))
    ):
        r = F(dup * MILLION, base)
        expected = dict(reviewed_approx=base, buyer_reported_collections=recovered,
                        duplicate_collections_approx=dup, increase_in_reported_collections=recovered-prior,
                        collections_per_million_reviewed_approx=rounded(F(recovered*MILLION,base),6),
                        duplicate_collections_per_million_reviewed_approx=rounded(r,6),
                        implied_gross_duplicate_fee_per_million_reviewed_approx=rounded(r/5,6),
                        buyer_duplicate_collections_less_fee_per_million_before_internal_costs_approx=rounded(r*4/5,6))
        compare("Buyer evidence", i, va[i], expected, False)
    t = b["texas_fy2009_2010"]
    compare("Buyer evidence", 2, t, {
        "reviewed_count":1904489, "reviewed":14253079188, "previously_corrected_issues_sum":30,
        "previously_corrected":1240793, "contract_findings":181696, "disputed_and_unrecovered":59912,
    },False)
    compare("Buyer evidence", 3, t["recoveries"], {
        "reported_all_categories":121784, "price_credit":30802, "noncredit_ceiling":90982,
        "reported_duplicate_residual":0, "reported_duplicate_residual_per_million_reviewed":0,
    },False)
    tx = b["texas_2015_2019"]
    compare("Buyer evidence", 4, tx, {
        "eligible":ELIGIBLE, "agencies":51, "period_start":"2015-09-01","period_end":"2019-06-30",
        "contract_signed":"2020-04-17", "contract_expiry":"2021-08-31",
        "contract_rate":F("0.225"), "reviewed":None,
    },False)
    interim = tx["interim_2021_01"]
    compare("Buyer evidence", 5, interim, {
        "appendix_b_statement_total":F("504604.56"), "appendix_c_gross":F("4095290.42"),
        "appendix_c_agreed":F("894999.39"), "appendix_c_disagreed":F("2917355.02"),
        "appendix_c_recovered":F("14560.88"), "gross_excess_over_narrative":3,
    }, False)
    for label, rows in {
        "duplicates": [(477,"3590685.86"),(212,"2475590.26"),(65,"281107.66"),(200,"833987.94"),(2,"6898.79")],
        "statements": [(37,"504601.56"),(10,"441764.76"),(3,"1825.35"),(24,"61011.45"),(4,"7662.09")],
    }.items():
        fields = ("flagged","disagreed","pending","agreed","recovered_subset")
        compare("Buyer evidence", label, interim[label], {k:[n,F(v)] for k,(n,v) in zip(fields,rows,strict=True)})
    compare("Buyer evidence", 6, tx["expiry_2021_08_31"], {
        "valid_all_categories":840613, "recovered_all_categories":205475,
        "recovered_pct_of_valid_usd":rounded(F(205475*100,840613),6),
        "recovered_per_million_eligible_blended":rounded(205475*MILLION/ELIGIBLE,6),
        "conditional_nominal_gross_fee":rounded(F(205475*225, 1000)),
        "duplicate_only_recovered":None, "duplicate_only_per_million_reviewed":None,
        "contractor_profitable_self_report":False, "renewal_declined":True,
    })


def scenario(n,h,lag,s,r):
    refund = F(6000) if (s,r) == (None,None) else s * F(r)
    a = rollup(n,lag,h,refund)
    joint = rollup(n//2,lag,h,refund/2)["mature"]
    y1 = a["profit"] >= YEAR
    success = y1 and joint >= MATURE
    raw = min((a["profit"]-YEAR)/(n*12), (joint-MATURE)/n)
    assert success == (raw >= 0)
    prices = [rounded(raw/d, mode="down") if success else None for d in (1,5)]
    if success:
        for p,d in zip(prices,(1,5),strict=True):
            assert a["profit"] - p*d*n*12 >= YEAR and joint-p*d*n >= MATURE
            higher = p + F(1,100)
            assert a["profit"] - higher*d*n*12 < YEAR or joint-higher*d*n < MATURE
    return dict(starts_month=n, hours_batch=h, lag_months=lag, spend_millions=s,
        cash_per_million_usd=r, assumed_cash_batch=rounded(refund), new_y1=a["starts"],
        matured_y1=a["matured"], not_yet_matured_y1=a["starts"] - a["matured"],
        gross_fees_y1=rounded(a["gross"]), cash_y1_before_labor=rounded(a["cash"]),
        owner_hours_y1=a["hours"], economic_y1=rounded(a["profit"]), year_one_hurdle=y1,
        mature_month=rounded(a["mature"]), economic_m13_16=rounded(a["months13_16"]),
        below_monthly_goal_y1=12-a["target_months"], negative_months_y1=a["loss_months"],
        worst_month_y1=min(m["profit"] for m in ledger(n,lag,h,refund)[:12]),
        max_month_end_cash_deficit_y1=rounded(a["shortfall"]), joint_stress_mature=rounded(joint),
        both_hurdles=success, drop_one_average_recovery_y1=rounded(a["year_drop"]),
        max_removable_pct_of_y1_fees=rounded(a["max_share"]*100,5,mode="down") if y1 else None,
        max_extra_per_introduction_100pct=prices[0], max_extra_per_introduction_20pct=prices[1])


def model(summary, independent):
    ts = csv_rows("Thresholds")
    assert len(ts) == len(summary["thresholds"]) == 12
    for i,(n,h,lag) in enumerate(product((6,10),TIMES,(2,4,6))):
        a = targets(n, lag, h)
        exp = dict(starts_month=n, hours_batch=h, lag_months=lag, starts_y1=a["starts"],
                   matured_y1=a["matured"], cash_y1_cost=12*(40*n+55), hours_y1=a["hours"],
                   cost_after_labor_y1=a["cost"], required_cash_mature=rounded(a["mature_avg"], mode="up"),
                   required_cash_y1=rounded(a["avg"], mode="up"),
                   required_cash_before_joint_stress=rounded(a["joint_avg"], mode="up"),
                   required_total_cash_y1=rounded(a["total"], mode="up"))
        compare("Thresholds.csv",i,ts[i],exp)
        compare("Summary thresholds",i,summary["thresholds"][i],exp)
    sc = csv_rows("Scenarios")
    assert len(sc) == 240
    for i, param in enumerate(product((6,10),TIMES,(2,4,6),(1,5,10,25),(0,100,250,500,1000))):
        compare("Scenarios.csv",i, sc[i], scenario(*param))
    compare("Summary counts",0,summary["sensitivity_counts"],{
        "combinations":independent["grid_count"],"annual_pass":independent["base_annual_passes"],
        "annual_and_joint_pass":independent["annual_plus_joint_mature_passes"],
    },False)
    ex = summary["exposure"]
    conc = independent["concentration"]
    compare("Summary exposure",0,ex, {
        "one_use_rows":51,"all_funds":ALL_FUNDS,"eligible":ELIGIBLE,
        "eligible_pct":rounded(conc["eligible_fraction"]*100,5),
        "largest_share_eligible_pct":rounded(conc["fraction_one"]*100,5),
        "top_five_share_eligible_pct":rounded(conc["fraction_five"]*100,5),
        "max_ten_start_months_at_any_yield":F(51,10),
    },False)
    exposures = csv_rows("Exposure")
    assert len(exposures) == 12
    assert len(ex["historical_cases"]) == 12
    for i,(key,d) in enumerate(product(YIELDS,(1,4))):
        label = {"VA02_04":"Virginia 2002-04", "VA05_06":"Virginia 2005-06"}.get(key, "Assumed "+key.split("_")[1])
        a = independent["exposure"][f"{key}_1of{d}"]
        value = a["threshold"]
        rate = a["rate"]
        rate_raw = YIELDS[key]
        hypothetical = "hypothetical_one_use_51_"
        expected = {
            "label":label, "source_rate":rounded(rate_raw,8),
            "assumed_share":F(1,d),"effective_ppm":rounded(rate,9),
            "needed_usd_batch_y1":rounded(value, mode="up"),
            "needed_usd_batch_joint":rounded(20320 * MILLION / rate, mode="up"),
            "needed_usd_month_y1":rounded(value*10, mode="up"),
            "needed_usd_all_starts_y1":rounded(value*120, mode="up"),
            "all_funds":a["all"],"eligible":a["eligible"],"both":a["both"],
            "all_funds_only":a["all_only"],"eligible_only":a["eligible_only"],
            "neither":a["neither"], "ten_start_month_equivalents":a["months_equivalent"],
            hypothetical+"cash_to_clients":rounded(a["client_once"]),
            hypothetical+"gross_fees":rounded(a["client_once"] * FEE),
            hypothetical+"economic_y1":rounded(a["profit_once"]),
            hypothetical+"lose_largest_y1":rounded(a["profit_once_big_fails"]),
            hypothetical+"max_extra_per_100pct_intro_y1_only":rounded(a["price_per_start_finite"],mode="down"),
        }
        compare("Exposure.csv",i,exposures[i],expected)
        compare("Summary exposure rows",i,ex["historical_cases"][i],expected)
    cases = {
        "previous_cash_assumption":(10,2,None,None),
        "virginia_illustration":(10,2,10,YIELDS["VA05_06"]),
        "weak":(10,2,10,100), "promising":(10,2,10,1000),
        "strongest":(10,2,25,1000), "delayed":(10,6,10,1000),
        "smaller":(6,2,25,1000), "no_refund":(10,2,10,0),
    }
    assert set(summary["examples"]) == set(cases)
    monthly = csv_rows("Monthly")
    assert len(monthly) == 16*len(cases)
    for i,(k,(n,lag,s,r)) in enumerate(cases.items()):
        compare("Summary examples",k,summary["examples"][k],scenario(n,EFFORT,lag,s,r))
        refund = F(6000) if k == "previous_cash_assumption" else s*F(r)
        for m in ledger(n,lag,EFFORT,refund):
            j = i*16 + m["month"] - 1
            compare("Monthly.csv",j,monthly[j],dict(
                scenario=k, month=m["month"], new=n, matured=m["matured"],
                client_cash_matched_to_mature_fees=rounded(m["client"]), gross_fee=rounded(m["gross"]),
                retained_fee=rounded(m["retained"]), cash_outlay=m["cash_cost"],
                cash_after_outlay=rounded(m["cash"]), cumulative_cash_before_labor=rounded(m["cum_cash"]),
                owner_hours=m["hours"], owner_cost=m["labor"], economic=rounded(m["profit"]),
            ))


def main():
    assert sys.version_info[:2] == (3,12) and __debug__
    params = appendix(False)
    independent = study(params)
    src = read("Public.json")
    evidence = read("Evidence.json")
    summary = read("Summary.json")
    receipts(src,evidence,summary,params)
    check_buyers()
    model(summary,independent)
    for key in ("inputs_sha256","tables_sha256"):
        for path, fingerprint in summary[key].items():
            compare("Lead hashes",path,{"sha256":digest(ROOT/path)}, {"sha256":fingerprint})
    results = dict(
        outcome="mismatch" if variance else "matched",
        usd_format="Rounded once for display. Minimums up, price and loss ceilings down.",
        fields_by_group=dict(checked), csv_fields=sum(v for k,v in checked.items() if k.endswith(".csv")),
        differences=variance,
        input_sha256={name:digest(ROOT/name) for name in [
            "Public.json","Evidence.json","Summary.json","buyer/Summary.json",
            "Thresholds.csv","Scenarios.csv","Exposure.csv","Monthly.csv",
            "independent/check.py","independent/Pairs.json","independent/match.py"
        ]},
    )
    print(results["outcome"], dict(checked), len(variance), variance[:10])
    if variance:
        raise SystemExit(1)
    (HERE / "Match.json").write_text(json.dumps(results, indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use assertions")
    main()
