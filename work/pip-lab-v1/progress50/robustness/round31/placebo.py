"""PIP-344. Compare quantities, costs, risk time and schedule-conditional net dollars."""
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import csv
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from design import (CASES, DESIGNS, guard, functions, inputs, manifest, pinned,
                    require, sample, seed)

FREEZE = "70a2e159751a68b6f42624874cfa933261a966e7e11b01b5431b131788af01ba"
SCALE = 10**12


def exposure(rows, uses, n):
    debit, hours, product, stops = D(0), 0, D(0), 0
    for r, count in zip(rows, uses, strict=True):
        # Archive start-hour differences. Intrahour stop timestamps are unknown.
        interval = datetime.fromisoformat(r["exit"]) - datetime.fromisoformat(r["entry"])
        duration = int(interval.total_seconds() // 3600)
        require(0 <= duration <= 24, "bad duration")
        amount = count * D(r["debit"])
        debit += amount
        hours += duration * count
        product += amount * duration
        stops += (r["reason"] == "stop") * count
    return dict(debit=str(debit/n), hours=str(D(hours)/n), debit_hours=str(product/n),
                stops=str(D(stops)/n))


def compare(mod, k, design, rows, selected, original, actual, plan):
    label = seed(k, design)
    setup = plan["designs"][label]
    schedule = mod["drawdown"]["build"](rows, selected, design)
    require(schedule.total == setup["compatible"] and len(rows) == setup["eligible"]
            and len(selected) == setup["purchases"], "selection design changed")
    fund = mod["omit_jump"]["build"](rows)
    eligible_index = {(r["decision"], r["symbol"]): i for i, r in enumerate(rows)}
    observed_path = tuple(eligible_index[r["decision"], r["symbol"]] for r in selected)
    observed = fund(observed_path)
    require(observed is not None and D(observed)/SCALE == D(actual["cash"])-8, "observed net")
    supports = [set(indices) for indices in mod["breadth"]["supports"](rows, selected, design)]
    rigidity = mod["breadth"]["analyze"](rows, selected, design)
    draws, nets, stream, examples = sample(schedule, label, fund)
    n = len(draws)
    require(stream["exhaustive"] == setup["exhaustive"], "sampling mode changed")
    for rank in (0, schedule.total//2, schedule.total-1):
        examples.append((rank, schedule.unrank(rank)))
    proof = mod["critic"]["analyze"](rows, selected, design, examples)
    moments = mod["moments"]["analyze"](rows, selected, design)
    require(proof["total"] == schedule.total == moments["total"], "independent count")
    occurrences = [0] * len(rows)
    for path in draws:
        require(len(path) == len(selected), "unequal trade count")
        for i, allowed in zip(path, supports, strict=True):
            if i not in allowed:
                raise ValueError("unsupported coin or timing")
            occurrences[i] += 1
    require(sum(occurrences) == n * len(selected), "draw coverage")
    dist = mod["median_day"]["analyze"](nets, observed)
    overlap = mod["horizons"]["analyze"](rows, selected, draws)
    fees = mod["concentration"]["analyze"](rows, selected, original, occurrences, n)
    coins = mod["peer_drop"]["analyze"](rows, selected, design, occurrences, n)
    all_funded = moments["min_pre"] >= -18*SCALE//10
    if all_funded:
        require(stream["excluded"] == 0, "funding contradiction")
    if stream["exhaustive"]:
        require(overlap["same"] == 1 and n == overlap["distinct"]
                and n + stream["excluded"] == schedule.total, "incomplete exhaustive schedule check")
        if all_funded:
            require(moments["sum_net"] == sum(nets), "independent exhaustive mean")
    total = sum(nets)
    mean = D(total)/(SCALE*n)
    actual_gain, daily_gain = D(observed)/SCALE, D(actual["control"])-8
    require(D(fees["daily_net"]) == daily_gain and D(fees["observed_net"]) ==
            D(coins["observed_net"]) == actual_gain, "recorded cost bridge")
    require(D(fees["mean_numerators"]["net"]) * SCALE == total and
            sum(D(row["draw_net_sum"]) for row in coins["by_symbol"].values())*SCALE == total,
            "coin and cost totals")
    require(all(abs(D(r[field])-mean) < D("1e-45") for r, field in
                ((fees, "mean_net"), (coins, "mean_net"), (dist, "mean"))), "mean mismatch")
    moments["all_funded"] = all_funded
    moments["exact_funded_mean"] = str(D(moments["sum_net"])/(schedule.total*SCALE)) if all_funded else None
    moments["ranks_checked"] = len(examples)
    # Monte Carlo precision for a conditional mean only. It does not measure forecasting uncertainty.
    spread = D(n * sum(x*x for x in nets) - total*total)
    mc = D(0) if stream["exhaustive"] else (spread / (n*n*(n-1))).sqrt() / SCALE
    actual_exposure = exposure(selected, [1]*len(selected), 1)
    reference = exposure(rows, occurrences, n)
    details = dict(stream=stream, compatible=schedule.total, rigidity=rigidity, overlap=overlap,
                   distribution=dist, costs=fees, coins=coins, independent=moments,
                   actual=actual_exposure, reference=reference, draws_net_int=total,
                   conditional_mean_sampling_error=str(mc))
    w, f, fee = k
    result = dict(window=w, feed=f, micro=fee, design=design, sales=len(selected),
                  eligible=len(rows), forced=rigidity["forced"], draws=n, excluded=stream["excluded"],
                  exhaustive=stream["exhaustive"], daily_net=str(daily_gain), peer_net=str(actual_gain),
                  mean=str(mean), median=dist["median"], p10=dist["p10"], p90=dist["p90"],
                  cash_wins=dist["wins"], peer_rank_pct=dist["rank_pct"], daily_to_mean=str(mean-daily_gain),
                  peer_minus_mean=str(actual_gain-mean), peer_above_mean=observed*n > total,
                  peer_above_cash=observed > 0, peer_debit=actual_exposure["debit"],
                  mean_debit=reference["debit"], peer_hours=actual_exposure["hours"],
                  mean_hours=reference["hours"], exact_mean_if_funded=moments["exact_funded_mean"])
    return result, details


def check():
    plan = json.loads(pinned(HERE / "Freeze.json", FREEZE))
    require(manifest() == plan, "changed freeze")
    mod = functions()
    mod["moments"] = run_path(str(HERE / "critic/moments.py"))
    pool, chosen, daily, actual, original = inputs()
    terms = mod["extension"]["analyze"](*original)
    reuse = mod["horizons"]["reuse"](chosen)
    require(reuse["fresh"] == 0 and reuse["restart_only"] == 0, "overlap disagreement")
    output, reports = [], {}
    for k in CASES:
        matched = terms["|".join(k)]
        require(len(chosen[k]) == matched["count"] and len(pool[k]) == matched["eligible"]
                and len(daily[k]) == matched["daily_count"], "unmatched record counts")
        for design in DESIGNS:
            result, details = compare(mod, k, design, pool[k], chosen[k], daily[k], actual[k], plan)
            output.append(result)
            reports["|".join((*k, design))] = details
    return output, dict(freeze=FREEZE, terms=terms, reuse=reuse, comparisons=reports,
                        original_rejection_preserved=True, new_observations=0, live_eligible=False)


def publish(rows, report, record=False):
    output = StringIO(newline="")
    csvout = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    csvout.writeheader()
    csvout.writerows(rows)
    assets = {"Comparison.csv": output.getvalue(),
              "Checks.json": json.dumps(report, indent=2, sort_keys=True, allow_nan=False)+"\n"}
    if record:
        require(not any((HERE/p).exists() for p in assets), "retain earlier result")
    for name, text in assets.items():
        raw = text.encode("utf-8")
        if record:
            with (HERE/name).open("xb") as file:
                file.write(raw)
        require((HERE/name).read_bytes() == raw, "different evidence " + name)
        print(name, sha256(raw).hexdigest())


if __name__ == "__main__":
    guard()
    require(sys.argv[1:] in (["record"], ["verify"]), "expected record or verify")
    publish(*check(), record=sys.argv[1] == "record")
