"""Check only whether a watch-only ballot supports the public target screen."""

ROSTER = frozenset((
    "WHALE_TRACKER", "DEV_WATCHER", "RUG_GUARD", "X_SENTIMENT",
    "VOLUME_ANALYST", "LIQUIDITY_WARDEN", "TG_SCANNER", "MIGRATION",
    "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF",
))
RISK = ("RUG_GUARD", "MACRO_CHIEF")
DECLINES = frozenset(("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"))


def check(x):
    if type(x) is not dict:
        return ("reference_record",)
    errors = []
    if (x.get("reference_only") is not True or x.get("entered") is not False
            or x.get("approved") is not False or type(x.get("event")) is not str
            or x["event"] != "skip" or type(x.get("roster")) is not str
            or x["roster"] != "flip12-v1"):
        errors.append("reference_status")
    votes = x.get("votes")
    if type(votes) is not list or len(votes) != len(ROSTER):
        return (*errors, "reference_ballots")
    yes, seen = set(), set()
    for row in votes:
        if (type(row) is not dict or row.keys() != {"agent", "vote"}
                or type(row["agent"]) is not str or row["agent"] not in ROSTER
                or row["agent"] in seen or type(row["vote"]) is not str
                or row["vote"] not in ("YES", "NO")):
            return (*errors, "reference_ballots")
        seen.add(row["agent"])
        if row["vote"] == "YES":
            yes.add(row["agent"])
    if yes & DECLINES:
        errors.append("reference_declines")
    missing = [risk for risk in RISK if risk not in yes]
    vetoes = x.get("vetoes")
    if type(vetoes) is not list or vetoes != missing:
        errors.append("reference_vetoes")
    if missing:
        errors.append("reference_risk")
    if "MIGRATION" not in yes:
        errors.append("reference_migration_vote")
    return tuple(errors)
