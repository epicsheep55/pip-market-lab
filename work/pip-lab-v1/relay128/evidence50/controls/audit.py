"""PIP-436. Attribution boundaries for 440 and 446, using closed summaries only."""
from hashlib import sha256
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3] / "progress50"
SOURCES = {
    "ideas/round47/Review.md": "e88ef621ca7d195bd1f51957ec5d086364c8414a1e86664157eef9f59063f3f2",
    "ideas/round59/Review.md": "ca9c95bf69378026644524e36dc5c383c8f01d86d72d68040bfb77cc11520fd3",
    "ideas/round61/Review.md": "12863e46b37d6a9ca748ab3b6522f5d0b4c38f5b656d88c7853e030bfaad0b85",
    "ops/Seventeenth.md": "cc632020e22d5f3ea8944052bc80b613de329753e6f2178e3aedefff349f5e0d",
}


def _scope(changes, *, frozen=True, timing_evidence=0, duration_evidence=1,
           matched=True, complete=True):
    """Classify claims only. Stages 0, 1 and 2 mean decision, entry and later."""
    if not frozen or timing_evidence > 0 or duration_evidence > 1 or not matched or not complete:
        return None
    if changes == {"duration"}:
        return "440"
    if changes == {"timing"}:
        return "446"
    return None


def proof():
    checks = 0

    def check(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    summaries = {}
    for name, digest in SOURCES.items():
        raw = (ROOT / name).read_bytes()
        check(sha256(raw).hexdigest() == digest, name)
        summaries[name] = raw.decode("utf-8")
    day, three, two, review = summaries.values()
    check("Each simulated buy waited one hour" in day, "entry lag")
    check("All three used identical weak-hour nominations" in two, "same appointments")
    check("Every change in funded dates came from a position already being held." in two,
          "two-day occupancy")
    check("Every changed purchase arose because a position was already held" in three,
          "three-day occupancy")
    check("Activity on old data adds zero verified forward trades." in review, "scope")

    # Reconcile counts in the two independent descriptions of the earlier comparisons.
    sales = {(venue, int(days)): int(n) for venue, days, n in re.findall(
        r"^\| (KuCoin|Binance) \| ([123]) days? \| (\d+) \|", review, re.M)}
    check(len(sales) == 6, "base-fee long histories")
    shared = re.search(r"Each feed shared (\d+) original purchases", three)
    check(shared is not None, "shared three-day purchases")
    witness = {}
    for venue in ("KuCoin", "Binance"):
        a = re.search(venue + r" shared (\d+)(?: of its original purchases with the midpoint)?, skipped (\d+) and added (\d+)", two)
        b = re.search(venue + r" changed \d+ exits, skipped (\d+)(?: prior purchases)? and added (\d+)", three)
        check(a is not None and b is not None, venue + " coverage")
        witness[venue] = {}
        for days, values in ((2, a.groups()), (3, (shared[1], *b.groups()))):
            common, omitted, added = map(int, values)
            check(common + omitted == sales[venue, 1], "original purchase count")
            check(common + added == sales[venue, days], "longer hold purchase count")
            check(omitted > 0 and added > 0, "appointment displacement")
            witness[venue][str(days * 24)] = dict(shared=common, skipped=omitted, added=added)

    # These are logical cases, not new simulations or changes to the score.
    check(_scope(set()) is None, "no treatment")
    check(_scope({"timing", "duration"}) is None, "joint change cannot isolate either")
    for variable, owner in (("duration", "440"), ("timing", "446")):
        change = {variable}
        check(_scope(change) == owner, "single attribution")
        check(_scope(change, duration_evidence=0) == owner, "earlier commitment")
        check(_scope(change, timing_evidence=1) is None, "entry lookahead")
        check(_scope(change, duration_evidence=2) is None, "post-entry lookahead")
        check(_scope(change, frozen=False) is None, "outcome-selected comparison")
        check(_scope(change, matched=False) is None, "unmatched conditions")
        check(_scope(change, complete=False) is None, "incomplete comparison")
        check(_scope(change | {"fees"}) is None, "changed cost assumption")

    return {
        "decision": "Keep 440 and 446 separate. Neither outcome is a prerequisite or substitute for the other.",
        "disproof": "Identical nominations and entry lag still produced skipped and added purchases when only holds changed. A different purchase calendar alone cannot identify buy timing.",
        "next_test": "Check each frozen comparison against its own reference for chronological inputs, one intended change and complete matched accounts before attributing a difference.",
        "checks": checks,
        "claims": {
            "precedence": "Freeze each comparison before evaluation. Use only facts available at each timing decision and commit the duration by entry. A shared reference must be fixed before use.",
            "440": "Changing only the holding rule can measure its overall effect including displaced buys. It cannot establish that the original buy timing helped.",
            "446": "Changing only the timing criterion with the same holding rule can challenge timing attribution for that reference. It cannot select or certify a holding rule.",
            "limits": "Compare like feeds, starts, charges and account rules. Retain refusals, stops and unsettled amounts. Neither a joint change nor a missing comparison isolates an effect.",
            "score": "These checks assess attribution only. All existing score thresholds stand. No fresh sales or permission follow.",
            "full_base_vs_24h_by_alternative_hours": witness,
        },
    }
