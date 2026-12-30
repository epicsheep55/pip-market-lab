"""PIP-460. Check the final prospective proposal, independent of superseded notes."""
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PROTOCOL = "live33/ideas/next/Protocol.md"
SOURCES = {PROTOCOL: "e6dcdb6b89008d7ab7db1f6a44290746a4b1055e2873cef6a25443335f86a8f5"}


def _reservation_test(hold, first_grid):
    # Separate challenge to the superseded early-reopening example at hour 18.
    # The common clock runs through the planned sale even after an early stop.
    through = 1 + hold
    return first_grid % 6 == 0 and first_grid - 6 <= through < first_grid


def proof():
    checks = 0

    def require(ok, what):
        nonlocal checks
        if not ok:
            raise ValueError(what)
        checks += 1

    data = (ROOT / PROTOCOL).read_bytes()
    require(sha256(data).hexdigest() == SOURCES[PROTOCOL], PROTOCOL)
    protocol = data.decode("utf-8")
    for phrase in (
        "The four alternative ledgers each start with $8. No transfers, pooling, borrowing or reinvestment of an unobserved sale.",
        "Apply 0 or 200 millionths of a dollar extra per side on **both** execution feeds.",
        "the smaller of 62¢ or 10% of that arm’s settled cash",
        "six-hour UTC grid labels D decide at D plus 30 minutes using only final records through D−1",
        "Require identical nonblank symbol and hours on both feeds, no active reservation, D+1+H strictly before the final cutoff, and successful sizing at D−1 close for all four arms.",
        "Reserve a slot through the scheduled sale hour D+1+H inclusive.",
        "Neither stops nor opening refusals shorten the reservation.",
        "Each arm sizes independently on its own D+1 opening under the precommitted cap.",
        "A valid opening refusal books zero on **that arm only**. Keep every other fill and debit.",
        "A missing record never becomes a refusal.",
        "Retain prior settlements, refusals, identified pending intents, debits and unclosed lots.",
        "Incomplete evidence gives no aggregate pass or survivor-only cash claim.",
        "One decision counts once even if all four arms close.",
        "No calendar date is eligible yet.",
    ):
        require(phrase in protocol, phrase)
    require(not _reservation_test(24, 18), "early reopening")
    require(1 + 24 == 25 and not _reservation_test(24, 24), "reserved through sale hour 25")
    require(_reservation_test(24, 30), "first possible label after hour 25")
    require(_reservation_test(72, 78), "first possible label after hour 73")
    return {
        "checks": checks,
        "funding_resolved": True,
        "decision": "Four separate hypothetical $8 balances share one reservation. A joint intent is fixed before any opening fill. Each arm finances its own lot.",
        "disproof": "Hour 18 cannot reopen a slot reserved from D=0 through hour 25 or 73. The earliest possible grid labels are 30 or 78. An opening refusal affects that arm only.",
        "missing_arm": "Retain the intent, known fills, debits and unresolved lots. Missing evidence cannot book a zero, release a debit or support an aggregate result.",
        "next_test": "Check the first joint intent and reservation against the published protocol, preserving each arm's separate admission and settlement evidence.",
        "limits": "The protocol resolves the design question. No implementation, current prices, unseen period, simultaneous execution or trade is verified.",
    }
