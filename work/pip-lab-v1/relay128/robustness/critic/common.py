"""Intersect each account's tied maximizers without combining account returns."""
from itertools import accumulate
import json
from pathlib import Path
from runpy import run_path


def common():
    m = run_path(str(Path(__file__).with_name("module.py")))
    cases = m["analyze"]()
    require, scaled = m["require"], m["scaled"]
    step = m["HOUR"]
    width = m["WIDTH"]
    shared = {}
    for hold, (folder, pin) in m["SOURCES"].items():
        base = m["IDEAS"] / folder
        manifest = json.loads(m["verified"](base / "Agreement.json", pin))
        rows = list(m["table"](base / "Sales.csv", manifest["files"]["Sales.csv"]))
        for window, feed, micro in m["KEYS"]:
            key = hold, window, feed, micro
            start = m["START"][window]
            gains = [0] * ((m["END"]-start)//step)
            for r in rows:
                if (r["window"],r["feed"],r["micro"]) == key[1:]:
                    x = (m["utc"](r["exit"])-start)//step
                    gains[x] += scaled(r["credit"])-scaled(r["debit"])
            cumulative = list(accumulate(gains, initial=0))
            values = [cumulative[t+width]-cumulative[t] for t in range(len(gains)-width+1)]
            maximum = max(values)
            ties = {t for t,n in enumerate(values) if n == maximum}
            case = cases[key]
            require(maximum == scaled(case["net"]) and len(ties) == case["ties"]
                    and start+min(ties)*step == m["utc"](case["start"]), ("tie mismatch", key))
            shared[window] = ties if window not in shared else shared[window] & ties
    return {w: dict(first=m["iso"](m["START"][w]+min(t)*step) if t else "",
                    last=m["iso"](m["START"][w]+max(t)*step) if t else "",
                    count=len(t)) for w,t in shared.items()}


if __name__ == "__main__":
    print(json.dumps(common(), sort_keys=True))
