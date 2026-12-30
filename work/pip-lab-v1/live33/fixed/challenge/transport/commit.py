"""Offline counterexamples for admission at the last send boundary. No networking."""
from dataclasses import dataclass, replace

NS = 10**9
ORDER = 'ABBA'+'BAAB'+'ABBA'


@dataclass(frozen=True)
class Token:
    pos: int = 1
    slot: int = 1
    ordinal: int = 1
    pool: int = 1
    mode: str = 'order'
    size: int = 500_000
    leg: str = 'entry'
    reserved: bool = True
    disarmed: bool = True
    current: bool = True
    stopped: bool = False
    scope_ok: bool = True
    cycle_ns: int = 0
    queued_ns: int = 0
    entry_ns: int = 0
    sent_ns: int = 0
    since_prior_us: int = 2_100_000
    since_prior_ns: int = 2_100_000_000


def admit(t, expected, already_used, run_stopped):
    if (run_stopped is not False or already_used is not False or t.current is not True or
            t.disarmed is not True or t.stopped is not False or t.scope_ok is not True
            or t.reserved is not True):
        return False
    if not all(type(getattr(t,k)) is int for k in ('pos','slot','ordinal','pool','size',
            'cycle_ns','queued_ns','entry_ns','sent_ns','since_prior_us','since_prior_ns')):
        return False
    if not (1 <= t.pos <= 12 and 1 <= t.slot <= 3 and 0 < t.size < 2**64
            and (t.pos,t.slot,t.ordinal,t.pool,t.leg,t.size) == expected):
        return False
    if t.mode != ('order' if ORDER[t.pos-1]=='A' else 'build'):
        return False
    if not (t.since_prior_us >= 2_100_000 and t.since_prior_ns >= 2_100_000_000 and
            0 <= t.cycle_ns <= t.queued_ns <= t.sent_ns < min(t.cycle_ns + 30*NS,t.queued_ns + 20*NS)):
        return False
    if t.leg == 'entry':
        return 500_000 <= t.size <= 1_000_000 and t.size%10_000 == 0
    return t.leg == 'sale' and t.queued_ns <= t.entry_ns <= t.sent_ns <= t.entry_ns + 12*NS


def verify():
    entry = (1,1,1,1,'entry',500000)
    sale = (1,1,1,1,'sale',9926)
    new = Token()
    cases = 0
    for i in range(1,13):
        for method in ('order','build'):
            assigned = i in (1,4,6,7,9,12)
            allowed = admit(replace(new,pos=i,mode=method),(i,*entry[1:]),False,False)
            assert allowed is (assigned if method=='order' else not assigned)
            cases += 1
    # Two siblings both pass a preliminary check. A denial between them closes the second.
    assert admit(new,entry,False,False)
    assert not admit(new,entry,False,True)
    assert not admit(new,entry,True,False)
    for invalid in (dict(current=False),dict(stopped=True),dict(disarmed=1),dict(reserved=False),
                    dict(scope_ok=False),dict(size=510000),dict(pool=2),dict(ordinal=True),dict(slot=2),
                    dict(pos=4),dict(since_prior_us=2_099_999),dict(since_prior_ns=2_099_999_999),
                    dict(sent_ns=20*NS),dict(queued_ns=15*NS,sent_ns=30*NS)):
        assert not admit(replace(new,**invalid),entry,False,False)
        cases += 1
    reverse = replace(new,leg='sale',size=9926,sent_ns=12*NS)
    assert admit(reverse,sale,False,False)
    assert not admit(replace(reverse,size=9927),sale,False,False)
    assert not admit(replace(reverse,sent_ns=12*NS+1),sale,False,False)
    assert not admit(reverse,sale,True,False)
    return dict(precommit_checks=cases,blocked_after_sibling_denial=True,blocked_used_leg=True,
                exact_reverse_required=True,one_ns_after_pair_deadline_refused=True)
