"""Standalone census of retained stock evidence. No desk engine or timeline imports."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
import json

LAB = Path(__file__).resolve().parents[2]
STAMP = "2026-12-30T16:10:00Z"
TEAMS = ("costs", "dataset", "execution", "opportunity", "robustness")
ROLES = "identity source clock event business status session macro relative liquidity cost risk".split()
WINDOWS = {
    "US": ("2026-12-31T14:30:00Z", "2026-12-31T21:00:00Z", "regular_core_open"),
    "IL": ("2026-12-31T07:59:00Z", "2026-12-31T15:30:00Z", "earliest_share_auction_bound")
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def parse(file):
    return json.loads((LAB / file).read_bytes())


def observed(s):
    t = datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")
    require(t.isoformat()+"Z" == s and s <= STAMP, "Future observation")
    return t


def reconstruct():
    snapshot = parse("world33/operator/Listings.json")
    cut = observed(snapshot["generated_utc"])
    inventory = {}
    for x in snapshot["rows"]:
        country = x["country"]
        if country not in WINDOWS:
            continue
        identity = x["figi"] if country == "IL" else x["issuer_id"]
        if not identity:
            continue
        key = country, x["venue"], x["symbol"], identity
        require(key not in inventory, "Ambiguous listing")
        inventory[key] = x
    cal = {r["issuer"]: r for r in parse("news33/costs/Calendar.json")}
    documents = [e for team in TEAMS for e in parse("news33/" + team + "/Events.json")]
    index = {e["id"]: e for e in documents}
    require(len(index) == len(documents) and not any(e["supersedes"] for e in documents),
            "This census only covers the fixed, uncorrected source ledgers")
    events = defaultdict(list)
    macro = {}
    for e in documents:
        seen = observed(e["seen_utc"])
        require(cut < seen and date.fromisoformat(e["published_date"]) <= seen.date(), "Time")
        if e["published_utc"]:
            require(observed(e["published_utc"]) <= seen, "Release before receipt")
        if not e["listings"]:
            require(e["category"] == "macro" and e["issuer"] not in macro, "Context")
            macro[e["issuer"]] = e
        for rec in e["listings"]:
            k = tuple(rec[i] for i in ("country", "venue", "symbol", "instrument_id"))
            require(e["category"] != "macro" and k in inventory and e["id"] not in events[k], "Key")
            events[k].append(e["id"])
    cases = {}
    states = Counter()
    authorities = {"US": "Federal Reserve", "IL": "Bank of Israel"}
    for k, refs in events.items():
        country, venue, symbol, identifier = k
        row = inventory[k]
        authority = authorities[country]
        docs = sorted((index[i] for i in refs), key=lambda d: d["published_date"], reverse=True)
        require(len({e["published_date"] for e in docs}) == len(docs), "Unresolved date tie")
        latest = docs[0]
        age = (observed(STAMP).date() - date.fromisoformat(latest["published_date"])).days
        need_at = max([cut, observed(cal[authority]["seen_utc"]), observed(macro[authority]["seen_utc"])]
                      + [observed(d["seen_utc"]) for d in docs])
        a, b, basis = WINDOWS[country]
        require(need_at <= observed(STAMP) < datetime.strptime(a, "%Y-%m-%dT%H:%M:%SZ")
                and a < b, "Window before evidence")
        require((cal[authority]["meeting_start"] or cal[authority]["announcement_date"]) > STAMP[:10],
                "Expired calendar")
        categories = {d["category"] for d in docs}
        halt = "halt" in categories
        security = row["kind"] in {"adr", "common", "reit"}
        stage = ("risk_hold" if halt or not security else
                 "investigate" if age < 7 else "context" if age < 90 else "archive")
        business = (bool(row.get("revenue_period")) and Decimal(row.get("revenue_usd") or 0) > 0
                    or "earnings" not in categories and row.get("industry_basis") == "filing"
                    and bool(row.get("sector")))
        checks = dict.fromkeys(ROLES, "gap")
        checks.update(identity="checked" if security else "stop",
                      source="context" if categories & {"filing", "halt"} else "checked",
                      clock="checked" if latest["published_utc"] else "context",
                      event="stop" if halt else "checked" if age < 7 else "context",
                      business="context" if business else "gap",
                      status="stop" if halt else "gap", session="checked", macro="context",
                      risk="stop" if halt else "gap")
        states.update(checks.values())
        label = "/".join(k[:3])
        require(label not in cases, "Ambiguous summary label")
        cases[label] = dict(identifier=identifier, age=age, kind=row["kind"], issuer=latest["issuer"],
                            stage=stage, docs=[e["id"] for e in docs], checks=checks,
                            last_required_receipt=need_at.isoformat()+"Z", boundary=[a, b, basis])
    counts = dict(disclosures=len(documents), company_disclosures=len(documents)-len(macro),
                  named_companies=len({d["issuer"] for d in documents if d["listings"]}),
                  contextual=len(macro), timed=sum(d["published_utc"] is not None for d in documents),
                  urls=len({d["url"] for d in documents}), associations=sum(map(len,events.values())),
                  listings=len(cases), countries=dict(Counter(k[0] for k in events)),
                  stages=dict(Counter(c["stage"] for c in cases.values())), checks=states.total(),
                  states=dict(states), roles=len(ROLES))
    return dict(asof=STAMP, summary=counts, cases=cases, events=index)
