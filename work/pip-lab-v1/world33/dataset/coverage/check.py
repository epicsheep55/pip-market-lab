"""Synthetic issue labels only. Tests accept the lead's injected classifier."""


def check(classify=None):
    if classify is None:
        from pathlib import Path
        from runpy import run_path
        classify = run_path(str(Path(__file__).with_name("kind.py")))["classify"]

    totals = {}

    def expect(group, name, flag, result):
        observed = classify(name, flag)
        if type(observed) is not tuple or observed != result or not all(type(s) is str for s in observed):
            raise ValueError("synthetic " + group + " case " + str(totals.get(group, 0)+1))
        totals[group] = totals.get(group, 0) + 1

    labels = (
        ("N", "Class A Common Stock", "common", "common"),
        ("N", "Class B Non-Voting Common Shares", "common", "common"),
        ("N", "Ordinary Shares, par value 0.01", "common", "ordinary"),
        ("N", "Series C preferred shares", "preferred", "preferred"),
        ("N", "Convertible Preference Shares", "preferred", "preferred"),
        ("N", "Depositary Shares each representing 1/1000 of preferred stock", "preferred", "depositary_preferred"),
        ("N", "American Depositary Shares representing Class A ordinary shares", "adr", "adr"),
        ("N", "American Depository Receipts", "adr", "adr"),
        ("N", "ADR representing preferred stock", "adr", "adr_preferred"),
        ("N", "Depositary Shares", "other", "depositary"),
        ("N", "Senior unsecured notes due 2034", "other", "debt"),
        ("N", "Class A warrants at $11.50", "other", "warrant"),
        ("N", "Subscription Rights", "other", "right"),
        ("N", "Rights that convert to common shares", "other", "right"),
        ("N", "Junior Subordinated Notes, Series due 2058", "other", "debt"),
        ("N", "ADSs", "adr", "adr"),
        ("N", "Class C-1 ADS (ADW)", "unknown", "unresolved"),
        ("N", "Preferred Class B Series 4", "preferred", "preferred"),
        ("N", "Class A Shares representing limited partner interests", "other", "partnership"),
        ("N", "Class A Common Shares and Class B Voting Shares", "unknown", "unresolved"),
        ("N", "Common Stock When-Issued", "unknown", "unresolved"),
        ("N", "Common Units representing limited partner interests", "other", "unit"),
        ("N", "Units each consisting of one ordinary share and one right", "other", "unit"),
        ("N", "Exchange Traded Notes", "other", "etn"),
        ("Y", "Commodity ETN due 2037", "other", "etn"),
        ("Y", "Exchange-Traded Product", "other", "etp"),
        ("Y", "Physical gold trust", "other", "etp"),
        ("Y", "Preferred Stock ETF", "fund", "etf"),
        ("Y", "Aggregate Bond Fund", "fund", "etf"),
        ("Y", "Income ETNs due 2037", "other", "etn"),
        ("Y", "REIT Index Exchange-Traded Fund", "fund", "etf"),
        ("Y", "Equity Index Series A", "fund", "etf"),
        ("N", "Closed-End Fund", "fund", "fund"),
        ("N", "Class A", "unknown", "unresolved"),
        ("N", "Shares of Beneficial Interest", "unknown", "unresolved"),
        ("N", "ETF", "unknown", "conflict"),
        ("Y", "Ordinary Shares", "unknown", "conflict"),
        ("Y", "Warrants to buy Common Shares", "unknown", "conflict"),
        ("N", "Common Stock and Preferred Stock", "unknown", "conflict"),
    )
    for flag, label, kind, subtype in labels:
        for form in (label, label.upper(), label.lower()):
            expect("descriptors", "Fictional Company - " + form, flag, (kind, subtype))

    for issuer, kind, subtype in (
            ("Example Realty REIT", "reit", "reit"),
            ("Example Property Trust", "unknown", "unresolved"),
            ("Example Realty Trust", "unknown", "unresolved"),
            ("Example Real Estate Investment Trust", "reit", "reit"),
            ("Example Real Estate Services Inc", "common", "common"),
            ("Example Common Rights Management", "common", "common"),
            ("Example Growth Fund", "fund", "fund"),
            ("Example Investment Funding", "common", "common")):
        expect("issuer", issuer + " – Common Stock", "N", (kind, subtype))
        expect("issuer", issuer + " – Series B Preferred Stock", "N", ("preferred", "preferred"))

    # Prior failed rule matched the inner share class in both of these.
    expect("regression", "Fictional Common Stock Warrant exp. 2028", "N", ("other", "warrant"))
    expect("regression", "Fictional Debt Securities convertible into Common Stock", "N", ("other", "debt"))
    for wrapper, subtype in (("Units consisting of", "unit"), ("Warrants to acquire", "warrant"),
                             ("Rights to purchase", "right")):
        for underlying in ("ordinary shares", "common stock", "preferred stock", "ADRs",
                           "REIT shares", "units", "an ETF"):
            expect("wrapper", "Fictional " + wrapper + " " + underlying, "N", ("other", subtype))

    class Untrusted(str):
        pass

    for bad in (None, False, 10, b"Shares", [], {}, "", "   ", "N/A", "123", "unknown",
                "Test Issue", "File Creation Time", "A" * 513, "Issuer|Common Stock",
                "Issuer\nCommon Stock", "Issuer\x00Common Stock", "Issuer\u202e Common Stock",
                "=Common Stock", "Issuer Сommon Stock", Untrusted("Common Stock")):
        for flag in ("N", "Y"):
            expect("invalid_names", bad, flag, ("unknown", "invalid"))
    for flag in (True, False, 0, 1, None, b"N", "y", "n", " N", "N ", "", {}, Untrusted("Y")):
        expect("invalid_flags", "Fictional Common Stock", flag, ("unknown", "invalid"))
    return totals
