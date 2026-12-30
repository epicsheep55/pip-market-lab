"""Read-only verification of the synthetic prefix test against the frozen driver."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
PINS = {
    "../challenger.py":"8f2af3cef0b4aef074e088558e8fd303e9605d9b52db0074e14d875420d9ff6f",
    "attack.py":"932ae5f1478349fa4d5ffd535b827df8b48528f265265300cfd998555a2f77e5",
    "custody.py":"0d19662a10465b5f7535b32095a5a0366674f0a0cabe2ab6efe89e536b8ef671",
    "signal.py":"2b93ed9d4ef4fc5216ae96e6623c18406935896c10f4132ffa440cb526dd1d15",
}


def audit():
    if not __debug__:
        raise RuntimeError("Assertions required")
    for name,pin in PINS.items():
        if sha256((HERE/name).read_bytes()).hexdigest()!=pin:
            raise ValueError(f"Unexpected source digest for {name}")
    driver = run_path(str(HERE.parent/"challenger.py"))["challenge"]
    harness = run_path(str(HERE/"attack.py"))
    # Independent boundary check: no frame labeled 0 (or later) is available yet.
    first = driver((harness["frame"](t) for t in range(-168,0)),synthetic=True)
    assert first["withheld"] and first["result"] is None and first["at_hour"]==0
    assert len(first["reviews"])==1 and first["reviews"][0]["status"]=="admitted"
    assert len(first["records"])==4 and all(r["status"]=="pending" for r in first["records"])
    assert first["outstanding"]==0 and all(cash==8 for cash in first["retained_cash"].values())
    assert set(first["unresolved"])==set(harness["ARMS"])
    def check(frames, *, synthetic):
        result = driver(frames,synthetic=synthetic)
        assert result["reviews"]==first["reviews"]
        assert result["synthetic"] is True and result["real_authority"] is False
        assert result["fresh_sales"]==0
        return result
    result = harness["audit"](check)
    return dict(pins=PINS,visible_through=-1,pending_before_frame_zero=4,
                feed_order=list(harness["FEEDS"]),fresh_sales=0,real_authority=False,**result)


def verify():
    if json.loads((HERE/"Prefix.json").read_bytes())!=audit():
        raise ValueError("Synthetic prefix evidence changed")
    print("D=0 decision preserved in all nine prefixes, no incomplete endpoint released.")


if __name__=="__main__":
    verify()
