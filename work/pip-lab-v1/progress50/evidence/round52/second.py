"""PIP-401. Independent, read-only grouping and qualification of supplied anonymous rows.

No feed imports, paths to observations, system clocks or live interfaces.
Run calculate(decode(raw)), seal its canonical bytes, then call verify(result, model).
"""
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re

PLAN = "9310d443321db0f97a2f7b3445500954641e1edb1c730cdaf73b06e864e8fe88"
START = int(datetime(2026, 12, 30, 0, 35, tzinfo=UTC).timestamp())
END = START + 600
SAFE = (1 << 53) - 1
PROOFS = "dex confirmed source same_mint same_pool covered".split()
BOOLS = PROOFS + "migration rug macro veto quote route_also exit_skipped".split()
MONEY = "principal fee amount back threshold ceiling".split()
REASONS = set(("safety no_sale availability chart deferred impact timeout expired cooldown "
               "throttled no_quote http extra_asset bridge split wrong_pool unsupported threshold "
               "unverified malformed invalid inconsistent missing unavailable verified other").split())
WHY = set("approved macro_missing market migration size cost no_fee".split())
WHY.update("route_" + reason for reason in REASONS)
CHOICES = {
    "quote_reason": REASONS, "macro_reason": WHY | {"equity", "portfolio"},
    "inferred": WHY | {"bound_conversion"}, "base": {"SOL", "USDC", "other"},
    "impact_kind": set("none invalid missing above boundary unclear".split()),
    "band": set("unknown le1 1to2 2to5 5to10 gt10".split()),
    "side": {"buy", "sale", "unknown"}}
MISSING = set(("missing unavailable no_quote unverified malformed invalid inconsistent other "
               "timeout http expired deferred throttled cooldown availability").split())
UNCERTAIN = {"macro_missing", "bound_conversion", "no_fee"} | {"route_" + s for s in MISSING}
ORDER = BOOLS + list(CHOICES) + ["migration_at", "freshness"] + MONEY
FIELDS = (set(ORDER) - {"freshness"}) | {"i", "at", "cycle", "asset", "pool"}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def canonical(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
                      sort_keys=True).encode("utf8")


def decode(raw):
    """Only a single UTF-8 list, no duplicate names or lossy numeric conversion."""
    require(type(raw) is bytes and 0 < len(raw) <= 1048576, "invalid input bytes")

    def obj(entries):
        output = dict(entries)
        require(len(entries) == len(output) <= 128, "duplicate key or invalid shape")
        return output

    def integer(text):
        require(text != "-0" and len(text.lstrip("-")) <= 20, "noncanonical integer")
        return int(text)

    def fractional(text):
        require(len(text) <= 64 and re.fullmatch(r"-?(?:0|[1-9]\d*)\.(?:0|\d*[1-9])", text),
                "noncanonical decimal")
        value = float(text)
        require(isfinite(value) and Decimal(text) == Decimal(str(value))
                and not (value == 0 and text.startswith("-")), "timestamp precision")
        return value

    def invalid(_):
        raise ValueError("nonfinite value")

    try:
        rows = json.loads(raw.decode("utf8"), object_pairs_hook=obj, parse_int=integer,
                          parse_float=fractional, parse_constant=invalid)
    except RecursionError:
        raise ValueError("invalid nesting") from None
    require(type(rows) is list and 0 < len(rows) <= 2048, "no original rows")
    require(1 + len(rows)*(1+len(FIELDS)) <= 65536, "input length")
    return rows


def _natural(v, lo=1):
    return type(v) is int and lo <= v <= SAFE


def _second(v):
    require(type(v) in (int, float) and 0 < v <= SAFE, "timestamp type or range")
    return Fraction(str(v))


def _money(row):
    principal, fee, amount, back, threshold, ceiling = (row[k] for k in MONEY)
    require(_natural(principal) and principal <= 1_000_000 and _natural(fee, 0), "invalid nominal amounts")
    floor = (principal * 19 + 19) // 20
    require(_natural(threshold) and threshold == floor + 2*fee, "threshold")
    if row["quote"]:
        require(_natural(amount) and amount == principal and _natural(back), "invalid priced amount")
        require(_natural(ceiling, -SAFE) and 2*ceiling <= back-floor < 2*ceiling+2, "ceiling")
        require(row["dex"] and row["base"] in ("SOL", "USDC") and row["quote_reason"] == "verified"
                and row["impact_kind"] == "none" and row["side"] == "unknown"
                and not (row["route_also"] or row["exit_skipped"])
                and "route_impact" not in (row["macro_reason"],row["inferred"]), "contradictory pair")
    else:
        require(amount is back is ceiling is None, "prices with missing quote")


def _parse(row, i):
    require(type(row) is dict and set(row) == FIELDS and all(type(k) is str for k in row), "row fields")
    require(_natural(row["i"],0) and row["i"] == i, "original index")
    require(all(_natural(row[k]) for k in ("asset", "pool", "cycle")), "ordinal")
    require(all(type(row[k]) is bool for k in BOOLS), "ambiguous flag")
    for k, labels in CHOICES.items():
        require(type(row[k]) is str and row[k] in labels, "label outside vocabulary")
    at = _second(row["at"])
    require(START <= at < END, "outside study")
    source = row["migration_at"]
    elapsed = None if source is None else at - _second(source)
    age = "unknown" if elapsed is None or elapsed < 0 else "fresh" if elapsed <= 90 else "stale"
    require(row["macro"] == (row["macro_reason"] == "approved"), "macro vote disagreement")
    require(row["veto"] != (row["rug"] and row["macro"]), "veto disagreement")
    impact, band = row["impact_kind"], row["band"]
    if impact == "above":
        require(band in {"1to2", "2to5", "5to10", "gt10"}, "above-limit band")
    else:
        require(band == ("le1" if impact == "boundary" else "unknown"), "impact band")
    _money(row)
    return at, age


def _facts(r, age):
    quote, why, inferred = r["quote_reason"], r["macro_reason"], r["inferred"]
    verified = age == "fresh" and all(r[name] for name in PROOFS)
    preliminary = verified and r["migration"] and r["rug"]
    risk = r["rug"] and r["macro"] and not r["veto"]
    unresolved = (
        not verified or r["base"] == "other" or quote in MISSING or why != inferred
        or why in UNCERTAIN or inferred in UNCERTAIN
        or r["impact_kind"] in {"missing", "invalid", "unclear"}
        or r["impact_kind"] != "none" and r["side"] == "unknown"
        or quote == "impact" and r["impact_kind"] == "none"
        or quote == "verified" and not r["quote"] and why != "route_impact")
    return dict(verified=verified, preliminary=preliminary, both_risk=risk,
                approved=preliminary and risk, usable=r["quote"], unresolved=unresolved)


def _label(flags, changed, veto):
    for condition, caption in ((flags["approved"], "approved"), (flags["usable"], "usable"),
                               (flags["unresolved"], "unknown"), (changed, "changed"),
                               (veto, "veto")):
        if condition:
            return caption
    return "review"


def _group(indices, readings, cycles, times):
    """Partition at explicit boundaries. A prior change also blocks a forward join."""
    left = [0]
    for position in range(1, len(indices)):
        a, b = indices[position-1], indices[position]
        both_plain = readings[a]["state"] == readings[b]["state"] == "veto"
        adjacent = cycles[b] - cycles[a] == 1 and 0 < times[b] - times[a] <= 120
        if readings[b]["prior"] != a or not (adjacent and both_plain):
            left.append(position)
    left.append(len(indices))
    groups = []
    for start, end in zip(left, left[1:]):
        block = indices[start:end]
        first = readings[block[0]]
        groups.append(dict(first=block[0], last=block[-1], indices=block, count=len(block),
                           prior=first["prior"], changed=list(first["changed"]), state=first["state"]))
    return groups


def _statistics(groups, members, readings):
    expanded = [i for g in groups for i in g["indices"]]
    require(expanded == members, "lost or reordered original index")
    multi = [g for g in groups if g["count"] > 1]
    grouped = sum(g["count"] for g in multi)
    singles = len(groups) - len(multi)
    require(grouped + singles == len(members), "partition count")
    protected = [i for i in members if readings[i]["state"] != "veto"]
    require(not set(protected).intersection(i for g in multi for i in g["indices"]), "protected row joined")
    return dict(rows=len(members), groups=len(groups), multirow_groups=len(multi),
                members=grouped, singletons=singles, joined=grouped-len(multi),
                repeats=sum(readings[i]["prior"] is not None for i in members),
                changed=sum(bool(readings[i]["changed"]) for i in members),
                quotes=sum(readings[i]["usable"] for i in members),
                approvals=sum(readings[i]["approved"] for i in members),
                row_states=dict(Counter(readings[i]["state"] for i in members)))


def calculate(rows):
    """Independent reconstruction in source order. Does not read or score saved outcomes."""
    path = Path(__file__).resolve().parents[2] / "steps/grouping/Plan.md"
    require(path.resolve()==path and sha256(path.read_bytes()).hexdigest()==PLAN, "plan changed")
    require(type(rows) is list and 0 < len(rows) <= 2048, "nonempty original sequence")
    snapshot, times, cycles, readings, sequences = [], [], [], [], {}
    seen_names, asset_roles, pool_owners, occurrences, instants = set(), set(), {}, set(), set()
    for i, row in enumerate(rows):
        at, age = _parse(row, i)
        asset, pool, cycle = (row[k] for k in ("asset", "pool", "cycle"))
        require(not times or times[-1] <= at and cycles[-1] <= cycle, "chronology")
        require((cycle, asset) not in occurrences and (at, asset) not in instants, "duplicate visit")
        occurrences.add((cycle, asset))
        instants.add((at, asset))
        for identifier in (asset, pool):
            require(identifier in seen_names or identifier == len(seen_names) + 1, "ordinal sequence")
            seen_names.add(identifier)
        require(asset != pool and asset not in pool_owners and pool not in asset_roles
                and pool_owners.setdefault(pool, asset) == asset, "market role changed")
        asset_roles.add(asset)
        key = (asset,pool,row["principal"])
        history = sequences.setdefault(key, [])
        prior = history[-1] if history else None
        delta = []
        if prior is not None:
            old = dict(snapshot[prior],freshness=readings[prior]["freshness"])
            now = dict(row,freshness=age)
            delta = [k for k in ORDER if type(old[k]) != type(now[k]) or old[k] != now[k]]
        flags = _facts(row, age)
        readings.append(dict(i=i, prior=prior, freshness=age, changed=delta, **flags,
                             state=_label(flags, delta, row["veto"])))
        times.append(at)
        cycles.append(cycle)
        history.append(i)
        snapshot.append(row.copy())

    gaps = (times[0]-START, END-times[-1], max((r-l for l,r in zip(times, times[1:])),default=0))
    require(gaps[0] <= 90 and gaps[1] <= 90 and gaps[2] <= 120, "coverage")
    coverage = dict(ok=True,start_gap_s=float(gaps[0]),end_gap_s=float(gaps[1]),max_gap_s=float(gaps[2]))
    indices = list(range(len(rows)))
    groups = _group(indices, readings, cycles, times)
    tracks, details = [], []
    for (asset,pool,nominal), ids in sequences.items():
        filtered = _group(ids, readings, cycles, times)
        identity = dict(asset=asset,pool=pool,principal=nominal)
        tracks.append(dict(**identity,groups=filtered))
        details.append(dict(**identity,**_statistics(filtered, ids, readings)))
    require(sorted(i for t in tracks for g in t["groups"] for i in g["indices"]) == indices,
            "incomplete track reconstruction")
    model = dict(version=1,rows=snapshot,groups=groups,tracks=tracks,
                 totals=dict(rows=len(rows),groups=len(groups),joined=len(rows)-len(groups)))

    def counts(ids):
        return dict(rows=len(ids), markets=len({(rows[i]["asset"], rows[i]["pool"]) for i in ids}),
                    repetitions=sum(readings[i]["prior"] is not None for i in ids),
                    **{k:sum(readings[i][k] for i in ids)
                       for k in ("verified","preliminary","both_risk","approved","usable")})

    approved = [i for i in indices if readings[i]["approved"]]
    chosen = approved[0] if approved else None
    qualification = dict(all=counts(indices),exact50=counts([i for i in indices if rows[i]["principal"]==500000]),
                         first=chosen, qualified=approved,
                         first_50=chosen is not None and rows[chosen]["principal"]==500000,
                         first_usable=chosen is not None and rows[chosen]["quote"],
                         official_credit=0,verified_trades=0,live_authority=False)
    per_key = {k:sum(t[k] for t in details)
               for k in ("rows","groups","multirow_groups","members","singletons","joined",
                         "repeats","changed","quotes","approvals")}
    views = dict(global_view=_statistics(groups,indices,readings), tracks=details, selected_total=per_key)
    return dict(model=model,coverage=coverage,qualification=qualification,views=views,readings=readings)


def verify(independent, candidate_model):
    """After sealing, compare every typed field against a separately supplied model."""
    model = independent["model"]
    require(type(candidate_model) is dict and model.keys() == candidate_model.keys(), "model shape")
    for field in ("version","rows","groups","tracks","totals"):
        require(canonical(model[field]) == canonical(candidate_model[field]), "different " + field)
    require(canonical(model) == canonical(candidate_model), "different model")
    return dict(agree=True,model_sha256=sha256(canonical(model)).hexdigest(),
                fields=["version","rows","groups","tracks","totals"],
                rows=len(model["rows"]),groups=len(model["groups"]),tracks=len(model["tracks"]),
                verified_trades=0,official_credit=0,live_authority=False)
