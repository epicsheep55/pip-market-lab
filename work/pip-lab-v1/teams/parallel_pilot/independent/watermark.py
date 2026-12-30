"""Three synthetic passes with an untimed middle observation."""
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from adversarial import ROW, PROOF, T, encode, packed, PILOT


def challenge(run, dt=-1, workers=1):
    first = run(*encode([ROW], None), None, workers)
    missing = run(*encode([ROW | dict(observation_ms=None, received_ms=None)], None, T+300000),
                  packed(first['memory']), workers)
    third = run(*encode([ROW | dict(observation_ms=T+300000+dt, received_ms=T+300001)],
                        [PROOF | dict(buy_ms=T+300002, buy_received_ms=T+300003,
                                      sell_ms=T+300004, sell_received_ms=T+300005)], T+300006),
                packed(missing['memory']), workers)
    return dict(step_1=first['memory'], step_2=missing['memory'],
                step_3_observation=T+300000+dt, step_3_counts=third['counts'],
                expected_comparisons=int(dt > 0), observed_comparisons=len(third['comparisons']))


if __name__ == '__main__':
    sys.path.insert(0, str(PILOT))
    from pilot import run
    print(json.dumps(dict(sha256=sha256((PILOT/'pilot.py').read_bytes()).hexdigest(),
                          synthetic=challenge(run)), sort_keys=True, indent=2))
