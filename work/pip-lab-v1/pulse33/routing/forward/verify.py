"""Independent study 600 opening check. Python 3.12 stdlib. No later observation."""
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


CORE = frozenset("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
PANEL = CORE | {"SPY", "TEVA", "VNQ"}
SLOTS = {"a1": ("18:30","18:15"), "b1": ("19:02","18:47"), "c1": ("20:32","20:17")}
RULES = {"Plan.md":"9d92f87212ea5afd0cb06aa8c38124ff3e422dfba3a96b186ca3a5670a091c9e",
         "Terms.md":"a66b66c6f7fbc3066b1c9f90cbbe54abe703bd4113e20559d3d5e55d72fa41a7"}
SECOND = 10**9
STAMP = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|\+00:00)")


def need(ok):
    if not ok:
        raise ValueError("Invalid evidence")


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs))
    return obj


def ns(text):
    m = STAMP.fullmatch(text) if type(text) is str else None
    need(m)
    t = datetime.fromisoformat(m[1])
    return ((t.toordinal()*86400 + t.hour*3600 + t.minute*60 + t.second)*SECOND
            + int((m[2] or "").ljust(9, "0")))


def issuer(symbol):
    return "GOOG" if symbol == "GOOGL" else symbol


def clocks(packet, slot):
    opening, earliest = (ns("2026-12-30T"+t+":00Z") for t in SLOTS[slot])
    start, check, provider, read, request, seen = (
        ns(packet[k]) for k in ("started","checked","provider","news_seen","requested","seen"))
    need(packet["open"] is True and packet["screen"]["open"] is True)
    need(opening <= start <= check <= read <= request <= seen < opening+120*SECOND)
    need(abs(check-provider) <= 30*SECOND and 0 <= seen-provider <= 30*SECOND)
    return earliest, read, seen


def stories(page, earliest, received):
    need(type(page) is dict and set(page)=={"news","more"} and page["more"] is False)
    rows = page["news"]
    need(type(rows) is list and len(rows)<50)
    blocked, groups = set(), {}
    for r in rows:
        need(type(r) is dict and set(r)=={"id","created_at","updated_at","symbols","source"})
        key, source, tags = r["id"], r["source"], r["symbols"]
        need(type(key) is int and 0 < key < 2**63 and source in ("fiscal.ai","benzinga"))
        need(type(tags) is list and 1 <= len(tags) <= 256)
        need(all(type(s) is str and re.fullmatch(r"[A-Z0-9.:-]{1,18}", s) for s in tags))
        names = frozenset(tags)
        pub, rev = ns(r["created_at"]), ns(r["updated_at"])
        need(ns("1970-01-01T00:00:00Z") < pub <= rev <= received)
        origin, revisions = groups.setdefault(key, ((source,pub),{}))
        need(origin == (source,pub) and revisions.setdefault(rev,names) == names)
        if rev >= earliest:  # also includes every in-window publication
            blocked.update(issuer(s) for s in names & CORE)
    fresh = []
    for (_, pub), versions in groups.values():
        if pub >= earliest:
            last = max(versions)
            fresh.append((pub,last,versions[last]))
    return fresh, blocked


def price(number):
    need(type(number) in (Decimal,str,int))
    if type(number) is str:
        need(re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,10})?", number))
    d = Decimal(number)
    need(d.is_finite() and Decimal("0.000001") <= d <= 10**7 and d.as_tuple().exponent >= -10)
    return Fraction(d)


def prices(packet, seen):
    """Keep screen failures final. Recheck clocks, sizes and spreads on passing core rows."""
    quotes = packet["quote_page"]["quotes"]
    rows = packet["screen"]["rows"]
    need(type(quotes) is dict and set(quotes) <= PANEL)
    need(type(rows) is list and len(rows)==len(PANEL))
    found, used = {}, set()
    for row in rows:
        s = row["symbol"]
        need(s in PANEL and s not in used and type(row["status"]) is str and row["status"])
        used.add(s)
        if row["status"] != "research price" or s not in CORE:
            continue
        raw = quotes[s]
        at = ns(row["source_utc"])
        need(ns(raw["t"])==at and 0 <= seen-at <= 5*SECOND)
        need(raw["c"]==["R"] and raw["z"]=="C")
        need(all(type(raw[k]) is int and raw[k]>=1 for k in ("bs","as")))
        bid, ask = price(row["bid"]), price(row["ask"])
        need((price(raw["bp"]),price(raw["ap"]))==(bid,ask) and bid <= ask)
        spread = 2*(ask-bid)/(ask+bid)
        need(spread <= Fraction(25,10_000))
        found[s] = at, spread
    return found


def choose(fresh, blocked, quotes):
    options = []
    for pub, revision, tags in fresh:
        if tags <= CORE and len({issuer(s) for s in tags}) == 1:
            for s in tags & quotes.keys():
                at, spread = quotes[s]
                if at >= revision:
                    options.append((-pub,spread,s))
    if not options:
        return None, None, "no_candidate"
    _, gap, selected = min(options)
    matches = [(abs(spread-gap), s) for s,(_,spread) in quotes.items()
               if issuer(s) != issuer(selected) and issuer(s) not in blocked]
    if not matches:
        return None, None, "no_control"
    return selected, min(matches)[1], "paired"


def verify(raw, slot):
    """Raw bytes in, sanitized match result out. An unavailable slot is never a match."""
    need(type(slot) is str and slot in SLOTS)
    out = dict(research_only=True,orders=0,slot=slot,news=None,control=None,agrees=None,
               state="invalid_packet",fresh_ids=None)
    try:
        need(type(raw) is bytes and 2 <= len(raw) <= 2_000_000)
        packet = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_float=Decimal,
                            parse_constant=lambda _: need(False))
        need(type(packet) is dict and packet["slot"]==slot and packet["research_only"] is True)
        need(type(packet["orders"]) is int and packet["orders"]==0)
        if "unavailable" in packet:
            out["state"] = "unavailable"
            return out
        out["state"]="invalid_clocks"
        earliest, read, seen = clocks(packet,slot)
        out["state"]="held_news"
        articles, blocked = stories(packet["news_page"], earliest, read)
        out["fresh_ids"]=len(articles)
        out["state"]="invalid_screen"
        offered = prices(packet,seen)
        out["news"], out["control"], out["state"] = choose(articles,blocked,offered)
    except (ValueError,TypeError,KeyError,ArithmeticError,RecursionError):
        if out["state"]=="invalid_packet":
            return out
    # Published selection never enters the independent decision.
    reported = packet.get("selection")
    out["agrees"] = (type(reported) is dict and all(
        field in reported and reported[field] == out[field] for field in ("news","control")))
    return out


def read_slot(slot):
    need(slot in SLOTS)
    root = Path(__file__).resolve().parents[2]/"operator"/"paper"/"forward"
    for name, pin in RULES.items():
        need(sha256((root/name).read_bytes()).hexdigest()==pin)
    path = root/(slot+".json")
    if not path.is_file():
        return dict(research_only=True,orders=0,slot=slot,state="missing",agrees=None,
                    fresh_ids=None,news=None,control=None)
    need(not path.is_symlink() and path.stat().st_size<=2_000_000)
    raw=path.read_bytes()
    return verify(raw,slot) | {"sha256":sha256(raw).hexdigest()}


if __name__=="__main__":
    if len(sys.argv)!=2 or sys.argv[1] not in SLOTS:
        raise SystemExit("Choose a1, b1 or c1.")
    report = read_slot(sys.argv[1])
    print(json.dumps(report,sort_keys=True))
    if report["agrees"] is not True or report["state"].startswith("invalid"):
        raise SystemExit(1)
