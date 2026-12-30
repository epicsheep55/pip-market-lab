"""Pinned offline reproduction for the optional public-input proposal."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
PINS = {
    "lead/reference_rate.py": "37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4",
    "lead/market_source.patch": "34e3a793bb5c160ab2711f017adcb9160131373ba711b260a82c828dc64d10a8",
}
CHECKS = {
    "screen": "months/verify.py",
    "binding": "months/proposal/verify.py",
    "timing": "months/clock/verify.py",
    "opt_in": "months/screen/verify.py",
    "baseline": "critic/check.py",
    "rate": "critic/proposal/check.py",
    "parser": "critic/market/check.py",
    "typed": "critic/typed/check.py",
    "isolation": "lead/isolation.py",
}


def verify():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Use Python 3.12 -B -I -S with assertions enabled")
    owners = json.loads((HERE / "Owners.json").read_text(encoding="utf-8"))
    assert len(owners) == 3 and {r["id"] for r in owners} == {"opportunity", "months", "critic"}
    assert all(set(r) == {"id", "file", "task"} and r["task"] and r["file"] in CHECKS.values()
               for r in owners)
    for name, digest in PINS.items():
        assert sha256((HERE / name).read_bytes()).hexdigest() == digest, name
    cases = {k: runpy.run_path(str(HERE / name))["verify"]() for k, name in CHECKS.items()}
    assert cases["screen"]["bound_usdc_before_quote"] == 0
    assert cases["opt_in"]["extra_calls"] == cases["isolation"]["network_calls"] == 0
    assert cases["binding"]["revised"]["dex_seconds"] == cases["typed"]["final_dex_limit"] == 90
    assert cases["timing"]["revised_accepted"] == 0 and cases["typed"]["revised_withheld"] == 9
    assert cases["parser"]["network_calls"] == 0 and cases["rate"]["extra_ns_rejected"]
    return dict(owners=len(owners), proposals=PINS, checks=cases,
                scope="offline synthetic public input only", installed=False)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
