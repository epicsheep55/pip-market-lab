"""Identify PIP-336 trades in PIP-337 and reconstruct each unchanged daily control."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import product


START = {"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}
FEEDS = ("kucoin", "binance")
CHARGES = ("0", "200")
CASES = tuple(product(START, FEEDS, CHARGES))
HOUR = timedelta(hours=1)
END = datetime(2026, 12, 1)
TERMS = "symbol entry exit reason units buy sell debit credit net gross".split()
# Recorded in robustness/round29/Prices.json and ideas/round29/Release.json.
DIGESTS = (
    "058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e",
    "42effa372b3de7a5a32959b4e7c5c155897461485eb52af26fd07bfacdfbbd24",
    "6541a72f2255dcc22fc29876a6564e887ebf09ba39c8c358f9bffef7654db4f1",
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_source(rows, digest):
    require(rows and all(isinstance(v, str) for r in rows for v in r.values()),
            "missing or malformed source")
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    require(sha256(buf.getvalue().encode("utf-8")).hexdigest() == digest,
            "source differs from published receipt")


def hour(value):
    t = datetime.fromisoformat(value).replace(tzinfo=None)
    require(t.isoformat(timespec="minutes") + "Z" == value and t.minute == 0, "off-hour time")
    return t


def check_terms(row):
    decision = hour(row["decision"])
    require(decision.hour % 6 == 0 and row["decision"] >= START["full"]
            and decision + 25 * HOUR < END, "outside daily clock")
    if row["status"] in ("open", "close"):
        require(not any(row[f] for f in TERMS[1:]), "sale on refused review")
        return
    require(row["status"] == "ok" and all(row[f] for f in TERMS), "missing eligible terms")
    entry, exit_time = hour(row["entry"]), hour(row["exit"])
    require(entry == decision + HOUR, "invalid entry")
    require((row["reason"] == "time" and exit_time == entry + 24 * HOUR)
            or (row["reason"] == "stop" and entry <= exit_time < entry + 24 * HOUR),
            "invalid daily exit")
    units, buy, sell, debit, credit, net, gross = (D(row[f]) for f in TERMS[4:])
    fee = D(row["micro"]) / 1_000_000
    require(min(units, buy, sell, credit) > 0 and D(".42") <= units * buy < debit <= D(".62"),
            "invalid principal or debit")
    require(debit == units * buy * D("1.001") + fee and credit == units * sell * D(".999") - fee
            and net == credit - debit <= gross, "different fees or cash flow")


def compare(account, trades, eligible):
    require(account["missing"] == account["unresolved"] == "0"
            and not account["problem"] and D(account["outstanding_debit"]) == 0,
            "unresolved peer account")
    require(len(trades) == int(account["sales"]) > 0, "peer count differs")
    cash = D(8)
    prior = ""
    minimum = cash
    largest = D(0)
    total_gross = D(0)
    for trade in trades:
        when = trade["decision"]
        require(when > prior and when in eligible, "unavailable or overlapping peer sale")
        item = eligible[when]
        require(all(trade[f] == item[f] for f in TERMS), "peer sale differs from appointment")
        debit = D(trade["debit"])
        require(min(D(".62"), cash / 10) == D(trade["cap"]) == D(".62") >= debit,
                "appointment requires resizing")
        minimum = min(minimum, cash)
        largest = max(largest, debit)
        cash += D(trade["credit"]) - debit
        require(cash == D(trade["settled"]), "peer settlement mismatch")
        total_gross += D(trade["gross"])
        prior = trade["exit"]
    require(cash == D(account["remaining_cash"]) == D(account["cash"]) and
            total_gross == D(account["gross"]) and total_gross + 8 - cash == D(account["cost"]),
            "peer account mismatch")
    control = D(8)
    prior = ""
    count = 0
    for when in sorted(eligible):
        if when > prior:
            require(control >= D("6.20"), "control needs resized lot")
            control += D(eligible[when]["net"])
            prior = eligible[when]["exit"]
            count += 1
    require(control == D(account["control"]), "changed daily control")
    return dict(count=len(trades), eligible=len(eligible), daily_count=count, daily_cash=str(control),
                peer_cash=str(cash), minimum_cash_before=str(minimum), maximum_debit=str(largest),
                missing=0, unresolved=0)


def analyze(opportunities, accounts, sales):
    for rows, digest in zip((opportunities, accounts, sales), DIGESTS):
        verify_source(rows, digest)
    offers = {case: {} for case in product(FEEDS, CHARGES)}
    for row in opportunities:
        key, when = (row["feed"], row["micro"]), row["decision"]
        require(key in offers and when not in offers[key], "unknown or duplicate appointment")
        check_terms(row)
        offers[key][when] = row
    peers = {}
    grouped = {case: [] for case in CASES}
    for account in accounts:
        key = account["window"], account["feed"], account["micro"]
        require(key in grouped and key not in peers, "unknown or duplicate account")
        peers[key] = account
    require(peers.keys() == grouped.keys(), "incomplete accounts")
    for trade in sales:
        key = trade["window"], trade["feed"], trade["micro"]
        require(key in grouped, "unknown peer sale")
        grouped[key].append(trade)
    result = {}
    for case, trades in grouped.items():
        window, feed, micro = case
        require(len(trades) == (97 if window == "full" else 14), "wrong count for window")
        eligible = {t: r for t, r in offers[feed, micro].items()
                    if r["status"] == "ok" and t >= START[window]}
        result["|".join(case)] = compare(peers[case], trades, eligible)
    return result
