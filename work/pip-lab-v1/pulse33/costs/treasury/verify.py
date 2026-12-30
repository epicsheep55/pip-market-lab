"""Read-only check. Does not run or import the public collector."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import subprocess
import sys

BASE = Path(__file__).resolve().parent


def check():
    if (sys.version_info[:2] != (3,12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or sys.flags.optimize):
        raise ValueError("Use Python 3.12 -B -I -S")
    pins = json.loads((BASE / "Release.json").read_bytes())
    for name, sha in pins.items():
        f = BASE / name
        assert f.resolve().is_relative_to(BASE) and sha256(f.read_bytes()).hexdigest() == sha
    run = subprocess.run([sys.executable, "-B","-I","-S",str(BASE/"simulate.py")],
                         check=True, capture_output=True, timeout=60)
    assert not run.stderr and len(run.stdout.splitlines()) == 1
    output = json.loads(run.stdout)
    release = json.loads((BASE/"Result.json").read_bytes())
    assert json.dumps(output, sort_keys=True, allow_nan=False) == json.dumps(release,sort_keys=True)
    assert output["illustration"]["fictional"] is True and output["source"]["requests"] == 1
    assert output["actual_eligibility"] is None
    assert output["cash_control"] == [{"budget_cents":b,"ending_cents":b,"gain_cents":0}
                                      for b in (800,4_000_000)]
    calendar = run_path(str(BASE/"reversal/check.py"))["check"](output)
    critic = run_path(str(BASE/"critic/check.py"))
    cases = critic["check"](output)
    tests = run_path(str(BASE/"critic/tests.py"))["tests"](critic["check"],critic["rounding"])
    assert (calendar,cases,tests) == (12,4,26)
    model = run_path(str(BASE/"simulate.py"))
    issue = Fraction(output["illustration"]["price_per_100"]) * 100
    for info in output["illustration"]["thresholds"]:
        fee, units = info["fee_each_cents"], info["minimum_units"]
        assert units == next(n for n in range(1,100) if n*(10000-issue) >= fee*2)
        capital = units*10000+fee
        assert info["first_reserve_cents"] == capital
        first = model["funding"](capital, fee, 10000-issue)
        prior = model["funding"](capital-1, fee, 10000-issue)
        assert prior["net_cents"] == info["previous_net_cents"] < 0
        assert first["net_cents"] == info["first_net_cents"] >= 0
        assert model["funding"](10000+fee,fee,10000-issue)["net_cents"] == info["single_net_cents"]
        assert not model["funding"](9999+fee,fee,10000-issue)["funded"]
    return dict(verified=True, historical=None, observations=0, orders=0, fictional_cases=cases,
                arithmetic_controls=tests, calendar_controls=calendar, thresholds=2)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
