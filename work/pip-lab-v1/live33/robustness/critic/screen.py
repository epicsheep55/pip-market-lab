"""Watch-screen-only reserve challenge with independent absolute deadline arithmetic."""
from fractions import Fraction as F
from itertools import permutations, product
import json
from pathlib import Path
from runpy import run_path

PARENT = Path(__file__).resolve().parents[1]
WALL = 1_700_000_000
START = 4096
IDS = (52, 3, 10)


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def until(ages, scan_length):
    # Evaluate each inequality at the prospective end of the read.
    limits = [F(START+5), F(START+scan_length)-9]
    for age in ages:
        expiry = F(START) + 120 - F(age)
        limits.append(expiry - 9 - 14)
    return max(F(START), min(limits))


def run():
    begin = run_path(str(PARENT/"reserve.py"))["begin"]
    Gate = run_path(str(PARENT/"recovery.py"))["Gate"]
    tested = allowed = 0

    def exercise(order, stamps, length, expected):
        nonlocal tested, allowed
        g = Gate()
        r = begin(g,order,stamps,WALL,START,START+length,watch_screen=True)
        require(F(r.deadline)==expected, ("deadline",order,stamps,length,expected,r.deadline))
        for i in reversed(order):
            r.record(i,"ConnectTimeout" if i==order[0] else "OK")
        for i in order[1:]:
            require(r.claim(i,START+4,0)==0, "sibling claimed")
        grant = r.claim(order[0],START+4,0)
        require(F(grant)==max(0,expected-(START+4)), ("allowance",grant,expected))
        require(r.claim(order[0],START+4,0)==0, "repeat claim")
        r.finish()
        tested += 1
        allowed += int(grant>0)
        return grant

    practical = {}
    for age in (92,93,93.75):
        practical[str(age)] = exercise((52,), {52:WALL-age}, 35, until([age],35))
    for ages, length in product(((0,0,0),(92,0,0),(0,92.5,0),(0,0,93),(93.75,3,2),
                                 (90,98,120),(94,92,93),(91,202,0),(0,0,92.875)),
                                (8,12.75,13,13.25,14,35)):
        by_id = dict(zip(IDS,ages))
        for order, fields in product(permutations(IDS), repeat=2):
            stamps = {i:WALL-by_id[i] for i in fields}
            exercise(order,stamps,length,until(ages,length))
    invalid = [{52:WALL,3:WALL}, {52:WALL,3:WALL,10:WALL,11:WALL}]
    invalid.extend({52:WALL,3:WALL,10:t} for t in (WALL+1,0,None,True,float("nan"),float("inf")))
    for stamps in invalid:
        exercise(IDS,stamps,35,F(START))
    return dict(cases=tested,positive=allowed,denied=tested-allowed,malformed=len(invalid),
                practical_seconds=practical)


if __name__ == "__main__":
    print(json.dumps(run(),sort_keys=True))
