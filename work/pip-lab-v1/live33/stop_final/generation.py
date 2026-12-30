"""Synthetic linked-generation checks for switch2 f2b454f8."""
from dataclasses import dataclass, replace

@dataclass(frozen=True)
class Scan:
    process: tuple = ("G","R",1,2,3)
    cycle: int = 8
    at: int = 101
    linked: bool = True
    recent: bool = True
    late_stop: bool = False
    late_exit: bool = False

def compare(first, second, strict=False):
    observed = None
    for s in (first,second):
        key = s.process + ((s.cycle,s.at) if strict else ())
        if observed is not None and key != observed:
            return False
        if not s.linked:
            continue
        if observed is None:
            if s.cycle != 8:
                return False
            observed = key
        if s.recent:
            return not s.late_stop and not (strict and s.late_exit)
    return False

def run():
    clean = Scan()
    delay = replace(clean,recent=False)
    for strict in (False,True):
        assert compare(clean,clean,strict) and compare(delay,clean,strict)
        assert not compare(replace(clean,linked=False),replace(clean,cycle=9),strict)
        assert not compare(delay,replace(clean,late_stop=True),strict)
        for i in range(5):
            ids = list(clean.process)
            ids[i] = "different" if i < 2 else 99
            assert not compare(delay,replace(clean,process=tuple(ids)),strict)
    for changed in (replace(clean,cycle=9,at=120),replace(clean,at=102),replace(clean,late_exit=True)):
        assert compare(delay,changed)
        assert not compare(delay,changed,True)
    return dict(mismatches_refused=5,late_stop_refused=True,unlinked_earlier_scan_not_accepted=True,
                clean_or_delayed_pass=2,later_cycle_allowed=True,changed_publication_allowed=True,
                late_exit_after_poll_unobserved=True)
