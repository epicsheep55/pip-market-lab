"""Check the three mandatory votes in an anonymized reference observation.

The operator verifies the full ballot separately. A pass here only establishes
unanimous agreement of these three roles and an explicit absence of a veto.
"""

ROLES = frozenset(("MIGRATION", "RUG_GUARD", "MACRO_CHIEF"))
CHOICES = frozenset(("YES", "NO", "ABSTAIN"))


def passes(row):
    """Return a boolean for a complete ballot. Reject malformed evidence."""
    if type(row) is not dict or type(row.get("veto")) is not bool:
        raise ValueError("Expected a record with an explicit boolean veto")
    votes = row.get("votes")
    if type(votes) is not list or len(votes) != len(ROLES):
        raise ValueError("Expected exactly three mandatory votes")

    seen = set()
    agreed = True
    for item in votes:
        if (type(item) is not dict or any(type(k) is not str for k in item)
                or item.keys() != {"agent", "vote"}):
            raise ValueError("Expected exactly agent and vote")
        agent, vote = item["agent"], item["vote"]
        if type(agent) is not str or agent not in ROLES or agent in seen:
            raise ValueError("Unknown or duplicate mandatory voter")
        if type(vote) is not str or vote not in CHOICES:
            raise ValueError("Unrecognized vote")
        seen.add(agent)
        if vote != "YES":
            agreed = False

    # Validate the entire ballot even after a veto or a negative vote.
    return agreed and not row["veto"]
