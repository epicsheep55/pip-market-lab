"""PIP-387. Two views of a supplied anonymous projection, no other observation source.

Call calculate(decode(projection_bytes)). The first view applies the retained PIP-355
evidence rules to this 15-minute window. The second checks a 120 s veto delay.
The code evaluating that delay receives only time, exact key and original veto.
"""
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PLAN = "1e83a754d0cb7b93008c0fd8a23ff1cac76dfbc8af3eda3a907051eabade7953"
COVERAGE = "e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76"
READER = "4f2488121a02e6f05d6bdf23f3cf77de54ebdc807a9a10c40155348070acdbe8"
START = int(datetime(2026, 12, 30, 0, 10, tzinfo=UTC).timestamp())
END = START + 900
DELAY = 120
EXACT = 500_000


def _pin(name, digest):
    path = ROOT / name
    if path.resolve() != path or not path.is_file():
        raise ValueError("unexpected fixed input")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("changed fixed input " + name)
    return raw


def _stamp(t):
    if type(t) not in (int, float, Decimal):
        raise ValueError("bad time")
    v = Decimal(str(t))
    if not (v.is_finite() and 0 <= v <= 10**20 and -28 <= v.as_tuple().exponent <= 20):
        raise ValueError("bad time")
    return Fraction(v)


def _reader():
    # Load only the exact, independently tested earlier reader. No cached modules,
    # stored observations, file-supplied paths or previous sample figures are used.
    _pin("steps/revisit/Plan.md", PLAN)
    _pin("steps/window/Plan.md", COVERAGE)
    path = "evidence/round36/second.py"
    code = compile(_pin(path, READER), str(ROOT / path), "exec")
    old = {"__file__": str(ROOT / path), "__name__": "_pinned_second_read"}
    exec(code, old)
    old.update(START=START, END=END, _time=_stamp)
    return old


def decode(data):
    """Strict JSON in bytes. Preserve the timestamp precision at the 120 s boundary."""
    if type(data) is not bytes:
        raise ValueError("expected the anonymous UTF-8 projection as bytes")

    def unique(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("duplicate member")
        return obj

    def nonfinite(_):
        raise ValueError("non-finite JSON")

    return json.loads(data.decode("utf8"), object_pairs_hook=unique, parse_float=Decimal,
                      parse_constant=nonfinite)


def _schedule(inputs):
    """Index to retained veto index. A blocked observation cannot update a timer."""
    active = {}
    hidden = {}
    for i, (at, key, veto) in enumerate(inputs):
        prior = active.get(key)
        if prior is not None and at < prior[0]:
            hidden[i] = prior[1]
            continue
        if veto:
            active[key] = at + DELAY, i
        else:
            active.pop(key, None)
    return hidden


def _amount(v):
    # JSON decimal text for exact durations. Every time supplied is a finite decimal.
    with localcontext() as context:
        context.prec = 64
        return format(Decimal(v.numerator) / Decimal(v.denominator), "f")


def _overlap(times, hidden, vetoes):
    """Rows coinciding by UTC second, plus union of clipped hypothetical timers."""
    seconds = Counter(int(t) for t in times)
    concealed = Counter(int(times[i]) for i in hidden)
    kept = seconds - concealed
    concurrent = Counter(times)
    edges = Counter()
    for i in vetoes:
        edges[times[i]] += 1
        edges[min(times[i] + DELAY, END)] -= 1
    previous, depth = START, 0
    any_time = duplicate_time = mass = Fraction(0)
    for at, change in sorted(edges.items()):
        duration = at - previous
        if depth > 0:
            any_time += duration
            mass += depth * duration
        if depth > 1:
            duplicate_time += duration
        previous, depth = at, depth + change
    if depth != 0 or not (0 <= duplicate_time <= any_time <= 900):
        raise ValueError("timer reconciliation")
    return dict(
        occupied_seconds=len(seconds), coinciding_seconds=sum(n > 1 for n in seconds.values()),
        extra_rows_in_same_second=len(times) - len(seconds),
        identical_timestamp_excess=len(times) - len(concurrent),
        same_second_as_retained_veto=sum(int(times[i]) == int(times[j]) for i,j in hidden.items()),
        identical_time_as_retained_veto=sum(times[i] == times[j] for i,j in hidden.items()),
        hidden_seconds=len(concealed), retained_seconds=len(kept),
        mixed_seconds=len(kept.keys() & concealed.keys()),
        hidden_only_seconds=len(concealed.keys() - kept.keys()),
        clipped_sum_s=_amount(mass), union_s=_amount(any_time), concurrent_s=_amount(duplicate_time))


def _key_text(key):
    return ":".join(map(str, key))


def _decisions(rows, old):
    flags, keys, times = [], [], []
    for i, row in enumerate(rows):
        at, market, preliminary, approved, terms = old["_shape"](row, i)
        keys.append((row["asset"], row["pool"], row["principal"]))
        times.append(at)
        usable = terms is not None
        both = row["rug"] and row["macro"] and not row["veto"]
        flags.append(dict(
            market=market, preliminary=preliminary, usable=usable,
            usable50=usable and row["principal"] == EXACT, both_risk=both,
            approved=approved, preliminary_usable=preliminary and usable,
            approved50=approved and row["principal"] == EXACT,
            approved_usable=approved and usable, veto=row["veto"]))
    return flags, keys, times


def _counts(ids, flags, keys):
    size_count = len({keys[i] for i in ids})
    return dict(rows=len(ids), markets=len({keys[i][:2] for i in ids}),
                market_sizes=size_count, repeats=len(ids) - size_count,
                **{k: sum(flags[i][k] for i in ids) for k in flags[0]})


def _novelty(rows, flags, keys):
    # First occurrence always considers the original observation stream, including
    # anything that would have been concealed by the counterfactual schedule.
    first, approved_markets, prices, new = {}, {}, set(), []
    for i, key in enumerate(keys):
        item = first.setdefault(key, {"review": i})
        for label in ("market", "preliminary", "usable", "both_risk", "approved"):
            if flags[i][label]:
                item.setdefault(label, i)
        if flags[i]["approved"]:
            approved_markets.setdefault(key[:2], i)
        if flags[i]["usable"]:
            price = key + (rows[i]["back"],)
            if price not in prices:
                new.append(i)
                prices.add(price)
    return first, approved_markets, new


def _changes(rows, flags, keys, times, hidden, new):
    """Quality excludes timestamps. Information adds actual labels, votes and amounts."""
    previous = {}
    changes = []
    fields = set(rows[0]) - {"i", "asset", "pool", "cycle", "at", "migration_at", "principal"}
    for i, key in enumerate(keys):
        if i in hidden:
            anchor, before = hidden[i], previous[key]
            fields_changed = sorted(k for k in fields if rows[i][k] != rows[anchor][k])
            status_diffs = sorted(k for k in flags[i] if flags[anchor][k] != flags[i][k])
            changes.append(dict(
                i=i, retained_veto=anchor, previous=before,
                elapsed_s=_amount(times[i] - times[anchor]),
                quality=status_diffs,
                information=fields_changed,
                new_price=i in new,
                gained_preliminary=flags[i]["preliminary"] and not flags[anchor]["preliminary"],
                gained_since_previous=flags[i]["preliminary"] and not flags[before]["preliminary"],
                previous_information_changed=flags[i] != flags[before] or
                    any(rows[i][k] != rows[before][k] for k in fields),
                previous_quality_changed=flags[i] != flags[before]))
        previous[key] = i
    return changes


def calculate(rows):
    """Validate every row before evaluating either summary. No milestone is assigned."""
    old = _reader()
    original = old["calculate"](rows)
    flags, keys, times = _decisions(rows, old)
    ids = list(range(len(rows)))
    hidden = _schedule((times[i], keys[i], rows[i]["veto"]) for i in ids)
    lost = list(hidden)
    kept = [i for i in ids if i not in hidden]
    first, markets, prices = _novelty(rows, flags, keys)
    changes = _changes(rows, flags, keys, times, hidden, set(prices))
    firsts = {k: sorted(item[k] for item in first.values() if k in item)
              for k in ("market", "preliminary", "usable", "both_risk", "approved")}

    def counts(group):
        return _counts(group, flags, keys)

    def split(group):
        return dict(all=counts(group), retained=counts([i for i in group if i not in hidden]),
                    hidden=counts([i for i in group if i in hidden]))

    amounts, pools = defaultdict(list), defaultdict(list)
    for i, key in enumerate(keys):
        amounts[key[2]].append(i)
        pools[key[:2]].append(i)
    by_amount = {str(p): split(v) for p, v in sorted(amounts.items())}
    by_market = {_key_text(m): split(v) for m, v in pools.items()}
    totals = split(ids)
    # Distinct counts and repeats overlap across subsets, so only row counts add.
    for label in ["rows", *flags[0]]:
        if (totals["all"][label] != totals["hidden"][label] + totals["retained"][label] or
                any(sum(x[j][label] for x in group.values()) != totals[j][label]
                    for group in (by_amount, by_market) for j in totals)):
            raise ValueError("subgroup reconciliation")
    if (totals["all"]["market"] != original["all"]["markets_verified"]
            or totals["all"]["preliminary"] != original["guard"]["rows"]
            or totals["all"]["usable"] != original["all"]["usable"]
            or totals["all"]["approved"] != len(original["qualified"])
            or totals["all"]["markets"] != totals["retained"]["markets"]
            or totals["all"]["market_sizes"] != totals["retained"]["market_sizes"]):
        raise ValueError("independent denominator mismatch")

    first_hidden = {k: [i for i in series if i in hidden] for k, series in firsts.items()}
    losses = dict(first_preliminary=first_hidden["preliminary"],
                  usable=[i for i in lost if flags[i]["usable"]],
                  new_price=[i for i in prices if i in hidden],
                  approved=[i for i in lost if flags[i]["approved"]])
    reject = [k for k, indices in losses.items() if indices]
    if not lost:
        reject.append("no_reviews_hidden")
    original.update(
        totals=totals["all"], exact50=counts(amounts.get(EXACT, [])),
        first_by_key={_key_text(k): v for k, v in first.items()}, first_indices=firsts,
        first_approved_market=list(markets.values()), new_price=prices)
    delay = dict(
        seconds=DELAY, retained_indices=kept, hidden_indices=lost, totals=totals,
        by_amount=by_amount, by_market=by_market,
        overlap=_overlap(times, hidden, [i for i in kept if rows[i]["veto"]]),
        first_hidden=first_hidden, hidden_first_approved_market=[i for i in markets.values() if i in hidden],
        changes=changes, quality_changed=[item["i"] for item in changes if item["quality"]],
        information_changed=[item["i"] for item in changes if item["information"] or item["quality"]],
        previous_information_changed=[item["i"] for item in changes if item["previous_information_changed"]],
        previous_quality_changed=[item["i"] for item in changes if item["previous_quality_changed"]],
        gained_preliminary=[item["i"] for item in changes if item["gained_preliminary"]],
        gained_since_previous=[item["i"] for item in changes if item["gained_since_previous"]],
        losses=losses, reject_reasons=reject, reject=bool(reject),
        established_safe=False, verified_trades=0, live_authority=False)
    return {"original": original, "delay": delay}
