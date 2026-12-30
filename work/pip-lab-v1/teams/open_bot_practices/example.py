"""Synthetic timing and cash checks only. No replay of a production voter or real price."""
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
DESIGN = "4862a87f5b4ada47f9d16e1edc5f662e871387d4fd3a30a4ce46f6f17fd2b70b"
ROLES = range(12)
MANDATORY = set(range(8))


def check(condition):
    if not condition:
        raise ValueError("synthetic check failed")


def view(rows, *, flawed=False, watch=False):
    """Toy packets are (role, measured, received, vote). Unordered cutoff ties are unknown."""
    if watch:
        return "reference"
    known = {}
    for role, measured, received, yes in rows:
        if measured > 60:
            continue
        if not flawed:
            if type(received) is not int or received < measured or received == 60:
                return "untestable"
            if received > 60:
                continue
        pair = role, measured
        if pair in known and known[pair] != yes:
            return "untestable"
        known[pair] = yes
    if {k[0] for k in known} != set(ROLES):
        return "untestable"
    latest = {role: max(t for r, t in known if r == role) for role in ROLES}
    yes = {r for r in ROLES if known[r, latest[r]]}
    return [len(yes), "threshold" if len(yes) >= 10 and MANDATORY <= yes else "below_or_blocked"]


def ballots():
    base = [(r, 10, 11, r < 9) for r in ROLES]
    second = [(r, 10, 11, r < 10) for r in ROLES]
    late = base + [(9, 50, 62, True)]
    timely = base + [(9, 50, 59, True)]
    cases = {
        "before": view(base), "arrived_late": view(late),
        "flawed_time_only": view(late, flawed=True),
        "other_candidate": view(second),
        "timely": view(timely),
        "late_correction": view(timely + [(9, 52, 61, False)]),
        "out_of_order": view(base + [(9, 50, 55, True), (9, 44, 57, False)]),
        "conflicting": view(timely + [(9, 50, 59, False)]),
        "missing": view(base + [(9, 50, None, True)]),
        "at_cutoff_unordered": view(base + [(9, 50, 60, True)]),
        "absent_role": view(second[:-1]), "reference": view(second, watch=True),
        "veto": view(second + [(0, 45, 52, False), (10, 44, 54, True)]),
        "required_role": view(second + [(7, 45, 52, False), (10, 44, 54, True)]),
    }
    check(cases["before"] == cases["arrived_late"] == [9,"below_or_blocked"])
    check(all(cases[k] == [10,"threshold"] for k in
              ("flawed_time_only", "other_candidate", "timely", "late_correction", "out_of_order")))
    check(cases["veto"] == cases["required_role"] == [10,"below_or_blocked"])
    check(all(cases[k] == "untestable" for k in ("conflicting","missing","at_cutoff_unordered","absent_role")))
    check(cases["reference"] == "reference")
    return cases


def evidence(amount, units, decimals, minimum):
    if amount != 620000:
        return "changed_input"
    if type(minimum) is not int or type(units) is not int or type(decimals) is not int or decimals != 6:
        return "unavailable"
    if units != 100:
        return "residual" if units < 100 else "too_many"
    return "positive_indication" if minimum > 626000 else "not_positive"


def economics():
    # Whole micro-USDC at parity. SOL is valued at $60, one lamport equals .06 microdollars.
    principal = 620000
    fee = 3000
    gross = F(7,1000)*principal
    check(gross == 4340 and gross-2*fee == -1660)
    bounds = []
    for lamports in (0, 767350, 767350+754475):
        deposit = F(6,100)*lamports
        required = principal + 2*fee + deposit
        first = int(required)+1
        check(first-1 <= required < first)
        mark = principal * F(97,100)
        need = F(85,100)*(principal+fee+deposit)+fee
        check((mark > need) == (lamports < 1000000))
        bounds.append(dict(lamports=lamports, first_strictly_positive=first, ceiling_possible=mark>need))
    check([z["first_strictly_positive"] for z in bounds] == [626001,672042,717310])
    controls = [evidence(*values) for values in (
        (620000,100,6,None), (620000,100,None,900000), (620000,99,6,900000),
        (620000,101,6,900000), (619999,100,6,900000), (620000,100,6,626000), (620000,100,6,626001))]
    check(controls == ["unavailable","unavailable","residual","too_many","changed_input",
                       "not_positive","positive_indication"])
    return dict(gross=int(gross), after_fees=int(gross-2*fee), controls=controls, bounds=bounds)


if __name__ == "__main__":
    check(sha256((HERE/"Design.md").read_bytes()).hexdigest() == DESIGN)
    result = dict(synthetic=True, design=DESIGN, source=sha256(Path(__file__).read_bytes()).hexdigest(),
                  decisions=ballots(), micro_usdc=economics())
    data = (json.dumps(result, sort_keys=True, indent=2)+"\n").encode("ascii")
    target = HERE/"Synthetic.json"
    check(target.resolve() == target and sys.argv[1:] in ([],["--save"]))
    if sys.argv[1:] and not target.exists():
        with target.open("xb") as f:
            f.write(data)
    check(target.read_bytes() == data)
    print("Matched synthetic examples", sha256(data).hexdigest())
