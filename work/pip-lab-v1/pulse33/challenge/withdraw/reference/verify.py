"""Check saved fee terms, US selection dates and ECB reference valuations offline."""
import csv
import json
from datetime import date
from fractions import Fraction as F
from hashlib import sha256
from math import ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
FX = LAB / "teams/fx_translation"


def read(path, digest):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == digest, path.name
    return data.decode("utf8")


def terms():
    read(HERE.parent / "Plan.md", "0bc4645c2ebfe31886cf23e5d8ccfb2a5303d55f5cb8bd16d00708e629e25cd6")
    read(HERE.parent / "CurrencyPlan.md", "0f1d127b4d7c9bc5020d5958726bfa5d557d02bdda437595eab9ffc417d7c2ae")
    old = LAB / "teams/invest_infra"
    alpaca = read(old / "alpaca/Evidence.md", "75ff3ae2c7eeaceb95184e2a7d52292910e9f5ab71c192f3de4fdd6ba77fe117")
    assert "1.5% charge capped at $40" in alpaca and "ILS eligibility is unverified" in alpaca
    assert "**$35** per outgoing international wire" in alpaca and "older guide gives **$50**" in alpaca
    read(old / "ibkr/Evidence.md", "ed2f332afa238494a7e559ad2f5b84978b5a63f9bffeb3fa021470b985086a90")
    read(old / "check/Signoff.md", "a69c7db4c7f1019f486e5accf4ab3e7c040591320c6290d9789d34aad27a3467")
    previous = HERE.parents[1] / "fractional"
    docs = json.loads(read(previous / "reference/Sources.json", "d71fe2b5690a03cdee6fffb5361825e825fd29aeaa4a8923178a8ee7340dd687"))["first_reads"]
    assert docs["schedule"]["page_1_outgoing_international_wire_usd"] == "35"
    assert docs["country"]["israel_live_eligibility"] is None
    return json.loads(read(previous / "Result.json", "caf324ad3ffd5b8601f12a90715956f17c679a7b3286c0e284302ed89b1cd43d"))["cases"]


def fx_inputs():
    release = json.loads(read(FX / "Release.json", "475231f17e8167cef20d974983eb1da68ee3ef3cba7e06f312aaec99b26427de"))

    def item(key):
        return read(FX / key, release["sha256"][key])

    receipt, lock, source, audit = map(lambda name: json.loads(item(name)),
        ("Receipt.json", "Lock.json", "Source.json", "independent/Cross.json"))
    assert receipt["lock"] == release["sha256"]["Lock.json"]
    assert lock["sha256"]["Source.json"] == release["sha256"]["Source.json"]
    assert source["source"] == "European Central Bank" and source["zip_sha256"] == audit["sha256_zip"]
    assert receipt["sha256"]["Derived.csv"] == audit["sha256_derived"] == release["sha256"]["Derived.csv"]
    assert audit["matched_days"] == audit["calendar_dates"] == 187 and not audit["missing"]
    assert F(str(audit["max_absolute_error"])) < F(1, 10**37)
    rows = list(csv.DictReader(item("Derived.csv").splitlines()))
    rates = {row["date"]: row["ils_per_usd"] for row in rows}
    assert len(rates) == len(rows) == 187 and list(rates) == sorted(rates)
    assert (min(rates), max(rates)) == ("2015-12-31", "2026-06-30")
    assert all(date.fromisoformat(k).isoformat() == k and F(v) > 0 for k, v in rates.items())
    history = read(LAB / "multi_asset/Adjusted.csv", lock["sha256"]["../../multi_asset/Adjusted.csv"])
    days = [row["Date"] for row in csv.DictReader(history.splitlines())]
    assert len(days) == 2902 and sorted(set(days)) == days
    return rates, days


def fee(cents):
    # Study assumption on a strictly hypothetical eligible conversion, in US cents.
    assert isinstance(cents, int) and cents >= 0
    return min(4000, ceil(F(15*cents, 1000)))


def exact(rates, start, end, usd_cents):
    if start not in rates or end not in rates or usd_cents is None:
        return None
    initial = 800*F(rates[start])
    final = usd_cents*F(rates[end])
    # Fraction rounds ties to even. Preserve exact rates until the last step.
    return [round(initial), round(final), round(final - initial)]


def compare_release(rates, days, cases):
    report = json.loads(read(HERE.parent / "Result.json", "0535673c1ddd9d8130119c3b650672905886bdcabb5eb8c5e6fdcb02da029df8"))
    assert report["orders"] == 0 and report["actual_ils_received"] is None and F(report["withdrawn_usd"]) == 0
    assert report["conditional_only"] is report["research_only"] is True
    source = {(x["start"], x["policy"], x["cost"]): x for x in cases}
    coverage = set()
    count = 0
    for case in report["cases"] + report["exchange_comparisons"]:
        year = int(case["start"][:4])
        basis = max(d for d in days if d.startswith(f"{year-1}-12"))
        period = f"{year}-12" if case["months"] == 12 else "2026-06"
        cutoff = max(d for d in days if d.startswith(period))
        if "cash_only" in case:
            assert case["prior_december"] == basis and case["endpoint"] == cutoff
            assert case["cash_only"]["cash_cents"] == 800
            tests = ("cash_only",)
        else:
            src = source[case["start"], case["policy"], case["cost"]]
            field = "first12_liquidation_usd" if case["months"] == 12 else "terminal_usd"
            assert case["original"]["cash_cents"] == 100*F(src[field])
            tests = ("original", "cross", "primary")
        for test in tests:
            entry = case[test]
            coverage.add((basis, cutoff, case.get("policy"), case.get("cost"), test))
            gross = entry["cash_cents"]
            before = gross - fee(800)
            local = before - fee(before)
            assert entry["outgoing_conversion_cents"] == fee(before)
            assert (entry["converted_cents"], entry["converted_net_cents"]) == (local, local-800)
            assert F(entry["required_ratio"]) == round(F(800, local), 10)
            for usd in (35, 50):
                assert entry["fee_only_shortfall_cents"][str(usd)] == max(0, 100*usd - gross)
                assert entry["wire_principal_shortfall_cents"][str(usd)] == max(0, 100*usd + 800 - gross)
            valuation = entry["valuation"]
            amounts = [100*F(valuation[k]) for k in ("opening_ils", "ending_reference_ils", "net_reference_ils")]
            assert amounts == exact(rates, basis, cutoff, local)
            assert valuation["nominal_loss"] == (local*F(rates[cutoff]) < 800*F(rates[basis]))
            count += 1
    assert count == len(coverage) == 76
    return count


def verify():
    cases = [x for x in terms() if x["policy"] in ("SPY", "Pair")]
    assert len(cases) == len({(x["start"], x["cost"], x["policy"]) for x in cases}) == 12
    assert [fee(x) for x in (0, 800, 788, 266600, 266601, 266667, 400000)] == [0, 12, 12, 3999, 4000, 4000, 4000]
    funded = 800 - fee(800)
    control = funded - fee(funded)
    assert (funded, control) == (788, 776)
    assert 600 + 2*100 + 1 - funded == 13
    rates, days = fx_inputs()
    idle = set()
    for c in cases:
        assert F(c["budget_usd"]) == 8 and F(c["notional_usd"]) == 6 and F(c["withdrawals_usd"]) == 0
        actual_charge = F(c["entry_fees_usd"])*100
        count = 2 if c["policy"] == "Pair" else 1
        assert actual_charge == 1 + (35*count if c["cost"] == "Ticket" else 0)
        remain = funded - 600 - actual_charge
        assert remain >= 0 and remain == 100*F(c["idle_before_sale_usd"]) - fee(800)
        idle.add(int(remain))
        y = int(c["start"][:4])
        assert c["scheduled_entry"] == min(d for d in days if d.startswith(f"{y}-01"))
        assert c["first_year_end"] == max(d for d in days if d.startswith(f"{y}-12"))
        assert c["through"] == max(d for d in days if d.startswith("2026-06"))
    assert idle == {117, 152, 187}
    endpoints, control_marks, lags, settlement = {}, {}, {}, {}
    for y in (2020, 2024):
        opening = max(d for d in days if d.startswith(f"{y-1}-12"))
        entry = min(d for d in days if d.startswith(f"{y}-01"))
        assert max(d for d in rates if d < entry) == opening
        for label, prefix in (("year1", f"{y}-12"), ("full", "2026-06")):
            closing = max(d for d in days if d.startswith(prefix))
            endpoints.update({k: rates[k] for k in (opening, closing)})
            control_marks[f"{y}_{label}"] = exact(rates, opening, closing, control)
            for missing in (opening, closing):
                masked = {k: v for k, v in rates.items() if k != missing}
                assert exact(masked, opening, closing, control) is None
            assert exact(rates, opening, closing, None) is None
            for event in (entry, closing):
                prior = max(d for d in rates if d < event)
                lags[event] = [prior, (date.fromisoformat(event) - date.fromisoformat(prior)).days]
            # Next US sessions are proxies only. Bank holidays and transfer holds can differ.
            after = days[days.index(closing) + (2 if y == 2020 and label == "year1" else 1)]
            settlement[closing] = after
            assert after not in rates
    assert control_marks == {"2020_year1": [2766,2495,-272], "2020_full": [2766,2312,-454],
                             "2024_year1": [2895,2830,-66], "2024_full": [2895,2312,-583]}
    # Wire scenarios use USD funding independently of the local conversion illustration.
    wire = {}
    for cost in (35, 50):
        wire[str(cost)] = dict(fee_gap_from_8_usd=max(0, cost-8), gap_preserving_8_usd=max(0, cost+8-8),
                               before_external_from_4000_usd=4000-cost, gross_to_net_4000_usd=4000+cost)
    return dict(research_only=True, orders=0, verified_payout_ils=None, usd_withdrawable=None,
                entry_cases=len(cases), entry_idle_us_cents=sorted(idle), control_us_cents=control,
                local_from_4000_usd_cents=400000-fee(400000), wires=wire,
                exact_ils_per_usd=endpoints, prior_date_and_age_days=lags, settlement_proxy=settlement,
                control_open_end_change_agorot=control_marks, masked_refusals=8,
                valuations_checked=compare_release(rates, days, cases))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
