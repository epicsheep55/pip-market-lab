"""Continue each separate restart after an isolated infeasible path. No change to replay."""
import datetime as dt
import json
import sys
from pathlib import Path
from itertools import product

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rebuild2 import (COLS, LEGACY, FEES, PAYOUT, NORMAL, Prices, source_receipt, replay, condensed,
                      verify_old, TINY, Account)
from history import ROOT, FORMER, sha, rows, write


def pins():
    assert sha(ROOT/"Seal2.json") == '3b558d63cf8255ba916d4470f277cbc0adda2119275a4d87d4152400e2b26f51'
    assert sha(ROOT/"Primary.json") == '7d0ff3790845e41fbbe4ebc75ee48751e84f6a4daff94870ff53428ef1a0da6f'
    assert json.loads((ROOT/"Seal2.json").read_bytes())["files"] == source_receipt()
    return {name:sha(ROOT/name) for name in
        ["Seal2.json", "Continuation.md", "continue_cases.py", "Primary.json", "Synthetic2.json"]}


def continuation():
    px = Prices()
    old = {(r["strategy"], r["cost"], r["start"], int(r["months"])):r for r in rows(FORMER/"Accounts.csv")}
    months = {(r["strategy"], r["cost"], r["month"]):r for r in rows(FORMER/"Months.csv")}
    count = dict(fresh=0, months=0)
    success, failure = [], []
    for i, tags in enumerate(product(LEGACY, FEES, ["retain"]+PAYOUT, [NORMAL], px.months[:115])):
        params = dict(zip(COLS, tags, strict=True))
        try:
            history, _ = replay(px, *tags)
        except AssertionError as exc:
            state = exc.__traceback__
            while state.tb_next and state.tb_frame.f_code is not replay.__code__:
                state = state.tb_next
            assert state.tb_frame.f_code is replay.__code__
            assert state.tb_next.tb_frame.f_code is Account.settle.__code__
            context = state.tb_frame.f_locals
            acct, previous, days = context["a"], context["history"], context["days"]
            assert acct.available < -TINY
            orders = acct.orders[context["marker"]:]
            assert orders and all(o["side"] == "sell" for o in orders)
            failure.append(dict(**params, last=previous[-1]["month"], opening=previous[-1]["closing"],
                sale_day=days[0], settlement_day=context["day"], free_before=previous[-1]["free"],
                protected=acct.safe, gross=sum(o["gross"] for o in orders), fees=sum(o["fee"] for o in orders),
                shortfall=-acct.available, paid_before=acct.drawn, prior_months=len(previous)))
            print("Unfundable", tags, days[0], -acct.available, flush=True)
            continue
        if params["policy"] == "retain":
            verify_old(history, params["strategy"], params["cost"], params["start"], old, months, count)
        success.append({**params, **condensed(history)})
        if i % 400 == 399:
            print(i+1, "checked", flush=True)
    assert len(success)+len(failure)==2760
    assert count == {"months":756, "fresh":1368}
    return dict(primary=sha(ROOT/"Primary.json"), continuation=sha(ROOT/"ContinuationSeal.json"),
        all_attempts=2760, completed=len(success), unfundable=len(failure), common_paths=48,
        historical_matches=count, output=write("Cohorts.csv", success), failed=write("Failed.csv", failure))


if __name__=="__main__":
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2] == (3,12)
    if sys.argv[1]=="seal":
        print(write("ContinuationSeal.json", dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(), files=pins())))
    else:
        assert sha(ROOT/"ContinuationSeal.json") == sys.argv[1]
        original = json.loads((ROOT/"ContinuationSeal.json").read_bytes())["files"]
        assert original == pins()
        result = continuation()
        assert original == pins()
        print(write("Cohorts.json", result), result)
