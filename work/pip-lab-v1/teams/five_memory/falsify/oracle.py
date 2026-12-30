"""PIP-186. Synthetic fixtures and an independent decision-time reference."""
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys

BASE, HOUR = 1_700_006_400, 3600
STEP = 6*HOUR
HERE = Path(__file__).resolve().parent
PINS = {"Scope.md": "0f3aa1103eb545933c13f204603cbfd2d60ec7eb48ca9bc38f82d53b93cb4a19",
        "Interface.md": "7191b9cd884391276e97968bdb1a5a67feee18f258a4f6db88b1428103284aee"}
KEYS = (("majors", 1, 620000), ("solana", 11, 420000))


def ensure(ok, msg):
    if not ok:
        raise ValueError(msg)


def identity(i, key=KEYS[0]):
    g, a, ticket = key
    return {"group": g, "arm": a, "size": ticket, "decision": BASE+STEP*i,
            "symbol": ("X", "Y", "Z")[i % 3]}


def row(i, amount, key=KEYS[0]):
    item = identity(i, key)
    return item | {"closed": item["decision"]+2*HOUR, "net": amount}


def evidence(prior, current):
    cutoff = current["decision"]
    times = {}
    for r in prior:
        t = r["decision"]
        if t >= cutoff or any(r[k] != current[k] for k in ("group", "arm", "size")):
            continue
        if t in times:
            raise ValueError("duplicate eligible opportunity")
        times[t] = r
    slots = sorted(times)[-5:]
    if len(slots) < 5:
        return "cold", slots, None
    total = 0
    for t in slots:
        r = times[t]
        if r["closed"] is None or r["closed"] >= cutoff or r["net"] is None:
            return "unavailable", slots, None
        total += r["net"]
    return ("skip" if total < 0 else "keep"), slots, total


def state(rows, current):
    return evidence(rows, current)[0]


def naive(terms, mode):
    # Intentionally wrong controls. Negative outcomes await publication in T and P.
    x = [(-9, "known")]*5 + [(v, origin) for origin, v in terms]
    if mode == "backfill":
        x = [(v, k) for v, k in x if k == "known"]
    x = x[-5:]
    allowed = {"known"}
    if mode == "inclusive":
        allowed.add("T")
    if mode == "omniscient":
        allowed.update(("T", "P"))
    if any(k not in allowed for _, k in x):
        return "unavailable"
    net = sum(v for v, _ in x)
    return "skip" if net < 0 or (mode == "ties" and net == 0) else "keep"


def enumerate_cases():
    values = {"-":-1, "0":0, "+":1, "?":None, "T":-9, "P":-9}
    for g, arm, size in KEYS:
        key = (g, arm, size)
        now = identity(10, key)
        distractors = [row(8, 9, key) | {"group":"other"}, row(9, 9, key) | {"arm":arm+1},
                       row(9, 9, key) | {"size":size-10000}, row(10, -9, key), row(11, 9, key)]
        older = [row(i, -9, key) for i in range(5)]
        for pattern in product(values, repeat=5):
            terms, basket = [], []
            for i, symbol in enumerate(pattern, 5):
                item = row(i, values[symbol], key)
                if symbol == "?":
                    item["closed"] = None
                elif symbol == "T":
                    item["closed"] = now["decision"]
                elif symbol == "P":
                    item["closed"] = now["decision"]+HOUR
                terms.append((symbol if symbol in "?TP" else "known", item["net"]))
                basket.append(item)
            expected = "unavailable" if set(pattern) & set("?TP") else (
                "skip" if pattern.count("-") > pattern.count("+") else "keep")
            scrambled = (basket[3:]+older+distractors+basket[:3])[::-1]
            yield f"{g}/"+ "".join(pattern), scrambled, now, expected, terms


def special_cases():
    t = identity(10)
    losses = [row(i, -1) for i in range(5,10)]
    sentinel = row(4,-50)
    basic = losses[:-1]
    last = losses[-1]
    yield "four_slots", basic, t, "cold"
    yield "cold_precedes_missing", [row(2,None)]+basic[:3], t, "cold"
    yield "five_slots", losses, t, "skip"
    yield "sixth_displaces_oldest", [sentinel]+basic+[row(9,8)], t, "keep"
    yield "net_missing_occupies_slot", [sentinel]+basic+[row(9,None)], t, "unavailable"
    yield "clock_missing_occupies_slot", [sentinel]+basic+[last | {"closed":None}], t, "unavailable"
    yield "unpriced_exit", basic+[last | {"closed":None, "net":None}], t, "unavailable"
    yield "visible_one_second_before", basic+[last | {"closed":t["decision"]-1}], t, "skip"
    yield "tied_exit_stamp", basic+[last | {"closed":t["decision"]}], t, "unavailable"
    yield "one_second_later", basic+[last | {"closed":t["decision"]+1}], t, "unavailable"
    yield "different_group", basic+[last | {"group":"solana"}], t, "cold"
    yield "different_arm", basic+[last | {"arm":2}], t, "cold"
    yield "one_cent_lower", basic+[last | {"size":610000}], t, "cold"
    yield "one_microdollar_lower", basic+[last | {"size":619999}], t, "cold"
    yield "different_symbol_counts", basic+[last | {"symbol":"OTHER"}], t, "skip"
    yield "other_symbol_cannot_duplicate_clock", losses+[last | {"symbol":"OTHER"}], t, "ValueError"
    yield "old_duplicate_before_slots", losses+[sentinel, sentinel.copy()], t, "ValueError"
    yield "present_and_future_ignored", losses+[row(10,90),row(10,90),row(11,90),row(11,90)], t, "skip"
    yield "older_closes_last", [sentinel | {"closed":t["decision"]-1}] + basic + [row(9, 9)], t, "keep"
    yield "newest_is_pending", [sentinel]+basic+[last | {"closed":t["decision"]+HOUR}], t, "unavailable"
    for v, expected in ((3,"skip"),(4,"keep"),(5,"keep")):
        yield f"total_{v-4:+d}_microdollars", basic+[row(9,v)], t, expected
    yield "current_result_irrelevant", losses, t | {"closed":t["decision"]+HOUR,"net":20000}, "skip"
    first = [row(i,-1) for i in range(4,9)]
    yield "would_skip_ninth", first, identity(9), "skip"
    yield "skipped_ninth_now_mature", first+[row(9,10)], t, "keep"
    yield "unknown_selected_sale_cannot_rewrite_entry", basic+[row(9,8)], t | {"net":None,"closed":None}, "keep"
    yield "known_skip_unpriced_sale", losses, t | {"net":None,"closed":None}, "skip"
    # At a 1% asset rise the standard charges exceed the price gain on a 62-cent ticket.
    net = cost(620000, 1000000, 1010000)
    ensure(net < 0, "cost witness")
    yield "gross_gain_after_cost_loss", [row(i,net) for i in range(5,10)], t, "skip"


def cost(size, opening, closing):
    return (size*closing*998**2)//(opening*1000**2) - size - 6200


def quotes():
    # Unique event-indexed opening and closing quotes allow overlapping hypothetical observations.
    data = {}
    for i in range(24):
        t = identity(i)["decision"]
        lag = {6:6, 9:13, 12:14}.get(i, 2)
        data[(i,"open")] = (t+HOUR, 1000000)
        data[(i,"close")] = (t+lag*HOUR, None if i == 15 else
                             (1200000 if i in (5,7,10,16,20,22) else 1000000))
    return data


def rebuild(data):
    archive = []
    for i in range(24):
        _, entry = data[(i,"open")]
        close_time, exit_price = data[(i,"close")]
        valid = entry is not None and exit_price is not None
        item = identity(i)
        amount = cost(item["size"], entry, exit_price) if valid else None
        archive.append(item | {"net":amount, "closed":close_time if valid else None})
    return archive


def mutate(data, cutoff, mode):
    return {k:(t, p if t < cutoff else {"surge":(4_000_000 if k[1]=="close" else 200_000),
                                        "crash":(50_000 if k[1]=="close" else 3_000_000),
                                        "missing":None}[mode]) for k, (t,p) in data.items()}


def call(fn, prior, current):
    try:
        return fn([r.copy() for r in prior], current.copy())
    except ValueError:
        return "ValueError"


def run(fn):
    counts, broken = Counter(), {k:Counter() for k in ("backfill","inclusive","omniscient","ties")}
    mismatches = []
    def compare(label, expected, actual):
        if actual != expected:
            mismatches.append({"case":label,"expected":expected,"actual":actual})
    for name, prior, now, expected, terms in enumerate_cases():
        counts[expected] += 1
        compare(name, expected, call(fn, prior, now))
        for mode in broken:
            result = naive(terms, mode)
            broken[mode]["classification_errors"] += int(result != expected)
            broken[mode]["changed_actions"] += int((result=="skip") != (expected=="skip"))
    focused = {}
    for name, prior, now, expected in special_cases():
        focused[name] = expected
        compare(name, expected, call(fn, prior, now))
    data = quotes()
    rows = rebuild(data)
    traces = [evidence(rows, identity(i)) for i in range(len(rows))]
    by_mode = Counter()
    # Include all later opportunities in the supplied data to challenge the cutoff filter.
    for i, r in enumerate(rows):
        compare(f"base/{i}", traces[i][0], call(fn, rows, identity(i)))
        for mode in ("surge","crash","missing"):
            trial = rebuild(mutate(data, r["decision"], mode))
            for j in range(i+1):
                known = evidence(trial, identity(j))
                ensure(known == traces[j], "reference slot, action or sum moved")
                compare(f"{mode}/{i}/{j}", traces[j][0], call(fn, trial, identity(j)))
                by_mode[mode] += 1
    old_t, _ = data[(4,"close")]
    changed = rebuild(data | {(4,"close"):(old_t, 1400000)})
    prior = call(fn, rows, identity(5))
    later = call(fn, changed, identity(5))
    compare("past_quote_negative", "skip", prior)
    compare("past_quote_positive", "keep", later)
    ensure(all(b["changed_actions"] > 0 for b in broken.values()), "ineffective controls")
    return {"scope":"Synthetic, fixed potential opportunities. No realized return or trade claim.",
            "state_grid":dict(counts), "named_cases":focused,
            "intentionally_wrong_controls":{m:dict(c) for m,c in broken.items()},
            "price_mutations":{"prefix_decisions_checked":dict(by_mode),"base_choices":[x[0] for x in traces],
                               "past_price_control":[prior,later],"trace_count":len(rows)},
            "one_percent_gross_gain_net_micro_usd":cost(620000,1000000,1010000),
            "discrepancy_count":len(mismatches),"first_mismatches":mismatches[:20]}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, value):
    raw = (json.dumps(value, indent=2, sort_keys=True)+"\n").encode()
    if path.is_file():
        ensure(path.read_bytes() == raw, "refuse altered evidence")
    else:
        with path.open("xb") as f:
            f.write(raw)
    print(path.name, digest(path))


def reference():
    ensure(sys.version_info[:2] == (3,12), "use Python 3.12")
    ensure(all(digest(HERE / k) == h for k,h in PINS.items()), "plan mismatch")
    result = run(state)
    ensure(result["discrepancy_count"] == 0, str(result["first_mismatches"]))
    result["sha256"] = PINS | {"oracle.py":digest(Path(__file__))}
    return result


if __name__ == "__main__":
    save(HERE / "Expected.json", reference())
