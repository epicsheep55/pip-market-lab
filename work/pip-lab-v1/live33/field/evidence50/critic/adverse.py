"""Separate a preliminary review from an approved entry. Fictional witnesses only."""
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
SOURCES = {
    "live33/operator/observe.py": "acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d",
    "live33/evidence50/Result.json": "b2823e3ba95e5dbb01ebd6644c5b7a368955ea7cc0138dc04eab5758c022cbc6",
}
ROLES = ("MIGRATION", "RUG_GUARD", "MACRO_CHIEF")


def sample(yes):
    # Anonymous ballots. All other ballots are negative. The illustrative
    # quote is a reference at another size. No approved or entered order.
    votes = {name: name in yes for name in (*ROLES, *(f"fiction-{i}" for i in range(9)))}
    return dict(votes=votes, vetoes=[r for r in ROLES[1:] if not votes[r]], faults=[],
                venue="pumpswap", asset="fiction-a", pool="fiction-b",
                market_age=(10, 11), migration_age=(12, 13), matched=True,
                approved=False, entered=False, amount=820000)


def project(rows):
    counts = {k: 0 for k in (*ROLES, "approved", "entered", "risk_yes", "preliminary", "pair_50")}
    for row in rows:
        votes = row["votes"]
        counts["approved"] += int(row["approved"])
        counts["entered"] += int(row["entered"])
        if not row["matched"]:
            continue
        counts["pair_50"] += int(row["amount"] == 500000)
        for role in ROLES:
            counts[role] += int(votes[role])
        risk = (len(votes) == 12 and not row["vetoes"] and not row["faults"]
                and votes["RUG_GUARD"] and votes["MACRO_CHIEF"])
        if risk:
            counts["risk_yes"] += 1
            if (votes["MIGRATION"] and row["venue"] == "pumpswap" and row["asset"] != row["pool"]
                    and all(0 <= x <= 90 for x in row["market_age"] + row["migration_age"])):
                counts["preliminary"] += 1
    return counts


def proof():
    for name, expected in SOURCES.items():
        raw = (LAB / name).read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError("Definition changed")
        if name.endswith("Result.json"):
            prior = json.loads(raw)
    if prior["score"][0] != [1, 4] or "original market before the pair" not in prior["ordering"][1]:
        raise ValueError("Check original review requirements")
    together = project([sample(ROLES)])
    if (together["risk_yes"], together["preliminary"], together["approved"],
            together["entered"], together["pair_50"]) != (1, 1, 0, 0, 0):
        raise AssertionError("Lost counterexample to automatic rejection")
    split = [dict(sample([role]), asset=f"fiction-{i}", pool=f"pool-{i}")
             for i, role in enumerate(ROLES)]
    apart = project(split)
    if any(apart[r] != 1 for r in ROLES) or apart["risk_yes"] or apart["preliminary"]:
        raise AssertionError("Votes cannot be pooled between rows")
    if project(split[::-1]) != apart or split[0]["votes"] == split[-1]["votes"]:
        raise AssertionError("Aggregate must not identify ballot order")
    return dict(checks=3, synthetic=True, joined=together, separate=apart,
                decision="Zero approved entries alone does not rule out a preliminary market review.",
                disproof="All three named votes can agree on one row with zero entries, or be positive on separate rows without any risk agreement.",
                limit="A preliminary count does not prove independent review, first eligible order or a matched 50-cent pair.",
                official_credit=0, verified_trades=0, live_authority=False)
