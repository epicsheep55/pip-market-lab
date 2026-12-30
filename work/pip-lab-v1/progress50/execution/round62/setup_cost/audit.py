"""Static PIP-426 rule audit for the 2025-10-08 18:00 UTC ZEC review only."""
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "ideas/round59"
PINS = {
    "Plan.md": "7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89",
    "Freeze.json": "94c1c3eed556b812f1ddedcb4844b971f152ab6e67535d2bc685c36729a73167",
    "Release.json": "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3",
    "retest/primary.py": "1269db19339562cfd86dca31f95efd4f1d3b1078bae8c519f620e64cb82442d8",
    "critic/check.py": "84705540b84415c7a43055abbba1071226285e77e70e09cf91c2612f5cc0a14e",
    "reconcile.py": "eced0df9bfa3a5935336d0212dca51c4e8e36b329b86bc897a3ce866cec04142",
}


def check():
    lines = {}
    for name, digest in PINS.items():
        raw = (ROOT / name).read_bytes()
        assert sha256(raw).hexdigest() == digest, name
        lines[name] = raw.decode("utf-8-sig")
    freeze = json.loads(lines["Freeze.json"])
    release = json.loads(lines["Release.json"])
    assert freeze["plan"] == PINS["Plan.md"] and release["freeze"] == PINS["Freeze.json"]
    for name in ("retest/primary.py", "critic/check.py"):
        assert freeze["local"][name] == PINS[name]
    for name in PINS.keys() - {"Release.json"}:
        assert release["files"][name] == PINS[name]
    assert "D+1 through D+72 inclusive" in lines["Plan.md"]

    def verify(name, predicates):
        src = lines[name].splitlines()
        for line, predicate in predicates.items():
            assert src[line-1].strip() == predicate, (name, line)

    verify("retest/primary.py", {
        37: 'H=3600', 38: 'ENTRY=H', 39: 'HOLD=72*H',
        42: 'UP,DOWN,STOP=D("1.001"),D(".999"),D(".85")',
        82: 'rounding=ROUND_CEILING if buy else ROUND_FLOOR',
        99: 'buy=ticked(ref,r,True)', 110: 'sell=ticked(raw,r)',
        130: 'if not fit(cap,price(hours,d-H,"close"),r,micro):',
        132: 'e=d+ENTRY', 133: 'opening=price(hours,e,"open")',
        134: 'ticket=fit(cap,opening,r,micro)',
        139: 'for t in range(e,e+HOLD,H):', 140: 'if price(hours,t,"low")<=buy*STOP:',
        141: 'raw=min(price(hours,t,"open"),buy*STOP)', 143: 'break',
        144: 'proceeds(q,price(hours,t,"close"),r,micro)', 145: 'else:',
        146: 't=e+HOLD', 147: 'raw=price(hours,t,"open")', 148: 'reason="time"',
        149: 'sell,credit=proceeds(q,raw,r,micro)',
    })
    verify("critic/check.py", {
        153: 'if not row or not 0<row[1]<=min(row[0],row[2]):',
        159: 'if not gate(r,quote(book,s,d-1)[2],cap,fee):',
        161: 'e=d+1', 162: 'ref=quote(book,s,e)[0]', 163: 'lot=gate(r,ref,cap,fee)',
        169: 'stop=buy*F(85,100)', 170: 'for h in range(e,e+73):',
        171: 'opening,low,close=quote(book,s,h,debit)', 172: 'if h==e+72:',
        173: "reason='time'", 174: 'raw=opening', 175: 'elif low<=stop:',
        177: 'raw=min(stop,opening)', 181: 'continue', 182: 'sell=bid(r,raw)',
    })
    verify("reconcile.py", {
        158: "assert buy-tick<opening*D('1.001')<=buy",
        161: "stop=buy*D('.85')", 162: 'for i in range(73):',
        165: 'if i==72 or low<=stop:', 166: 'assert end==t',
        167: 'ref=op if i==72 else min(op,stop)',
        169: "assert sell<=ref*D('.999')<sell+tick", 170: 'break',
    })
    assert tuple(range(1, 1+72)) == tuple(h for h in range(1, 1+73) if h != 1+72)
    return {
        "review": "ZEC 2025-10-08T18:00Z", "static_pins": len(PINS),
        "prior_close_label": "2025-10-08T17:00Z",
        "first_stop_hour_including_entry": "2025-10-08T19:00Z",
        "last_stop_hour": "2025-10-11T18:00Z", "stop_hours_if_held": 72,
        "trigger": "First low <= 0.85 * adjusted buy, without rounding the threshold",
        "stop_reference": "min(open, threshold) before adverse sale adjustment and tick floor",
        "expiry_open_if_held": "2025-10-11T19:00Z",
        "expiry_low_can_trigger": False,
        "qualification": "Independent quote validates the complete expiry row before choosing its open.",
        "intrabar_execution_proven": False,
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
