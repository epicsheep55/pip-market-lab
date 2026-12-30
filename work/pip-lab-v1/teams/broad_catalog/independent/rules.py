"""PIP-236. Reconstruct from normalized receipts, never trust supplied picks."""
from collections import defaultdict, Counter
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import re

BOOKS = ("liquid", "core", "broad")
MONEY = ("gross", "net20", "net50")
DEFINITION = set("page id symbol slug rank active price volume cap h d w".split())
RANGES = {"id": r"[1-9][0-9]{0,17}", "symbol": r"[A-Z0-9][A-Z0-9_.-]{0,31}",
          "slug": r"[a-z0-9][a-z0-9_-]{0,95}"}
NUMERIC = ("price", "cap", "volume", "h", "d", "w")
ZERO = Fraction(0)


def require(cond, why):
    if not cond:
        raise ValueError(why)


def number(raw):
    """Preserve every digit. The collector is responsible for null normalization."""
    if raw is None:
        return None
    require(type(raw) is str and len(raw) <= 160 and raw.isascii(), "decimal text")
    try:
        d = Decimal(raw)
    except InvalidOperation as ex:
        raise ValueError("malformed decimal") from ex
    require(d.is_finite() and (not d or Decimal("1e-80") <= d.copy_abs() <= Decimal("1e80")), "decimal bound")
    require(re.fullmatch(r"-?(0|[1-9][0-9]*)(?:\.[0-9]*[1-9])?", raw) and raw != "-0", "decimal shape")
    require(len(raw.lstrip("-").replace(".", "").strip("0")) <= 48, "precision")
    return Fraction(d)


def normal(row):
    """Raise when a receipt did not follow the promised normalized contract."""
    require(type(row) is dict and row.keys() == DEFINITION, "wrong row shape")
    require(type(row["active"]) is bool, "invalid activity flag")
    require(type(row["page"]) is int and 0 <= row["page"] < 20, "page")
    for k, rx in RANGES.items():
        s = row[k]
        require(s is None or (type(s) is str and re.fullmatch(rx, s)), "identity type")
    rank = row["rank"]
    require(rank is None or (type(rank) is int and 0 < rank <= 10**8), "invalid rank")
    return {k: number(v) if k in NUMERIC else v for k, v in row.items()}


def classify(rows):
    """Return the screen plus every independently matched exit row."""
    data = [normal(x) for x in rows]
    ids = defaultdict(list)
    names = defaultdict(set)
    ranks = Counter()
    for r in data:
        if r["id"] is not None:
            ids[r["id"]].append(r)
            if r["symbol"] is not None:
                names[r["symbol"]].add(r["id"])
        if r["rank"] is not None:
            ranks[r["rank"]] += 1
    repeat = {key for key, vals in ids.items() if len(vals) > 1}
    shared = {key for key, vals in names.items() if len(vals) > 1}
    ambiguous = {key for key, n in ranks.items() if n > 1}
    exits = {}

    def label(r):
        i = r["id"]
        if None in (i, r["symbol"], r["slug"], r["rank"]):
            return "identity"
        if not r["active"]:
            return "inactive"
        if i in repeat:
            return "duplicate"
        if r["symbol"] in shared:
            return "collision"
        if r["rank"] in ambiguous:
            return "rank"
        if not r["price"] or r["price"] < 0:
            return "price"
        exits[i] = r
        if any(r[k] is None for k in NUMERIC):
            return "missing"
        if r["cap"] < 10**8 or r["volume"] < 10**7:
            return "depth"
        if 0 < r["h"] <= 5 and Fraction(1, 4) <= r["d"] <= 15 and 0 < r["w"] <= 60:
            return "eligible"
        return "movement"

    labels = [label(r) for r in data]
    passing = [r for r, why in zip(data, labels, strict=True) if why == "eligible"]
    # Stable passes first sort ties by numeric ID, then by volume.
    passing.sort(key=lambda row: int(row["id"]))
    passing.sort(key=lambda row: row["volume"], reverse=True)
    liquid = [x["id"] for x in passing if x["rank"] <= 100][:5]
    passing.sort(key=lambda row: min(168*row["h"], 7*row["d"], row["w"]), reverse=True)
    core = [x["id"] for x in passing if x["rank"] <= 100][:5]
    broad = [x["id"] for x in passing[:5]]
    info = {
        "raw": len(data), "distinct": len(ids), "duplicates": sum(len(ids[k]) for k in repeat),
        "collisions": sum(r["symbol"] in shared for r in data),
        "conflicts": sum(ranks[k] for k in ambiguous), "counts": dict(Counter(labels)),
        "picks": {"liquid": liquid, "core": core, "broad": broad},
    }
    return info, exits


def screen(rows, complete=True):
    computed, _ = classify(rows)
    if not complete:
        computed["picks"] = {k: [] for k in BOOKS}
    return computed


def report(dollars):
    # Fraction rounding to a whole millionth is exact and uses ties-to-even.
    units = round(dollars * 10**6)
    integer, rest = divmod(abs(units), 10**6)
    return ("-" if units < 0 else "") + str(integer) + f".{rest:06d}"


def amounts(net=None):
    return dict.fromkeys(MONEY) if net is None else {
        name: report(x) for name, x in zip(MONEY, net, strict=True)
    }


def results(a, z):
    """Buy for $620 including friction, then sell all those units."""
    return tuple(620 * 10000 / ((10000 + charge)*a) * z * (10000-charge) / 10000 - 620
                 for charge in (0, 20, 50))


def compare(left, right):
    start = left is not None and left["status"] == "complete"
    end = right is not None and right["status"] == "complete"
    if start:
        initial, first = classify(left["rows"])
    if end:
        _, last = classify(right["rows"])
    answer = {}
    for k in BOOKS:
        ids = initial["picks"][k] if start else []
        legs = []
        total = [ZERO, ZERO, ZERO]
        priced = 0
        for i in ids:
            original = first[i]
            current = last.get(i) if end else None
            net = None
            if not end:
                status = "unknown"
            elif not current:
                status = "missing"
            elif any(original[part] != current[part] for part in ("symbol", "slug")):
                status = "changed"
            else:
                status = "matched"
                net = results(original["price"], current["price"])
                total = [x+y for x, y in zip(total, net, strict=True)]
                priced += 1
            legs.append({"id": i, "status": status, **amounts(net)})
        state = ("unknown" if not (start and end) else "incomplete" if len(ids) != priced
                 else "observed" if priced else "idle")
        answer[k] = {
            "slots": len(ids), "priced": priced, "state": state,
            **amounts(total if state in ("observed", "idle") else None), "legs": legs
        }
    return answer
