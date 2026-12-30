"""Offline pacing inequalities. UTC microseconds and monotonic nanoseconds stay separate."""
import hashlib
import json
from pathlib import Path

SEALED = Path(__file__).resolve().parents[2] / "closed" / "Result.json"
PIN = "b516cdf6facb4110ace503932076d9bb7686cc56149eb2d1e8e7633ce7789fbc"
FLOOR, PAD = 2_125_000, 16_000  # microseconds
PHASE, SCREEN, PAIR = 20_000_000, 30_000_000, 12_000_000


def _sealed():
    raw = SEALED.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("sealed dispatch evidence changed")
    rows = json.loads(raw)["dispatch"]["intervals"]
    utc = [r["wall_us"] for r in rows]
    mono = [r["mono_ns"] for r in rows]
    assert len(rows) == 8 and all(a["end"] == b["start"] for a, b in zip(rows, rows[1:]))
    assert min(utc) >= FLOOR and min(mono) >= 1000*FLOOR
    out = dict(intervals=len(rows), utc_margin_us=min(utc)-FLOOR,
               mono_margin_ns=min(mono)-1000*FLOOR, mono_equalities=mono.count(1000*FLOOR),
               below_target_utc=sum(t < FLOOR+PAD for t in utc),
               below_target_mono=sum(t < 1000*(FLOOR+PAD) for t in mono))
    assert tuple(out.values()) == (8, 3869, 0, 2, 2, 3)
    return out


def _same(t):
    """Construct a hypothetical pair advancing by equal durations."""
    return t, 1000*t


def _barrier(elapsed, target=FLOOR):
    """Remaining wait in ns assuming equal onward progress, never a send authorization."""
    u, m = elapsed
    return max(0, (target-u)*1000, target*1000-m)


def _audit(starts, phase=(0, 0), screen=(0, 0)):
    """Price is at (0,0). First unsupported proposed Order dispatch stops this trace."""
    previous = (0, 0)
    for i, clocks in enumerate(starts, 1):
        if clocks is None or any(type(t) is not int for t in clocks):
            return i, "missing clock"
        for name, t, scale, ph, sc, last in zip(
                ("UTC", "mono"), clocks, (1, 1000), phase, screen, previous, strict=True):
            if t < ph or t < sc or t < last:
                return i, name + " chronology"
            if t-sc >= SCREEN*scale:
                return i, name + " position"
            if t-ph >= PHASE*scale:
                return i, name + " phase"
            if t-last < FLOOR*scale:
                return i, name + " gap"
            if i % 2 == 0 and t-last > PAIR*scale:
                return i, name + " pair"
        previous = clocks
    return 0, "all proposed starts supported"


def _schedule(gap, first):
    return [_same(first + j*gap) for j in range(6)]


def _ideal(gap):
    starts = _schedule(gap, gap)
    latest_exclusive = PHASE - 5*gap
    assert _audit(starts)[0] == 0
    assert _audit(_schedule(gap, latest_exclusive-1))[0] == 0
    assert _audit(_schedule(gap, latest_exclusive)) == (6, "UTC phase")
    assert _audit(_schedule(gap, gap), phase=_same(gap))[0] == 0
    # Fixed phase budget. An opening lag of one second since the price absorbs
    # part of the first wait, with no time credit for additional later delays.
    lag = 1_000_000
    wait = _barrier(_same(lag), gap)//1000
    assert _audit(_schedule(gap, lag+wait), phase=_same(lag))[0] == 0
    return dict(starts_us=[c[0] for c in starts],
                tail_exclusive_us=PHASE-6*gap,
                first_exclusive_us=latest_exclusive,
                last_if_price_already_due_us=5*gap,
                wait_if_price_age_1s_us=wait,
                pair_tail_inclusive_us=PAIR-gap)


def _challenge():
    g = FLOOR+PAD
    fixed = _schedule(g, g)
    def coarse(step):
        return [(u, m//(1000*step)*(1000*step)) for u, m in fixed]
    assert _audit(coarse(16_000))[0] == 0
    assert _audit(coarse(32_000)) == (1, "mono gap")
    # A delayed dispatch moves the next barrier. Absolute phase targets alone
    # fail with only one extra microsecond of delay beyond the cushion.
    edge = [_same(g+PAD), *fixed[1:]]
    late = [_same(g+PAD+1), *fixed[1:]]
    assert _audit(edge)[0] == _audit(_schedule(g, g+PAD+1))[0] == 0
    assert _barrier((FLOOR-1, FLOOR*1000)) == 1000
    assert _barrier((FLOOR, FLOOR*1000-1)) == 1
    assert _barrier((FLOOR-1, FLOOR*1000-2)) == 1000
    assert _audit([_same(FLOOR), _same(FLOOR+PAIR)])[0] == 0
    assert _audit([_same(FLOOR), _same(FLOOR+PAIR+1)]) == (2, "UTC pair")
    # Each failing sample is a proposed start. No dispatch is credited at it.
    bad = {
        "utc_1us_short": _audit([(FLOOR-1, FLOOR*1000)]),
        "mono_1ns_short": _audit([(FLOOR, FLOOR*1000-1)]),
        "utc_stalled": _audit([(0, g*1000)]),
        "mono_stalled": _audit([(g, 0)]),
        "missing": _audit([(g, None)]),
        "coarse_32ms": _audit(coarse(32_000)),
        "fixed_target_late": _audit(late),
        "utc_stalls_after_entry": _audit([fixed[0], (g, 2*g*1000)]),
        "phase_equality": _audit(_schedule(g, PHASE-5*g)),
        "mono_phase_equality": _audit([(g, PHASE*1000)]),
        "position_equality": _audit(fixed, screen=_same(6*g-SCREEN)),
    }
    assert [v[0] for v in bad.values()] == [1,1,1,1,1,1,2,2,6,1,6]
    assert bad["position_equality"][1] == "UTC position"
    return {key: dict(first_blocked_order=i, reason=reason) for key,(i,reason) in bad.items()}


def run():
    if not __debug__:
        raise RuntimeError("checks require assertions")
    return dict(sealed=_sealed(),
                hypothetical=dict(floor=_ideal(FLOOR), padded=_ideal(FLOOR+PAD)),
                challenge=_challenge())


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
