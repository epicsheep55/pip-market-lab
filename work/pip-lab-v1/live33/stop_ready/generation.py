"""Invented observations for switch.py 0e5b6b37 lines 113–173. No OS calls."""
from dataclasses import dataclass, replace

@dataclass(frozen=True)
class Scan:
    cycle: int = 8
    run: str = "A"
    worker: int = 3
    guardian: str = "G"
    supervisor: int = 27
    published: int = 22
    linked: bool = True
    child_alive: bool = True
    stopped: bool = False
    disconnected: bool = True
    inactive: bool = True
    twelve: bool = True

def read_pair(first, last, *, pin=False, late_stop=False, child_exited=False):
    # Scalar fixture fixes unrelated checks including account, freshness and all six locks.
    # linked models successful main.started matching live guardian and worker observations.
    def identity(s):
        return (s.cycle, s.run, s.worker, s.guardian, s.supervisor, s.published)
    seen = None
    for s in (first,last):
        if s.stopped or not s.child_alive:
            return "hold"
        if seen is None:
            if s.cycle != 8:
                return "hold"
            seen = identity(s)
        if pin and seen != identity(s):
            return "hold"
        if s.linked and s.disconnected and s.inactive and s.twelve:
            if pin and (late_stop or child_exited):
                return "hold"
            return "ready"
    return "hold"

def run():
    good = Scan()
    delayed = replace(good, linked=False)
    faults = dict(run=dict(run="B",worker=5), guardian=dict(guardian="H",supervisor=6,run="C",worker=5,cycle=9),
                  cycle=dict(cycle=9), worker=dict(worker=5), published=dict(published=23))
    for name,delta in faults.items():
        later = replace(good, **delta)
        assert read_pair(delayed,later) == "ready", name
        assert read_pair(delayed,later,pin=True) == "hold", name
    for fault in ("late_stop","child_exited"):
        assert read_pair(delayed,good,**{fault:True}) == "ready"
        assert read_pair(delayed,good,pin=True,**{fault:True}) == "hold"
    for pin in (False,True):
        assert read_pair(good,good,pin=pin) == "ready"
        assert read_pair(delayed,good,pin=pin) == "ready"
        for delta in (dict(stopped=True),dict(child_alive=False),dict(disconnected=False),
                      dict(inactive=False),dict(twelve=False)):
            assert read_pair(delayed,replace(good,**delta),pin=pin) == "hold"
    return {"clean_or_delayed_reconciled":2, "early_holds":5,
            "divergent_pairs_accepted_before_pin":len(faults),
            "late_changes_before_ready_record":2, "failures_rejected_under_pin":len(faults)+2}
