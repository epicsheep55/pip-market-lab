"""Audit supplied timing paths without inferring any unsupported lot."""
from datetime import datetime, timedelta, timezone
from itertools import product

H = timedelta(hours=1)
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
START = {"full": datetime(2025, 8, 1, tzinfo=timezone.utc),
         "restart": datetime(2026, 8, 1, tzinfo=timezone.utc)}
POLICIES = ("one", "two", "odd", "even")
CASES = tuple(product(START, ("kucoin", "binance"), ("0", "200")))


def stamp(t):
    return t.isoformat(timespec="minutes").replace("+00:00", "Z")


def delay(d, policy):
    return {"one": 1, "two": 2, "odd": 1 + d.day % 2, "even": 2 - d.day % 2}[policy]


def clock(start):
    return [start + i * (6 * H) for i in range((END - start) // (6 * H))]


def forced(d, symbol, through, lag):
    if not symbol:
        return "blank"
    if through is not None and d <= through:
        return "busy"
    if d + (lag + 24) * H >= END:
        return "late"
    return None


def audit(grid, symbols, policy, path, known):
    reviews, sales = path["reviews"], path["sales"]
    halt = path["halt"]
    if bool(halt) != (path["cash"] is None):
        raise ValueError("Invalid cash disclosure at halt")
    through, used = None, set()
    busy = late = stops = occupied = overlap = sold = 0
    halted = False
    for i, d in enumerate(grid):
        key = stamp(d)
        wait = delay(d, policy)
        expected = forced(d, symbols[i], through, wait)
        if halt == key:
            if expected or policy in ("one", "two") or len(reviews) not in (i, i + 1):
                raise ValueError("Halt on a resolved review or continuation past halt")
            if len(reviews) == i + 1:
                r = reviews[i]
                if (r["decision"], r["symbol"], r["lag"]) != (key, symbols[i], str(wait)) or (
                        r["status"] not in ("halt", "unsupported", "missing", "blocked")):
                    raise ValueError("Invalid terminal review")
            halted = True
            break
        if i >= len(reviews):
            raise ValueError("Missing review before end or halt")
        row = reviews[i]
        if (row["decision"], row["symbol"], row["lag"]) != (key, symbols[i], str(wait)):
            raise ValueError("Decision grid, nomination or lag differs")
        state = row["status"]
        if (expected and state != expected) or (not expected and state not in ("close", "open", "bought")):
            raise ValueError("Wrong blank, occupied or truncated review priority")
        busy += state == "busy"
        late += state == "late"
        if state != "bought":
            continue
        if sold >= len(sales):
            raise ValueError("Purchase without recorded sale")
        sale = sales[sold]
        sold += 1
        if (sale["decision"], sale["symbol"], sale["lag"]) != (key, symbols[i], str(wait)):
            raise ValueError("Sale mapped to the wrong review")
        start = d + wait * H
        end = datetime.fromisoformat(sale["exit"])
        if sale["entry"] != stamp(start) or sale["exit"] != stamp(end) or end.minute or end.second or end.microsecond:
            raise ValueError("Invalid purchase or exit hour")
        stop = sale["reason"] == "stop"
        if not (start <= end < END and ((stop and end < start + 24 * H) or
                                       (sale["reason"] == "time" and end == start + 24 * H))):
            raise ValueError("Invalid holding length or stop label")
        if (key, symbols[i], wait, sale["entry"], sale["exit"], sale["reason"]) not in known:
            raise ValueError("Unsupported recorded interval")
        through = end
        stops += stop
        length = (end - start) // H + int(stop)
        occupied += length
        for j in range(length):
            hour = start + j * H
            overlap += hour in used
            used.add(hour)
    if (halt and not halted) or (not halt and len(reviews) != len(grid)) or sold != len(sales):
        raise ValueError("Incomplete or extended prefix, unpaired sale or off-grid halt")
    if overlap or occupied != len(used):
        raise ValueError("Holding hours reused")
    return dict(busy=busy, late=late, stops=stops, occupied_hours=occupied, overlap=overlap)


def analyze(cases, paths):
    if set(cases) != set(CASES) or set(paths) != {(*k, p) for k in CASES for p in POLICIES}:
        raise ValueError("Expected eight case pairs and 32 timing paths")
    grids = {w: clock(start) for w, start in START.items()}
    result = {}
    for window, feed, fee in CASES:
        legs = cases[window, feed, fee]
        grid = grids[window]
        original = [(r["decision"], r["symbol"]) for r in legs[1]["reviews"]]
        if [k for k, _ in original] != [stamp(d) for d in grid] or original != [
                (r["decision"], r["symbol"]) for r in legs[2]["reviews"]]:
            raise ValueError("Source grids or nominations differ")
        known = {(s["decision"], s["symbol"], lag, s["entry"], s["exit"], s["reason"])
                 for w in START for lag in (1, 2) for s in cases[w, feed, fee][lag]["sales"]}
        for policy in POLICIES:
            key = window, feed, fee, policy
            path = paths[key]
            if policy in ("one", "two"):
                control = legs[1 if policy == "one" else 2]
                if [r["status"] for r in path["reviews"]] != [r["status"] for r in control["reviews"]]:
                    raise ValueError("Timing control changed a recorded status")
                columns = ("decision", "symbol", "entry", "exit", "reason")
                if [tuple(s[k] for k in columns) for s in path["sales"]] != [
                        tuple(s[k] for k in columns) for s in control["sales"]]:
                    raise ValueError("Timing control changed a sale interval")
            result["|".join(key)] = audit(grid, [s for _, s in original], policy, path, known)
    return result
