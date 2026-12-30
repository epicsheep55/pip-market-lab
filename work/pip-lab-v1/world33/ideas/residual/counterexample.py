"""Four invented observations. Load only the frozen panel's arithmetic functions."""
from datetime import date
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


def check():
    path = Path(__file__).with_name("check.py")
    if sha256(path.read_bytes()).hexdigest() != "82f841e455dd4d49074323facd738b23e9a3422f2e18ca4050c27d4346b9022b":
        raise ValueError("Frozen calculation changed")
    functions = run_path(str(path))
    # A changes by +20%, -20%, +20%. B through H never move.
    levels = (125, 150, 120, 144)
    rows = [(date.fromordinal(i), (F(level),) + (F(125),)*7)
            for i, level in enumerate(levels, 1)]
    moves = [100*(F(b,a)-1) for a,b in zip(levels,levels[1:])]
    reversals = sum(a*b < 0 for a,b in zip(moves,moves[1:]))
    counts, gaps = functions["slice_stats"](rows)
    result = functions["summary"](counts, gaps)
    assert moves == [20,-20,20] and reversals == 2
    assert gaps == [20,20] and result["wins"] == result["eligible"] == 2
    assert result["passed"] and result["multi_leader"] == result["ties"] == 0
    return dict(scope="artificial", names=8, dates=len(rows), leader="A", moves_pct="+20,-20,+20",
                comparisons=result["eligible"], larger_deviations=result["wins"],
                mean_gap_pp=result["mean_gap_pp"], reversals=reversals, same_direction=0)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
