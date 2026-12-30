"""Settlement-month audit of the PIP-418 control and retained purchases."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json


PREVIOUS = Path(__file__).resolve().parents[2] / "round57"
PIN = "9afc6d36e7d1e3012ab175e609eb12aa3274c2aa9fa40e4123980bc93c3c26cd"
MONTHS = tuple(f"2025-{m:02}" for m in range(8, 13)) + tuple(f"2026-{m:02}" for m in range(1, 12))
GROUPS = {name: MONTHS[4*i:4*i+4] for i, name in enumerate("ABCD")}
GROUPS["T"] = MONTHS[4:]
B_START = "2025-12-01T00:00Z"


def _verified(file, pin):
    data = (PREVIOUS / file).read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError(f"prior evidence changed: {file}")
    return data


def _prior():
    seal = json.loads(_verified("Seal.json", PIN))
    source = _verified("Blocks.csv", seal["Blocks.csv"])
    controls = defaultdict(dict)
    for r in csv.DictReader(StringIO(source.decode("utf-8-sig"))):
        k = r["rule"], r["feed"], r["micro"]
        name = r["block"]
        if name in controls[k] or name not in "ABCD" or int(r["missing"]):
            raise ValueError("incomplete PIP-418 control")
        controls[k][name] = r
    if len(controls) != 52 or any(set(d) != set("ABCD") for d in controls.values()):
        raise ValueError("wrong PIP-418 control coverage")
    return controls


def _summarize(rows):
    # Credit minus debit is realized at the original exit. The source's
    # settled field belongs to the unmodified ledger and is never carried over.
    months = {m: [0, D(0), D(0)] for m in MONTHS}
    previous = ""
    for r in rows:
        entry, exit_at = r["entry"], r["exit"]
        if (not previous < entry <= exit_at or entry[:7] not in months or exit_at[:7] not in months
                or any(datetime.fromisoformat(x).strftime("%Y-%m-%dT%H:00Z") != x for x in (entry, exit_at))):
            raise ValueError("invalid or overlapping purchase")
        previous = exit_at
        net = D(r["credit"]) - D(r["debit"])
        if not net.is_finite() or net != D(r["net"]):
            raise ValueError("unresolved sale")
        month = months[exit_at[:7]]
        month[0] += 1
        month[1] += net
        if entry < B_START <= exit_at:
            month[2] += net
    opening, balance = {}, D(8)
    for m, (_, value, _) in months.items():
        opening[m] = balance
        balance += value
    result = {}
    for block, calendar in GROUPS.items():
        observations = [months[m] for m in calendar]
        total = sum(v for _, v, _ in observations)
        start = opening[calendar[0]]
        result[block] = dict(sales=sum(n for n, _, _ in observations),
                             net=format(total, "f"), settled_open=format(start, "f"),
                             settled_close=format(start + total, "f"),
                             positive_months=sum(v > 0 for _, v, _ in observations),
                             empty_months=sum(n == 0 for n, _, _ in observations),
                             training_carry_net=format(sum(t for _, _, t in observations), "f"))
    if D(result["T"]["settled_close"]) != balance or balance != 8 + sum(D(r["net"]) for r in rows):
        raise ValueError("terminal settled balance mismatch")
    return result


def _check_prior(result, prior):
    for name in "ABCD":
        for field in ("sales", "net", "settled_open", "settled_close", "positive_months", "empty_months"):
            if D(result[name][field]) != D(prior[name][field]):
                raise ValueError(f"wrong control {name} {field}")
    if D(result["T"]["training_carry_net"]) != D(prior["B"]["inherited_net"]):
        raise ValueError("incorrect contribution from training purchases")


def _pair(source, path, prior):
    if path["control"] != source:
        raise ValueError("modified control")
    required = []
    for r in source:
        block = "ABCD"[MONTHS.index(r["decision"][:7]) // 4]
        if block == "A" or r["symbol"] != path["blocked"][block]:
            required.append(r)
    if path["skip"] != required:
        raise ValueError("retention mismatch at original decision")
    results = {name: _summarize(path[name]) for name in ("control", "skip")}
    _check_prior(results["control"], prior)
    if (results["control"]["A"] != results["skip"]["A"]
            or D(results["control"]["T"]["training_carry_net"]) != D(results["skip"]["T"]["training_carry_net"])):
        raise ValueError("training history changed")
    for report in results.values():
        del report["A"]
    return results


def analyze(cases, paths):
    controls = _prior()
    if not cases.keys() == paths.keys() == controls.keys():
        raise ValueError("missing control or retained ledger")
    with localcontext() as ctx:
        ctx.prec = 64
        return {"|".join(k): _pair(cases[k], paths[k], controls[k]) for k in sorted(cases)}
