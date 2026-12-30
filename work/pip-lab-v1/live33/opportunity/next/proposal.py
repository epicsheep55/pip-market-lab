"""Build and check the proposed change in memory only. No application imports."""
from pathlib import Path
from difflib import unified_diff
from hashlib import sha256

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
STAGE = LAB / 'live33' / 'operator' / 'staged'
SOURCE = LAB.parents[1] / 'outputs' / 'crypto_consensus'
REL = 'data/review_memory.py'
BEFORE = '''        reason = _reason(r, e, votes)
        if not reason:
            return
'''
GUARD = '''        # A report timeout is not another observation of a weak market.
        # Keep the prior hint and its original expiry. Never change the
        # ballot, safety veto or a stronger rejection.
        if (reason == "three missing signals" and votes["RUG_GUARD"] == "NO"
                and isinstance(r.get("vetoes"), (list, tuple))
                and tuple(r["vetoes"]) == tuple(a for a in ("RUG_GUARD", "MACRO_CHIEF")
                                                 if votes[a] == "NO")
                and isinstance(e.get("notes"), (list, tuple))
                and all(type(s) is str for s in e["notes"])
                and [s for s in e["notes"] if s.startswith("RugCheck:")] in (
                    ["RugCheck: ConnectTimeout"], ["RugCheck: ReadTimeout"], ["RugCheck: TimeoutError"])
                and all(k in e and e[k] is None for k in ("audit_at", "contract_safe",
                        "mint_disabled", "freeze_disabled", "largest_pct", "top10_pct", "lp_locked_pct"))
                and (e.get("migration_verified", False) is None or e.get("migration_verified") is True)
                and all(k in e and (e[k] is None or (type(e[k]) is int and e[k] == 0))
                        for k in ("dev_rugs", "dev_dumps"))
                and all(type(e.get(k)) is str and 0 < len(e[k]) <= 64 and e[k] == e[k].strip()
                        for k in ("dex_id", "quote_mint"))
                and (prior is None or (prior.venue, prior.quote_mint) == (e["dex_id"], e["quote_mint"]))):
            if prior is not None:
                history[key] = prior
            return
'''


def proposal(text):
    if text.count(BEFORE) != 1 or GUARD in text:
        raise ValueError('Review source no longer matches the narrow insertion point')
    candidate = text.replace(BEFORE, BEFORE + GUARD)
    compile(candidate, REL, 'exec')
    assert candidate.replace(GUARD, '') == text
    return candidate


def patch(text):
    return ''.join(unified_diff(text.splitlines(True), proposal(text).splitlines(True),
                                fromfile='a/'+REL, tofile='b/'+REL, n=4))


def check():
    original = (HERE / 'baseline' / REL).read_text(encoding='utf-8')
    candidate = (HERE / 'candidate' / REL).read_text(encoding='utf-8')
    assert proposal(original) == candidate
    assert patch(original) == (HERE / 'Proposal.patch').read_text(encoding='utf-8')
    for root in (SOURCE, STAGE):
        assert (root / REL).read_text(encoding='utf-8') in (original, candidate)
    return dict(original_sha256=sha256(original.encode()).hexdigest(),
                proposed_sha256=sha256(candidate.encode()).hexdigest())


if __name__ == '__main__':
    print(check())
