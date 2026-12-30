"""Verify one complete synthetic calendar and the ordinary observer receipts."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
PINS = {
    "../contract.py":"727862dd0161e4515e5d827d10429a443e087487ef8ea9d3418f05e21508cdfd",
    "terminal.py":"70198bb89e9fa43341a284ce6ac43d7d631c1edff38818d2f61a3614d758a8fb",
    "attack.py":"932ae5f1478349fa4d5ffd535b827df8b48528f265265300cfd998555a2f77e5",
}


def audit():
    if not __debug__:
        raise RuntimeError("Assertions required")
    for name,pin in PINS.items():
        if sha256((HERE/name).read_bytes()).hexdigest()!=pin:
            raise ValueError(f"Unexpected source digest for {name}")
    driver = run_path(str(HERE.parent/"contract.py"))
    fixture = run_path(str(HERE/"terminal.py"))
    make = run_path(str(HERE/"attack.py"))["frame"]
    grid = tuple(range(0,8736,6))
    labels = tuple(f"review/{d}" for d in grid)+("decisions","bookings")
    assert len(labels)==1458 and driver["JOURNAL"]==labels
    observed = {}
    frames, records = 0,0
    def stream():
        nonlocal frames,records
        for hour,batch in enumerate(fixture["timeline"](make),start=-168):
            assert len(batch)==14 and all(r["hour"]==hour for r in batch)
            frames += 1
            records += len(batch)
            yield batch
    def capture(name,pin):
        index = len(observed)
        assert name==labels[index] and name not in observed
        assert frames==(168+grid[index] if index<len(grid) else 8904)
        assert type(pin) is str and len(pin)==64
        observed[name] = pin
    data = driver["challenge"](stream(),synthetic=True,observe=capture)
    assert frames==8904 and records==124656 and tuple(observed)==labels
    root = driver["seal"](observed)
    assert driver["verify_export"](data,dict(observed),root) is True
    fixture["observer_check"](data,observed)
    assert not data["withheld"] and data["at_hour"]==8736 and not data["causes"]
    assert data["synthetic"] is True and data["real_authority"] is False and data["fresh_sales"]==0
    assert not data["unresolved"] and data["outstanding"]==0
    counts, arms = Counter(), Counter()
    for d,r in zip(grid,data["reviews"],strict=True):
        assert r["d"]==d and r["known_by"]==d*3600+1800
        if d in (0,2184):
            assert r["kucoin"]==r["binance"]==("BTC",24) and r["status"]=="admitted"
            assert r["prior_ok"]==(True,)*4
        else:
            assert r["kucoin"]==r["binance"]==("",0) and r["status"]=="blank"
        counts[r["status"]] += 1
    for r in data["records"]:
        assert r["status"]=="sold" and r["symbol"]=="BTC" and r["hours"]==24
        arms[r["d"],r["feed"],r["micro"]] += 1
    assert arms==Counter((d,f,m) for d in (0,2184) for f in ("kucoin","binance") for m in (0,200))
    assert tuple(data["result"]["counts"])==(1,1,0,0) and not data["result"]["passed"]
    return dict(inputs=PINS,synthetic=True,real_authority=False,fresh_sales=0,
                relative_hours=[-168,8735],frames=frames,frame_records=records,
                receipts=len(observed),reviews=len(grid),review_statuses=dict(counts),
                reviewed_at_expected_frame=len(grid),known_by_checked=len(grid),
                final_receipts={k:observed[k] for k in labels[-2:]},observer_root=root,
                settled_legs=sum(arms.values()),completed_decisions_by_block=list(data["result"]["counts"]),
                withheld=False,passed=False,export_verified=True)


def verify():
    if audit()!=json.loads((HERE/"Calendar.json").read_bytes()):
        raise ValueError("Unexpected synthetic calendar proof")
    print("All 1,456 decisions and two final receipts checked against the original observer record.")


if __name__=="__main__":
    verify()
