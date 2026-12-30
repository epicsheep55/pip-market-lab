"""Read-only exact arithmetic and frozen-source checks. Run Python 3.12 -B -I -S."""
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
FIX=HERE.parents[1]
sys.path.insert(0,str(HERE))


def guard(event,args):
    if event.startswith(("socket.","subprocess.","os.system")):
        raise AssertionError(event)


def build():
    import bound as b
    assert Path(b.__file__).resolve()==HERE/"bound.py"
    rows=b.static_and_movement()
    low=b.lower_band_witnesses()
    witness=b.lot_witnesses()
    peer=run_path(str(HERE/"peer_drop/module.py"))["run"]()
    critic=run_path(str(HERE/"critic/module.py"))["run"]()
    assert len(rows)==5 and len(critic)==len(peer["cases"])==3
    for item in rows:
        A=item["principal"]
        g=item["allowance_each"]
        assert item["static_net_if_74"]<95*A//100
        if g!=20000:
            assert A<600000 and A*10609//10000 < item["movements"]["recover95"]["minimum"]
            continue
        p=peer["cases"][str(A)]
        c=critic[str(A//10000)]
        move=item["movements"]["recover95"]
        assert move["minimum"]==c["required"]==p["par_required"]
        assert move["least_nominal"]==p["nominal_possible"]==c["nominal_floor"]
        assert move["floor_convention_nominal"]==p["nominal_guaranteed"]
        assert F(move["proportional_factor"])-1==F(c["continuous_move"])
        assert A-2*g==c["static_net"] and item["static_max_minimum_if_74"]==p["reciprocal_max"]
        assert item["missing_for_95_if_74"]==p["shortfall_at_74"]
        assert item["max_combined_cost_95_if_74"]==2*p["max_equal_fee_per_leg_at_74"]
    # Integer endpoints form a monotone range even when a cheaper floor is refused.
    for q in range(1,10001):
        m=b.highest(q)
        assert 0<=10000*m-9926*q<10000
        assert abs(10000*(m+1)-9926*q)>=10000
    assert b.highest(400000,0)==400000
    assert [v["sell_minimum"] for v in low]==[376360,470450,564540]
    assert [r["movements"]["return_cash"]["least_nominal"] for r in rows
            if r["allowance_each"]==20000]==[443280,544025,644771]
    return dict(units="micro-USDC except token lots and exact factors", arithmetic_only=True,
                measured_fees=None, measured_pairs=0, static=rows, low_band=low, lot_test=witness,
                reciprocal_challenge=peer, independent=critic)


def verify():
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated):
        raise RuntimeError("use -B -I -S with assertions")
    for name,pin in json.loads((HERE/"Pins.json").read_bytes()).items():
        assert sha256((FIX/name).read_bytes()).hexdigest()==pin, name
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert {o["id"] for o in owners}=={"robustness","peer_drop","critic"}
    assert all((HERE/p).is_file() for o in owners for p in [o["file"],*o["support"]])
    actual=build()
    assert actual==json.loads((HERE/"Result.json").read_bytes())
    peer=actual["reciprocal_challenge"]
    print("Verified all 3 sizes, 5 linked plan cases, 135 coarse witnesses,",
          peer["threshold_checks"],"threshold checks and",peer["direct_legs"],"direct leg checks.")


if __name__=="__main__":
    sys.addaudithook(guard)
    verify()
