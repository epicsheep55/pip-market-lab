"""Add a diagnostic to an anonymous PIP-355 row. Never issue or change decisions."""


def classify(row):
    """Return (comparison evidence, diagnostic reason). No field is written back."""
    if type(row) is not dict or type(row.get("quote")) is not bool:
        return "unpriced", "missing_quality"
    status, recorded, inferred = (row.get(k) for k in
                                  ("quote_reason", "macro_reason", "inferred"))
    amount, back, principal = (row.get(k) for k in ("amount", "back", "principal"))
    if row["quote"]:
        if (status != "verified" or inferred == "route_impact"
                or type(principal) is not int or type(amount) is not int
                or not 0 < amount == principal < 2**64 or type(back) is not int
                or not 0 < back < 2**64):
            return "unpriced", "inconsistent_projection"
        if recorded == inferred == "cost":
            return "priced", "cost_rejection"
        return "priced", "status_only"
    if amount is not None or back is not None:
        return "unpriced", "inconsistent_projection"
    if status == "verified":
        if recorded == inferred == "route_impact":
            return "unpriced", "later_impact_rejection"
        return "unpriced", "unresolved_verified_status"
    if status == "impact":
        kind = row.get("impact_kind")
        if kind == "above":
            return "unpriced", "impact_and_route" if row.get("route_also") is True else "impact_rejection"
        if kind in ("missing", "invalid"):
            return "unpriced", kind + "_impact"
        return "unpriced", "unresolved_impact"
    if status == "unsupported":
        return "unpriced", "unsupported"
    if status in ("bridge", "extra_asset"):
        return "unpriced", status + "_rejection"
    if status in ("no_sale", "safety"):
        return "unpriced", "missing_recent_sale" if status == "no_sale" else "safety_rejection"
    if status in (None, "", "missing", "unavailable", "no_quote"):
        return "unpriced", "missing_quote_evidence"
    if status == "other" and inferred == "route_missing":
        return "unpriced", "missing_status_inferred"
    return "unpriced", "unresolved_status"


def examples():
    """Invented, projected evidence. Do not copy any production row."""
    base = dict(quote=False, amount=None, back=None, principal=600000)
    yield "missing", dict(base, quote_reason="missing")
    yield "unsupported", dict(base, quote_reason="unsupported")
    yield "held", dict(base, quote_reason="verified", macro_reason="route_impact",
                       inferred="route_impact")
    yield "unresolved", dict(base, quote_reason="verified", macro_reason="route_impact",
                             inferred="route_other")
    yield "priced", dict(base, quote=True, amount=600000, back=550000,
                         quote_reason="verified", macro_reason="cost", inferred="cost")


if __name__ == "__main__":
    for name, row in examples():
        print(name, *classify(row))
