"""Offline receipts and synthetic date, ratio and paired-rank controls."""
from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal as D, ROUND_HALF_UP
from email.utils import parsedate_to_datetime
from pathlib import Path
import json
import re


HERE = Path(__file__).resolve().parent
DAY = "2026-12-30"
SOURCE = "synthetic"
UNIVERSE = "illustrative US primary stocks"
SIDES = ("gainers", "losers")
N = 3


def require(ok):
    if not ok:
        raise ValueError("invalid evidence")


def clock(label):
    require(type(label) is str and re.fullmatch(DAY+r"T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", label)
            and DAY+"T14:30:00Z" <= label < DAY+"T21:00:00Z")
    return datetime.fromisoformat(label)


def amount(label):
    require(type(label) is str and re.fullmatch(r"-?(0|[1-9][0-9]{0,8})[.][0-9]{2}", label))
    return D(label)


def complete(report):
    """Illustrative fixed-depth test only. Input assertions cannot establish actual rights."""
    try:
        require(type(report) is dict and set(report) == set(SIDES) |
                {"source", "universe", "basis", "received", "asof", "delay", "free", "anonymous", "permitted"})
        require(all(report[k] is True for k in ("free", "anonymous", "permitted")))
        require((report["source"], report["universe"], report["basis"]) ==
                (SOURCE, UNIVERSE, "prior_regular_close_adjusted"))
        lag = report["delay"]
        cutoff, received = clock(report["asof"]), clock(report["received"])
        require(type(lag) is int and lag in (0, 900, 1200)
                and lag <= (received-cutoff).total_seconds() <= lag+120)
        seen = set()
        for side, direction in zip(SIDES, (1, -1), strict=True):
            rows = report[side]
            require(type(rows) is list and len(rows) == N)
            prior = None
            for rank, row in enumerate(rows, 1):
                require(type(row) is dict and set(row) == {"rank","symbol","asof","trade","source",
                        "country","currency","universe","last","prior","percent"})
                require(type(row["rank"]) is int and row["rank"] == rank)
                require((row["country"], row["currency"], row["source"], row["universe"]) ==
                        ("US", "USD", SOURCE, UNIVERSE) and row["asof"] == report["asof"])
                name = row["symbol"]
                require(type(name) is str and re.fullmatch("[A-Z]{1,5}", name) and name not in seen)
                seen.add(name)
                require(0 <= (cutoff-clock(row["trade"])).total_seconds() <= 120)
                last, base, percent = (amount(row[k]) for k in ("last", "prior", "percent"))
                require(last > 0 and base > 0 and percent*direction > 0
                        and (prior is None or percent*direction < prior*direction))
                require(((last-base)*100/base).quantize(D(".01"), rounding=ROUND_HALF_UP) == percent)
                prior = percent
        return True
    except (ValueError, TypeError, KeyError, ArithmeticError):
        return False


def fixture(delay):
    r = dict(source=SOURCE, universe=UNIVERSE, basis="prior_regular_close_adjusted",
             received=DAY+{0:"T16:02:00Z",900:"T16:15:00Z",1200:"T16:22:00Z"}[delay],
             asof=DAY+"T16:00:00Z", delay=delay, free=True, anonymous=True, permitted=True)
    for side, names, direction in zip(SIDES, ("ABC","DEF"), (1,-1), strict=True):
        r[side] = [dict(symbol="ZZZ"+name, rank=k, country="US", currency="USD", source=SOURCE,
                        universe=UNIVERSE, asof=r["asof"], trade=DAY+"T15:58:00Z", prior="100.00",
                        last=f"{100+direction*(4-k)}.00", percent=f"{direction*(4-k)}.00")
                   for k, name in enumerate(names, 1)]
    return r


def check():
    load = lambda name: json.loads((HERE/(name+".json")).read_bytes())
    for name, status in (("MassiveMovers", 200), ("MassiveAuth", 200), ("FMPGainers", 403), ("Barchart", 202)):
        doc = load(name)
        require(doc["status"] == status and doc["redirect_followed"] is False
                and doc["market_requests"] == 0 and doc["started_utc"] <= doc["completed_utc"])
    names = load("ToolNames")
    require(names["available_name_count"] == 962 and names["connector_invocations"] ==
            names["alpaca_name_count"] == names["movers_name_count"] == 0)
    event, release, feed = map(load, ("vrax/Event", "vrax/Release", "vrax/Feed"))
    require(release["status"] == feed["status"] == load("vrax/IR")["status"] == 200)
    require(parsedate_to_datetime(event["rss_pubDate"]).astimezone(UTC) == datetime.fromisoformat(event["published_utc"])
            and event["published_utc"] < event["as_of_utc"] < feed["completed_utc"] < event["read_utc"]
            and event["read_utc"] == release["completed_utc"] and event["release_url"] == release["url"]
            and event["symbol"] == event["expected_ticker"] == "VRAX" and event["suspension_stayed_pending_hearing"]
            and event["corporate_action_execution_confirmed"] is False)
    # Hypothetical equal economic value. Raw prices alone would suggest a 300% change.
    ratio = D(event["old_shares"])/event["new_shares"]
    require(ratio == 4 and (D(4)/1-1)*100 == 300 and (D(4)/ratio-1)*100 == 0)
    require(all(complete(fixture(delay)) for delay in (0, 900, 1200)))
    r = fixture(0)
    bad = [None, {}, dict(r, gainers=r["gainers"][:2]), dict(r, losers=[]),
           dict(r, gainers=r["gainers"]+[r["gainers"][0]]), dict(r, received=DAY+"T16:02:01Z"),
           dict(r, received=DAY+"T15:59:59Z"), dict(r, received=DAY+"T21:00:00Z"),
           dict(r, delay=True), dict(r, delay=900), dict(r, asof=DAY), dict(r, basis="raw"),
           dict(r, permitted=False), dict(r, free=False), dict(r, anonymous=False), dict(r, anonymous=1)]
    for side in SIDES:
        for changes in (dict(rank=1), dict(rank=True), dict(rank=3), dict(symbol="ZZZA"),
                        dict(source="other"), dict(universe="other"), dict(country="CA"), dict(currency="CAD"),
                        dict(last="0.00"), dict(prior="0.00"), dict(percent=None), dict(percent="0.00"),
                        dict(asof=DAY+"T16:00:01Z"), dict(trade=DAY+"T15:57:59Z"),
                        dict(trade=DAY+"T16:00:01Z"), dict(trade="2026-12-29T16:00:00Z"), dict(trade=DAY)):
            changed = deepcopy(r)
            changed[side][1].update(changes)
            bad.append(changed)
        for index in (0, 2):
            changed = deepcopy(r)
            for key in ("percent", "last"):
                changed[side][index][key], changed[side][1][key] = changed[side][1][key], changed[side][index][key]
            bad.append(changed)
    require(not any(complete(x) for x in bad))
    return dict(documents_requested=4, tool_name_matches=0, issuer_reads=3, market_requests=0,
                eligible_feeds=0, synthetic_complete=3, synthetic_rejected=len(bad), ranking_observed=False)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
