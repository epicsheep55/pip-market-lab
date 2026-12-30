"""A watch-only diagnostic can include an explicit Macro Chief veto."""

AGENTS = frozenset(
    "WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST "
    "LIQUIDITY_WARDEN TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC "
    "EXIT_MANAGER MACRO_CHIEF".split()
)


def check(x):
    if (type(x) is not dict or x.get("reference_only") is not True
            or x.get("entered") is not False or x.get("approved") is not False
            or type(x.get("event")) is not str or x["event"] != "skip"
            or type(x.get("roster")) is not str or x["roster"] != "flip12-v1"):
        return ("diagnostic_status",)
    votes = x.get("votes")
    if type(votes) is not list or len(votes) != 12:
        return ("diagnostic_ballot",)
    ballot = {}
    for row in votes:
        if (type(row) is not dict or row.keys() != {"agent", "vote"}
                or type(row["agent"]) is not str or type(row["vote"]) is not str
                or row["vote"] not in ("YES", "NO")):
            return ("diagnostic_ballot",)
        ballot[row["agent"]] = row["vote"]
    if ballot.keys() != AGENTS:
        return ("diagnostic_roster",)
    expected = [a for a in ("RUG_GUARD", "MACRO_CHIEF") if ballot[a] == "NO"]
    vetoes = x.get("vetoes")
    if type(vetoes) is not list or vetoes != expected:
        return ("diagnostic_vetoes",)
    errors = []
    if any(ballot[a] != "NO" for a in ("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER")):
        errors.append("diagnostic_declines")
    if ballot["MIGRATION"] != "YES":
        errors.append("diagnostic_migration")
    if ballot["RUG_GUARD"] != "YES":
        errors.append("diagnostic_rug")
    return tuple(errors)
