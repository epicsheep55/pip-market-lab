"""Inspect the only timestamp affected in the separate one-hour timing challenge."""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from runpy import run_path
import json
import struct

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
helper = run_path(str(HERE/"oracle.py"))
ensure, digest = helper["ensure"], helper["digest"]


def witness():
    ensure(digest(HERE/"Delivery.json") == "e3e8865ca806a1e6a60d60ccc537f6257c9ed3d6466226634a00331a5ea05d5e",
           "changed timing test")
    delivery = json.loads((HERE/"Delivery.json").read_bytes())
    ensure(digest(HERE.parent/"Coverage.json")==delivery["sha256"]["../Coverage.json"], "coverage")
    ensure(digest(ROOT/"protocol.json")=="a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0",
           "protocol")
    files = json.loads((ROOT/"protocol.json").read_bytes())["data"]["sources"]["majors"]
    for ext in ("json","bin"):
        ensure(digest(ROOT/"inputs"/("majors."+ext)) == files[ext], "market data")
    meta = json.loads((ROOT/"inputs/majors.json").read_bytes())
    raw = (ROOT/"inputs/majors.bin").read_bytes()
    [change] = delivery["changed"]
    events = json.loads((HERE.parent/"Coverage.json").read_bytes())["paths"][change["path"]]["events"]
    t = int(datetime.fromisoformat(change["decision_utc"]).timestamp())
    [tested] = [r for r in events if r["decision"] == t]
    slots = [r for r in events if r["decision"] < t and r["size"] == tested["size"]][-5:]
    [stop] = [r for r in slots if r["closed"] == t-3600]
    j = meta["symbols"].index(stop["symbol"])
    def bar(at):
        index = j*meta["hours"]+(at-meta["start"])//3600
        return [Decimal(str(p)) for p in struct.unpack_from("<7d",raw,index*56)]
    opening = bar(stop["decision"]+3600)[0]
    limit = opening*Decimal("0.85")
    first, _, low, *_ = bar(stop["closed"])
    total = sum(r["net"] for r in slots)
    ensure(low <= limit < first and stop["kind"]=="stop" and total<0 and tested["gate"]=="skip",
           "intrahour witness mismatch")
    return dict(scope="Selected after the timing check. No receipt timestamp or fill is known.",
                path=change["path"], decision_utc=change["decision_utc"], prior_symbol=stop["symbol"],
                prior_entry_price=str(opening), threshold=str(limit), stamped_open=str(first),
                stamped_low=str(low), hour_label=datetime.fromtimestamp(stop["closed"],timezone.utc).isoformat(),
                original_five_net_micro_usd=total, prior_hypothetical_stop_net_micro_usd=stop["net"],
                next_symbol=tested["symbol"], original_next_sale_micro_usd=tested["net"],
                observed_action=change["original"], delayed_status=change["delayed"],
                source=files, witness_sha256=digest(Path(__file__)))


if __name__=="__main__":
    helper["save"](HERE/"Witness.json",witness())
