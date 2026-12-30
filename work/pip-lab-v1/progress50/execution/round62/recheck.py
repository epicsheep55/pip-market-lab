"""PIP-434. Python 3.12 -B -I -S. No live or external inputs, no writes."""
import csv
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
EVENT = runpy.run_path(str(HERE/"event.py"))


def report_csv(items):
    s = StringIO(newline="")
    writer = csv.DictWriter(s,fieldnames=list(items[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(items)
    return s.getvalue().encode("ascii")


def reconcile(info, receipts, path, peers):
    k, b = info["feeds"]["kucoin"], info["feeds"]["binance"]
    independent = peers["critic"]
    q = peers["quote_guard"]
    assert q["matching_feed_hours"] == info["matching_source_feed_hours"] == 150
    assert q["matching_decimal_prices"] == info["prices_per_extract"] == 450
    assert q["required_distinct_hours"] == 126
    assert len(path) == 73 and sum(r["binance_action"]=="closed" for r in path) == 22
    assert path[-1]["kucoin_action"]=="time" and path[-1]["kucoin_low_minus_stop_ticks"] is None
    assert peers["setup_cost"]["expiry_low_can_trigger"] is False
    assert peers["setup_cost"]["stop_hours_if_held"] == k["lows_tested"] == peers["repeat_asset"]["lows"] == 72
    assert peers["repeat_asset"]["touches"]==0 and D(peers["repeat_asset"]["margin_ticks"]) == k["divergence"]["low_margin_ticks"]
    assert peers["stop_gap"]["first_touch"] == b["exit_utc"] and not peers["stop_gap"]["opening_gap"]
    assert peers["stop_gap"]["hours_including_touch"] == b["lows_tested"] == 51
    assert D(peers["stop_gap"]["signed_ticks"]) == b["divergence"]["low_margin_ticks"]
    assert independent["first_price_difference"] == info["earliest_sizing_price_difference"]
    assert independent["first_stop_difference"] == info["first_stop_verdict_difference"]
    assert independent["prior_common_no_stop_hours"] == info["prior_common_hold_hours"] == 50
    tick, step = info["tick"], info["step"]
    assert D(peers["lot_floor"]["model_tick"]) == tick and D(peers["lot_floor"]["unit_step"]) == step
    for feed, f in info["feeds"].items():
        x, g = independent[feed], peers["lot_floor"]["feeds"][feed]
        assert D(x["buy"]) == f["adjusted_buy"] and D(x["stop"]) == D(g["unrounded_stop"]) == f["trigger"]
        assert D(x["ticks"]) == D(g["distance_model_ticks"]) == f["divergence"]["low_margin_ticks"]
        assert f["lows_tested"] == x["low_tests"] and f["exit_utc"] == x["exit"]
        f["observed_price_grid"] = g["observed_decimal_grid"]
    for r in receipts:
        feed, micro = r["feed"], r["extra_micro_per_side"]
        cap = peers["cash_cap"]["rows"][f"{feed}_{micro}"]
        x, = [v for v in independent[feed]["sales"] if v["fee_micro"]==micro]
        f, = [v for v in peers["fee_room"]["rows"] if (v["feed"],v["extra_micro_per_side"])==(feed,micro)]
        assert D(cap["close"]["units"])==r["prior_gate_units"]==x["prior_lots"]*step
        assert D(cap["open"]["units"])==r["units"]==x["entry_lots"]*step==D(f["units"])
        assert D(cap["open"]["debit"])==r["debit"] and D(f["gross"])==r["gross"]
        assert D(x["net"])==D(f["net"])==r["net"] and D(x["sell"])==r["sell"]
    diff = independent["kucoin_minus_binance"]
    assert D(diff["low"]) == k["divergence"]["low"]-b["divergence"]["low"] == D("9.45")
    assert D(diff["threshold"]) == k["trigger"]-b["trigger"] == D(".034")
    assert D(diff["margin"]) == D(diff["low"])-D(diff["threshold"]) == D(diff["margin_ticks"])*tick
    info.update(kucoin_minus_binance=diff, hours_required_by_execution=q["required_distinct_hours"],
                intrabar_fills_supported=False)


def render():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    EVENT["checked"](HERE/"Plan.md","b058b1192e7d1e1f69ba3fb2d01757da3dbd00b95032590904b4e882775e745d")
    EVENT["checked"](HERE/"Nomination.md","6fa23235830dd616cf8e76e3e1975d70ebc63b4b12959cfe7b17b7525614a8e1")
    owners = json.loads((HERE/"Contributions.json").read_bytes())
    assert set(owners)=={"execution","cash_cap","fee_room","lot_floor","quote_guard",
                         "stop_gap","repeat_asset","setup_cost","critic"}
    with localcontext(prec=50):
        info, receipts, path = EVENT["reconstruct"]()
        peers = {name:runpy.run_path(str(HERE/name/"audit.py"))["check"]() for name in owners if name!="execution"}
        reconcile(info, receipts, path, peers)
    code = sha256()
    for f in sorted([HERE/"event.py", HERE/"recheck.py", HERE/"Contributions.json", *HERE.glob("*/audit.py")]):
        code.update(f.relative_to(HERE).as_posix().encode()+b"\0"+sha256(f.read_bytes()).digest())
    files = {"Receipts.csv":report_csv(receipts),"Path.csv":report_csv(path)}
    info.update(code_sha256=code.hexdigest(),owners=len(owners),
                evidence_sha256={k:sha256(v).hexdigest() for k,v in files.items()})
    files["Results.json"] = (json.dumps(info, default=lambda v:format(v,"f"), sort_keys=True, indent=2)+"\n").encode("ascii")
    return files


if __name__=="__main__":
    for name, raw in render().items():
        if (HERE/name).read_bytes() != raw:
            raise SystemExit("Mismatch in " + name)
    print("PIP-434 verified. One shared nomination, 50 common holds, four matching modeled sales.")
