"""Local numbers only. One ID per asset. No price retrieval or execution."""
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
import re

ARMS = ("liquid", "core", "broad")
COSTS = ("gross", "net20", "net50")
FIELDS = {"price": "price_usd", "cap": "market_cap_usd", "volume": "volume_24h_usd",
          "h": "percent_change_1h", "d": "percent_change_24h", "w": "percent_change_7d"}
NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?")

def clean(x, pattern, upper=False):
    if type(x) is str and x.isascii():
        x = x.upper() if upper else x.lower()
        if re.fullmatch(pattern, x):
            return x

def number(value):
    if type(value) not in (int, str, Decimal):
        return None
    raw = str(value)
    if len(raw) > 64 or not NUMBER.fullmatch(raw):
        return None
    d = Decimal(raw)
    if not d:
        return "0"
    if abs(d.adjusted()) > 80 or len(d.as_tuple().digits) > 48 or d.copy_abs() > Decimal("1e80"):
        return None
    result = format(d, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result

def normalize(src, page):
    if type(src) is not dict:
        src = {}
    rank = src.get("rank")
    vals = {k: number(src.get(v)) for k,v in FIELDS.items()}
    # Any explicit restriction takes precedence over a numeric price.
    active = (all(src.get(k, True) is True for k in ("is_active","active"))
              and all(src.get(k, False) is False for k in ("is_delisted","delisted","is_inactive"))
              and src.get("status","active") == "active" and src.get("currency","USD") == "USD")
    return dict(page=page, id=clean(src.get("id"), r"[1-9][0-9]{0,17}"),
                symbol=clean(src.get("symbol"), r"[A-Z0-9][A-Z0-9._-]{0,31}", True),
                slug=clean(src.get("nameid"), r"[a-z0-9][a-z0-9_-]{0,95}"),
                rank=rank if type(rank) is int and 1 <= rank <= 10**8 else None,
                active=active, **vals)

def inspect(rows):
    ids = Counter(r["id"] for r in rows if r["id"])
    ranks = Counter(r["rank"] for r in rows if r["rank"])
    aliases = defaultdict(set)
    for r in rows:
        if r["id"] and r["symbol"]:
            aliases[r["symbol"]].add(r["id"])
    clashes = {s for s,a in aliases.items() if len(a) > 1}
    def reason(r):
        if not all(r[k] for k in ("id","symbol","slug","rank")): return "identity"
        if not r["active"]: return "inactive"
        if ids[r["id"]] != 1: return "duplicate"
        if r["symbol"] in clashes: return "collision"
        if ranks[r["rank"]] != 1: return "rank"
        if r["price"] is None or Fraction(r["price"]) <= 0: return "price"
        return None
    good = {}
    counts = Counter()
    for r in rows:
        problem = reason(r)
        if problem is None:
            good[r["id"]] = r
        else:
            counts[problem] += 1
    return good, counts, dict(raw=len(rows), distinct=len(ids),
        duplicates=sum(n for n in ids.values() if n > 1),
        collisions=sum(r["symbol"] in clashes for r in rows),
        conflicts=sum(n for n in ranks.values() if n > 1))

def screen(rows, complete=True):
    good, counts, metrics = inspect(rows)
    ranking = {arm: [] for arm in ARMS}
    for i,r in good.items():
        if any(r[k] is None for k in FIELDS):
            counts["missing"] += 1
            continue
        cap,v,h,d,w = (Fraction(r[k]) for k in ("cap","volume","h","d","w"))
        if cap < 100_000_000 or v < 10_000_000:
            counts["depth"] += 1
        elif not (0 < h <= 5 and Fraction(1,4) <= d <= 15 and 0 < w <= 60):
            counts["movement"] += 1
        else:
            counts["eligible"] += 1
            key = (-min(168*h,7*d,w), -v,int(i))
            if r["rank"] <= 100:
                ranking["liquid"].append((-v,int(i)))
                ranking["core"].append(key)
            ranking["broad"].append(key)
    picks = {a: [str(t[-1]) for t in sorted(lst)[:5]] if complete else [] for a,lst in ranking.items()}
    return dict(**metrics, counts=dict(counts), picks=picks)

def dollars(x):
    if x is None:
        return None
    n = round(x * 1_000_000)
    return ("-" if n < 0 else "") + "%d.%06d" % divmod(abs(n), 1_000_000)

def amounts(ratio):
    return tuple(620 * (ratio * (10_000-b)/(10_000+b) - 1) for b in (0,20,50))

def money(xs=None):
    return dict(zip(COSTS, (dollars(x) for x in xs))) if xs is not None else dict.fromkeys(COSTS)

def compare(left,right):
    opening = left is not None and left["status"] == "complete"
    closing = right is not None and right["status"] == "complete"
    before = left["rows"] if opening else []
    first = inspect(before)[0]
    last = inspect(right["rows"])[0] if closing else {}
    result = {}
    for arm,ids in screen(before)["picks"].items():
        legs = []
        total = [Fraction()] * 3
        matched = 0
        for i in ids:
            r = first[i]
            s = last.get(i)
            values = None
            if not closing:
                state = "unknown"
            elif not s:
                state = "missing"
            elif any(r[k] != s[k] for k in ("symbol","slug")):
                state = "changed"
            else:
                state = "matched"
                values = amounts(Fraction(s["price"]) / Fraction(r["price"]))
                total = list(map(lambda x,y: x+y,total,values))
                matched += 1
            legs.append(dict(id=i, status=state, **money(values)))
        state = ("unknown" if not opening or not closing else
                 "incomplete" if len(ids) != matched else "observed" if ids else "idle")
        result[arm] = dict(slots=len(ids), priced=matched, state=state, legs=legs,
                           **money(total if state in ("observed","idle") else None))
    return result
