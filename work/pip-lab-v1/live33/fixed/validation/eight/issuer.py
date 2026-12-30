"""Read adverse facts from an already-audited, in-memory public report only."""


def report_warnings(c, report, now, *, history, warning):
    """Inject data.evidence._history and agents.strength.warning.

    None withholds the row. Carry hold before normalizing any text and give
    rug/sold to the existing per-mint warning bucket. All history stays unknown.
    The caller still checks audit provenance, eligibility and signer exclusions.
    """
    try:
        if (type(report) is not dict or type(c.creator) is not str or not c.creator.strip()
                or type(c.mint) is not str or not c.mint.strip() or c.creator == c.mint
                or report.get("mint") != c.mint or report.get("creator") != c.creator
                or type(c.audit_at) not in (int,float) or type(now) not in (int,float)
                or not 0 < c.audit_at <= now < 253402300800 or now-c.audit_at > 600):
            return None
        flags = history({}, report, c.creator, c.mint, now)
        prior = warning(c)
        if (type(prior) is not bool or type(flags) is not dict
                or set(flags) - {"dev_rugs", "dev_dumps"}
                or any(type(n) is not int or n < 0 for n in flags.values())):
            return None
        rug = report.get("rugged") is True or flags.get("dev_rugs", 0) > 0
        sold = report.get("dumped") is True or flags.get("dev_dumps", 0) > 0
        ambiguous = any(k in report and type(report[k]) is not bool for k in ("rugged","dumped"))
        return dict(rug=rug, sold=sold, hold=prior or rug or sold or ambiguous)
    except Exception:
        return None
