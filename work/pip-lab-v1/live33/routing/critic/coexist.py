"""PIP-465 negative controls. Integer milliseconds on a synthetic timeline only."""
from dataclasses import dataclass, replace
import json


GAP = 2_100
DISCOVERY = 300_000
QUOTE_DEADLINE = 20_000
# A hypothetical test cap only. No provider allowance is assumed.
EXAMPLE_INTERVAL = 300_000


@dataclass(frozen=True)
class Evidence:
    watch_only: bool = True
    fixed_public_reference: bool = True
    eligible: int | None = 0
    complete: bool = True
    snapshot_revision: int = 1
    current_revision: int = 1
    valid_until: int = 1_000
    shared_reservation: bool = False
    known_spare_quota: bool = False
    protected_real_work: bool = False
    continuous_clock: bool = True
    cooldown_until: int = 0
    ordinary_due: int = 0
    diagnostic_due: int = 0
    clients_in_flight: int = 0
    queued: int = 0
    discovery_due_now: bool = False


def decision(now, evidence):
    """Classify a hypothetical record only. No waits, clock reads, jobs or requests."""
    e = evidence
    if e.watch_only is not True or e.fixed_public_reference is not True:
        return "outside scope"
    if type(e.eligible) is not int or e.eligible != 0 or e.complete is not True:
        return "demand or unknown"
    if e.snapshot_revision != e.current_revision or now >= e.valid_until:
        return "stale evidence"
    if e.known_spare_quota is not True:
        return "quota unknown"
    if e.shared_reservation is not True or e.continuous_clock is not True:
        return "uncoordinated"
    if now < e.cooldown_until:
        return "host cooldown"
    if now < e.ordinary_due or e.clients_in_flight or e.queued or e.discovery_due_now:
        return "ordinary work"
    if now < e.diagnostic_due:
        return "duplicate"
    if e.protected_real_work is not True:
        return "later work at risk"
    return "hypothetical reserved slot"


def require(expression, reason):
    if not expression:
        raise ValueError(reason)


def check():
    basic = Evidence()
    require(decision(0, basic) == "quota unknown", "unknown allowance released a request")
    control = replace(basic, shared_reservation=True, known_spare_quota=True,
                      protected_real_work=True)
    positive = "hypothetical reserved slot"
    require(decision(0, control) == positive, "positive control missing")
    refusals = [
        ("outside scope", dict(watch_only=False)),
        ("outside scope", dict(fixed_public_reference=False)),
        ("demand or unknown", dict(eligible=1)),
        ("demand or unknown", dict(eligible=None)),
        ("demand or unknown", dict(eligible=False)),
        ("demand or unknown", dict(complete=False)),
        ("stale evidence", dict(current_revision=2)),
        ("stale evidence", dict(valid_until=0)),
        ("quota unknown", dict(known_spare_quota=False)),
        ("uncoordinated", dict(shared_reservation=False)),
        ("uncoordinated", dict(continuous_clock=False)),
        ("ordinary work", dict(clients_in_flight=1)),
        ("ordinary work", dict(queued=1)),
        ("ordinary work", dict(discovery_due_now=True)),
        ("ordinary work", dict(ordinary_due=GAP)),
        ("duplicate", dict(diagnostic_due=EXAMPLE_INTERVAL)),
        ("later work at risk", dict(protected_real_work=False)),
    ]
    for reason, change in refusals:
        require(decision(0, replace(control, **change)) == reason, change)

    # A 429 with 180 seconds remaining at t=0 remains binding despite a later
    # 10-second response at t=1s. The snapshot must be independently refreshed.
    pause = max(180_000, 1_000 + 10_000)
    recent = replace(control, cooldown_until=pause, valid_until=pause + 1)
    require(decision(pause - 1, recent) == "host cooldown", "shorter response erased host pause")
    require(decision(pause, recent) == positive, "boundary not released")
    require(decision(pause, replace(recent, valid_until=pause)) == "stale evidence",
            "old scan released after cooldown")

    # In different clients, both empty snapshots can pass a client-local gate at t=0.
    # A single atomic reservation would make the overlapping reader observe the first.
    def replay_claims(events):
        # Each entry is a proposed timestamp and the key under which its caller
        # would consult one indivisible reservation. This is an offline trace.
        until, result = {}, []
        for at, key in events:
            observed = replace(control, valid_until=at + 1, diagnostic_due=until.get(key, 0))
            verdict = decision(at, observed)
            if verdict == positive:
                until[key] = at + EXAMPLE_INTERVAL
            result.append(verdict)
        return result

    local = replay_claims([(0, "one"), (0, "two")])
    shared = replay_claims([(0, "same"), (0, "same")])
    require(local.count(positive) == 2 and shared.count(positive) == 1, "simultaneous claim")

    # A successful 25ms query can still delay ordinary jobs arriving 50ms later.
    # Six 3s legs have no further pacing wait. The timeout starts on queue entry.
    arrival = 50
    normal = 6 * 3_000
    with_probe = normal + max(0, GAP - arrival)
    require(normal < QUOTE_DEADLINE < with_probe, "ordinary quote interference")
    # A probe refusal can instead block the very first ordinary leg on the host.
    rejection_end = 25 + 60_000
    require(arrival < rejection_end, "probe refusal did not overlap ordinary demand")

    # Public discovery claims its five-minute slot before seeing an occupied client.
    discovery_start = 10
    probe_finishes = 25
    discovery_next = discovery_start + DISCOVERY
    require(discovery_start < probe_finishes < discovery_next, "no discovery collision")

    # A fictional scan every 30s. Per-process counters start over after a restart.
    ticks = list(range(0, EXAMPLE_INTERVAL, 30_000))
    naive = replay_claims([(tick, tick) for tick in ticks]).count(positive)
    reserved = replay_claims([(tick, "same") for tick in ticks]).count(positive)
    require(naive == 10 and reserved == 1, "cadence")
    first_record = replace(control, diagnostic_due=EXAMPLE_INTERVAL)
    require(all(decision(t, replace(first_record, valid_until=t + 1)) == "duplicate"
                for t in ticks[1:]), "duplicate probe in example interval")
    restart = 30_000
    lost_state = replace(control, valid_until=restart + 1, continuous_clock=False)
    require(decision(restart, lost_state) == "uncoordinated", "unknown restart state")
    require(decision(restart, replace(first_record, valid_until=restart + 1)) == "duplicate",
            "restart consumed another slot")
    require(decision(EXAMPLE_INTERVAL, replace(first_record, valid_until=EXAMPLE_INTERVAL + 1)) == positive,
            "hypothetical interval boundary")
    return dict(negative_controls=len(refusals), unknown_quota="no probe",
                local_claims=local.count(positive), shared_claims=shared.count(positive),
                preserved_cooldown_ms=pause, queue_without_probe_ms=normal,
                queue_with_probe_ms=with_probe, deadline_ms=QUOTE_DEADLINE,
                refusal_overlap_ms=rejection_end - arrival,
                missed_discovery_slot_ms=discovery_next - discovery_start,
                naive_claims_per_example_window=naive, reserved_claims_per_example_window=reserved,
                restart_without_continuity="refused", real_requests=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
