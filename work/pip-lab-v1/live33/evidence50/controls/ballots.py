"""Bound the ballot claims to closed research. No voter, scanner or policy execution."""
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "progress50/evidence/round35/Review.md": "cc3c848603636ad42b8d4c0e3cf9631025b833dc3e4d4e753cb2ec9b992f7dc4",
    "progress50/evidence/round47/Review.md": "c7a17516e66be92205154069b1e90965fd2e8c4b2ec627900ccb860cfdbf7381",
    "progress50/execution/round59/Review.md": "c2bce55cd62420566ae3f4196fd3108c13bd4e02aac83fe6fbbfd8504686f691",
    "progress50/ops/Sixteenth.md": "dacc97a58a51fc79f0788b2968ec54b910e5b7bab4953d4b4725785da2a95e26",
}


def proof():
    checks = 0

    def check(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    docs = {}
    for name, digest in SOURCES.items():
        raw = (ROOT / name).read_bytes()
        check(sha256(raw).hexdigest() == digest, name)
        docs[name] = raw.decode("utf-8")
    review, example, execution, operator = docs.values()
    market, heading, entry = review.partition("## What a funded-size paper test would require")
    check(bool(heading), "funded scope")
    check("Migration, Rug Guard and Macro Chief YES, and no veto" in market, "discovery roles")
    check("fresh ballots including 10 of 12 votes and both risk approvals, no veto" in entry,
          "paper entry requirement")
    check("A 50¢ exercise could reach 4 of 4 without establishing a paper buyer." in entry,
          "separate reference and funded examples")
    check("Only three of twelve votes are YES. The ten-vote entry requirement remains unmet."
          in example, "synthetic discovery counterexample")
    check("requires ten of twelve, both vetoes clear and no faults." in execution, "ordinary tally")
    check("also requires eight specific roles, including Migration, Liquidity, Sniper, Position, Exit, Holder stability and both vetoes."
          in execution, "strength role coverage")
    check("| Whale and Migration | Pass | Hold |" in execution, "ordinary pass is insufficient")
    check("| Migration and Macro | Hold | Hold |" in execution, "veto still applies")
    check("Separate history, issuer and context checks still apply." in execution, "further conditions")
    check("at least ten YES votes including all eight mandatory roles." in operator,
          "threshold is a minimum")
    return {
        "checks": checks,
        "decision": "Market identification requires no ballot. The first qualifying discovery requires Migration, Rug Guard and Macro Chief YES and no veto. Funded paper entry separately requires at least 10 of 12 fresh YES votes including both risk approvals.",
        "disproof": "A fictional discovery passed with three YES votes. In the archived strength example ten YES with Whale and Migration missing passed the ordinary tally but failed the strength gate.",
        "next_test": "Check the same funded signal for fault-free votes, all roles required by its frozen policy and separate eligibility evidence. A total alone cannot prove those conditions.",
        "claims": {
            "ordinary_min_yes": 10,
            "ballots": 12,
            "risk_yes": ["Rug Guard", "Macro Chief"],
            "additional_strength_yes": ["Migration", "Liquidity", "Sniper", "Position", "Exit", "Holder stability"],
            "scope": "The archived strength policy requires all eight roles. Further history, issuer and context checks depend on the applicable policy. The archived record cannot certify a current profile or an actual purchase.",
        },
    }
