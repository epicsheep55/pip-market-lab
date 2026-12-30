"""Synthetic descriptions only. The optional injected classifier sees no archived text."""


def check(classify=None):
    if classify is None:
        from pathlib import Path
        from runpy import run_path
        classify = run_path(str(Path(__file__).with_name("class.py")))["classify"]

    flags = ("revenue_share", "royalty", "payment_cap", "valuation_cap")
    names = set(flags) | {"kind", "structured_kind", "base_kind"}
    allowed = set("equity_common equity_preferred equity_other safe convertible debt revenue_share "
                  "royalty other unknown mixed".split())
    totals = {}

    def verify(group, tag, descriptor, kind, evidence="", base=None):
        x = classify(tag, descriptor)
        i = totals.get(group, 0) + 1
        if (x.keys() != names or any(type(x[k]) is not bool for k in flags)
                or any(x[k] not in allowed for k in names-set(flags))
                or kind != x["kind"] or (base is not None and x["base_kind"] != base)
                or evidence != "".join(c for c, f in zip("rypv", flags) if x[f])):
            raise ValueError("synthetic " + group + " " + str(i))
        totals[group] = i
        return x

    for tag, expected in (("Common Stock", "equity_common"), ("Preferred Stock", "equity_preferred"),
                          ("Debt", "debt"), ("Other", "unknown")):
        for casing in (tag.upper(), tag.lower(), tag):
            row = verify("typed", casing, None, expected)
            if row["structured_kind"] != ("other" if tag == "Other" else expected):
                raise ValueError("structured anchor")

    for label, expected in (
            ("Simple Agreement for Future Equity", "safe"), ("S.A.F.E.", "safe"),
            ("CrowdSAFE", "safe"), ("SAFE convertible to common stock", "safe"),
            ("Convertible Promissory Note for common stock", "convertible"),
            ("Convertible Preferred Stock", "equity_preferred"),
            ("Class A Non-Voting Common Shares", "equity_common"),
            ("LLC membership interests", "equity_other"), ("Promissory Note", "debt"),
            ("Units", "other"), ("Film financing", "other"), ("Profit participation", "other"),
            ("Warrant for common stock", "other"), ("Equity and debt", "mixed"),
            ("A SAFE and a promissory note", "mixed"), ("Non-revenue-sharing note", "debt"),
            ("Common Stock and Warrants", "mixed"), ("Debt and preferred stock", "mixed")):
        verify("instruments", "Other", label, expected)

    for label in ("Revenue Participation Units", "Revenue participation interests",
                  "revenue sharing agreement", "Rev-share", "revshare", "share of gross revenues",
                  "Revenue share cap table",
                  "Investors receive 3% of gross revenue", "5% of monthly sales distributed to investors"):
        verify("linked", "Other", label, "revenue_share", "r")
    for label in ("Royalty Agreement", "Royalty interests", "Quarterly royalties"):
        verify("royalties", "Other", label, "royalty", "y")

    for tag, label, expected, base in (
            ("Debt", "revenue participation", "r", "debt"),
            ("Other", "revenue share promissory note", "r", "debt"),
            ("Other", "SAFE with revenue share", "r", "safe"),
            ("Other", "SAFE with revenue participation and valuation cap", "rv", "safe"),
            ("Other", "Convertible note with revenue share", "r", "convertible"),
            ("Other", "revenue sharing and royalties", "ry", "other"),
            ("Other", "debt with royalty payments capped at 120% of principal", "yp", "debt"),
            ("Other", "revenue participation note with a 1.5x repayment cap", "rp", "debt")):
        verify("hybrids", tag, label, "mixed", expected, base)

    # Regression: a nearby negation of interest must not negate a separate cap.
    for label in ("SAFE, no interest, with a valuation cap", "SAFE, pre-money cap $500000",
                  "SAFE with non-interest-bearing feature and a $5000000 valuation cap",
                  "SAFE, 20% discount and $2,000,000 post-money valuation cap"):
        verify("valuation", "Other", label, "safe", "v")
    for label in ("Revenue share with a repayment cap", "Revenue share, 1.5x cap",
                  "Revenue share capped at $2000", "Revenue share until 1.2 times the investment",
                  "Revenue participation, payments shall not exceed 150% of initial principal",
                  "Investors receive 3% of revenues until paid 1.5x"):
        verify("payout", "Other", label, "revenue_share", "rp")
    for label in ("A valuation cap", "a $2M valuation cap and a discount"):
        verify("separate_caps", "Other", "Revenue share; " + label, "revenue_share", "rv")

    for label in ("No revenue sharing or royalties", "not a royalty or revenue share",
                  "royalty-free license", "Revenue sharing is not offered",
                  "Revenue share: 0%", "No payment cap", "no valuation cap",
                  "Investor holds 5% ownership", "Annual revenue 2 million",
                  "Investor owns 3% voting rights", "Revenue grew by 50%",
                  "Profit participation after the company earns revenue",
                  "The business receives 5% of gross revenue from outside sales",
                  "Future company revenue is uncertain", "Film production units",
                  "A vendor receives 2% of gross sales", "0.0% of revenue paid to investors",
                  "The issuer pays a vendor 3% of revenue", "Fixed payments regardless of revenue share",
                  "Royalty cap: none", "Revenue-sharing rights excluded"):
        verify("negatives", "Other", label, "other")
    for label in ("Interest accrues at 6% annually", "Accrued interest paid from operating revenue",
                  "Interest rate capped at 10%", "Interest on 5% of principal plus accrued interest",
                  "Interest is capped at 1.5x and principal paid from future revenues",
                  "No royalty payments. Interest linked to maturity",
                  "Repayment after the issuer reaches 10% revenue growth"):
        verify("interest", "Debt", label, "debt")
    for label in ("Uncapped SAFE", "SAFE without a valuation cap", "SAFE with discount of 15%"):
        verify("no_cap", "Other", label, "safe")
    for malformed in (False, 123, [], {}, "x"*2049, "Revenue share\x00loan"):
        verify("invalid", "Other", malformed, "unknown")
    for tag in (None, "", 99, "unexpected", True, b"Other"):
        verify("invalid", tag, "Revenue share", "unknown")
    return totals
