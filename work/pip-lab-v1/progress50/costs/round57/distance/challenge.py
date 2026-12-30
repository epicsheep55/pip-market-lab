"""Independent black-box checks on invented numbers only. No archived inputs."""
from copy import deepcopy
from fractions import Fraction as F


def _verify(c, result):
    # Multiply every dollar amount by one common denominator, so every
    # inequality and every one-lamport neighbor is tested with integers.
    u, v = c["usdc"].as_integer_ratio()
    s, t = c["sol"].as_integer_ratio()
    scale = v * 1000 * t
    bid, ask = min(u, v) * 1000 * t, max(u, v) * 1000 * t
    lamport = s * v
    principal = c["principal"]
    debit = principal * ask
    buy, sell = c["entry"], c["exit"]
    bridge = c["rents"][165]
    rent = c["rents"][c["size"]] + (bridge if c["bridge"] == "new" else 0)
    initial = debit + (rent + buy) * lamport
    assert result["rent"] == rent
    assert result["prior_locked"] == (bridge if c["bridge"] == "present" else 0)

    def feasible(extra):
        adjusted = initial + extra * lamport
        return (adjusted <= 620_000 * scale
                and 97 * principal * bid - 100 * sell * lamport > 85 * adjusted)

    def enough(b):
        return 100 * (b * bid - (buy + sell) * lamport) >= 95 * debit

    def qualifies(b):
        return (feasible(0) and enough(b)
                and 100 * (b * bid - sell * lamport) > 85 * initial)

    room = result["joint_room"]
    assert type(room) is int and feasible(room) and not feasible(room + 1)
    assert result["possible"] is feasible(0)
    lower = result["need95"]
    assert type(lower) is int and enough(lower) and not enough(lower - 1)
    needed = result["required"]
    if feasible(0):
        assert type(needed) is int and qualifies(needed) and not qualifies(needed - 1)
    else:
        assert needed is None
    back = c.get("back")
    assert result["passes"] is (None if back is None else qualifies(back))
    for field, released in (("recover_locked", 0), ("recover_released", rent),
                            ("recover_now", c.get("returned", 0))):
        b = result[field]
        cost = initial + (sell - released) * lamport
        assert type(b) is int and (b - 1) * bid < cost <= b * bid, field


def tests(calculate):
    """Freeze explicit witnesses as well as independent integer neighbor checks."""
    base = dict(principal=500_000, size=165, bridge="none", entry=0, exit=9_000,
                sol=F(1_000), usdc=F(1), rents={165: 59_980, 170: 60_000}, extra=0)
    # With L = 1, the opening floor is strictly above 484983 on the
    # first fixture. The 170-byte alternative is exactly at the mark cap.
    fixtures = (
        ("strict equality", dict(back=484_983), dict(passes=False, required=484_984,
                                                    need95=484_000, joint_room=19)),
        ("one tick above", dict(back=484_984), dict(passes=True, recover_locked=568_980,
                                                    recover_released=509_000)),
        ("no price", {}, dict(passes=None, possible=True)),
        ("explicit zero price", dict(back=0), dict(passes=False)),
        ("exact best mark", dict(size=170, back=999_999), dict(joint_room=-1, possible=False)),
        ("mark last lamport", dict(entry=19), dict(possible=True, joint_room=0)),
        ("mark equality paid", dict(entry=20), dict(possible=False, joint_room=-1)),
        ("prior bridge locked", dict(bridge="present", returned=1),
         dict(prior_locked=59_980, recover_now=568_979, rent=59_980, required=484_984)),
        ("prior balance never released", dict(bridge="present", returned=59_980),
         dict(prior_locked=59_980, recover_now=509_000, recover_released=509_000)),
        ("new bridge still held", dict(bridge="new"), dict(rent=119_960, prior_locked=0,
                                                           recover_now=628_960, possible=False)),
        ("release cannot repair opening", dict(bridge="new", returned=119_960, back=800_000),
         dict(possible=False, passes=False, recover_now=509_000)),
        ("entry cap equality", dict(principal=600_000, rents={165: 20_000, 170: 20_001}, exit=0,
                                    back=570_000), dict(joint_room=0, required=570_000, passes=True)),
        ("one past entry cap", dict(principal=600_000, size=170, exit=0,
                                     rents={165: 20_000, 170: 20_001}), dict(joint_room=-1)),
        ("principal by itself exceeds cap", dict(principal=620_001), dict(possible=False)),
        ("exact floor", dict(principal=420_000, sol=F(1, 100), entry=50_000, exit=50_000),
         dict(possible=True, need95=399_001)),
        ("conservative below par", dict(principal=422_111, sol=F(37, 3), usdc=F(199, 200),
                                        entry=21_000, exit=50_000), dict(possible=True)),
        ("conservative above par", dict(principal=500_003, sol=F(2_003, 37), usdc=F(201, 200),
                                        returned=7_001), dict(possible=True)),
        ("upper SOL bound", dict(sol=F(100_000), entry=50_000, exit=50_000),
         dict(possible=False)),
        ("different destination and bridge", dict(size=170, bridge="new", sol=F(10),
                                                  returned=59_980), dict(rent=119_980)),
    )
    invalid = {
        "principal": (None, 0, -1, 419_999, True, F(500_000)),
        "size": (None, 164, 166, 169, 171, "165", F(165)),
        "bridge": (None, "", "reuse", True, "unknown"),
        "entry": (None, False, -1, 50_001, F(123)),
        "exit": (None, True, -1, 50_001, "300"),
        "extra": (None, False, 1, -1, F(0)),
        "sol": (None, 1, F(9, 1_000), F(100_000_001, 1_000)),
        "usdc": (None, 1, F(9_949, 10_000), F(10_051, 10_000)),
        "rents": (None, {}, {165: 1}, {165: 2, 170: 1}, {165: 0, 170: 2},
                  {165: 1, 170: None}, {165: True, 170: 2}),
        "back": (-1, False, "42", F(1)),
        "returned": (None, True, -1, 59_981, F(0)),
    }
    denials = [(f"{key}={value!r}", {key: value}) for key, values in invalid.items()
               for value in values]
    denials += [
        ("discounted principal below floor", dict(principal=422_110, usdc=F(199, 200))),
        ("prior bridge cannot fund refund", dict(bridge="present", returned=59_981)),
        ("new bridge double release", dict(bridge="new", returned=119_961)),
    ]
    failures = []
    for label, changes, expected in fixtures:
        c = deepcopy(dict(base, **changes))
        original = deepcopy(c)
        try:
            result = calculate(**c)
            assert c == original and type(result) is dict
            for field, value in expected.items():
                assert type(result[field]) is type(value) and result[field] == value, field
            _verify(c, result)
        except Exception as exc:
            failures.append((label, type(exc).__name__, str(exc)))
    for label, changes in denials:
        try:
            calculate(**deepcopy(dict(base, **changes)))
        except ValueError:
            continue
        except Exception as exc:
            failures.append((label, type(exc).__name__))
        else:
            failures.append((label, "accepted"))
    if failures:
        raise AssertionError(failures)
    return len(fixtures) + len(denials)
