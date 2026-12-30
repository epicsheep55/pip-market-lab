"""Post-release only. Read two settled daily ledgers, never replay a trade.

From the project root use Python 3.12 -B with --released FOLDER, where FOLDER
is the new study's directory under progress50. The old control is source/.
Shares describe funded entries or dollars turned over. Positive contribution
share uses only positive aggregate symbol nets in the denominator. Removing
the largest contribution leaves all other recorded trades unchanged.
"""
import argparse
import csv
import hashlib
import json
from decimal import Decimal as D, localcontext
from itertools import product
from pathlib import Path


OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), (0, 200)))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(folder, receipt, digest):
    data = (folder / receipt).read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, receipt)
    items = json.loads(data)["files"]
    require(set(items) == {"Accounts.csv", "Sales.csv", "Reviews.csv"}, "release files")
    for name, expected in items.items():
        with (folder / name).open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, name)


def selected(folder, name):
    with (folder / name).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("mode", "daily") != "daily":
                continue
            feed = row.get("feed") or row.get("source") or row.get("execution")
            require(feed in ("kucoin", "binance"), "unknown feed")
            if row.get("signal", feed) != feed or row.get("execution", feed) != feed:
                continue
            case = row["window"], feed, int(row["micro"])
            if case in CASES:
                yield case, row


def share(value, whole):
    return (D(value) * 100 / whole).quantize(D("0.000001")) if whole else ""


def leader(totals):
    # SYMBOLS is alphabetical, so an exact tie selects its first symbol.
    key = max(SYMBOLS, key=totals.get)
    return (key, totals[key]) if totals[key] > 0 else ("", D(0))


def summarize(folder):
    accounts = {}
    for case, row in selected(folder, "Accounts.csv"):
        require(case not in accounts, ("duplicate account", case))
        require(int(row["missing"]) == int(row["unresolved"]) == 0, ("incomplete", case))
        require(not row.get("problem") and D(row.get("outstanding_debit", "0")) == 0, ("unresolved", case))
        accounts[case] = row
    require(set(accounts) == set(CASES), "expected eight complete accounts")
    ledger = {case: {} for case in CASES}
    for case, row in selected(folder, "Sales.csv"):
        require(row["entry"] and row["entry"] not in ledger[case], ("duplicate entry", case))
        require(row["symbol"] in SYMBOLS and row["exit"], ("invalid sale", case))
        require(int(row.get("extended", "0")) == 0, "extended exit")
        ledger[case][row["entry"]] = row

    summaries, detail = {}, []
    for case, rows in ledger.items():
        account = accounts[case]
        require(int(account["sales"]) == len(rows), ("sale count", case))
        counts = dict.fromkeys(SYMBOLS, 0)
        debits = dict.fromkeys(SYMBOLS, D(0))
        net = dict.fromkeys(SYMBOLS, D(0))
        cash = D(8)
        for entry in sorted(rows):
            row = rows[entry]
            symbol = row["symbol"]
            debit, credit = D(row["debit"]), D(row["credit"])
            gain = credit - debit
            require(D(".42") <= debit <= D(".62") and gain == D(row["net"]), ("money", case, entry))
            cash += gain
            require(cash == D(row["settled"]), ("settlement", case, entry))
            counts[symbol] += 1
            debits[symbol] += debit
            net[symbol] += gain
        total = sum(debits.values())
        require(cash == D(account["cash"]) == 8 + sum(net.values()), ("cash", case))
        frequent, n = leader(counts)
        expensive, dollars = leader(debits)
        top, contribution = leader(net)
        require(account["top"] == top, ("top coin", case))
        positive = sum(max(D(0), x) for x in net.values())
        remainder = cash - 8 - contribution
        require(D(account["no_asset"]) == 8 + remainder, ("without strongest coin", case))
        summaries[case] = dict(
            tickets=len(rows), debit_usd=total, ticket_leader=frequent,
            max_ticket_pct=share(n, len(rows)), debit_leader=expensive,
            max_debit_pct=share(dollars, total), net_usd=cash - 8,
            strongest_coin=top, strongest_net_usd=contribution,
            share_of_positive_coin_nets_pct=share(contribution, positive),
            net_without_strongest_usd=remainder,
            positive_only_with_strongest=int(cash > 8 and remainder <= 0),
        )
        for symbol in SYMBOLS:
            detail.append(dict(window=case[0], feed=case[1], micro=case[2], symbol=symbol,
                               tickets=counts[symbol], ticket_pct=share(counts[symbol], len(rows)),
                               debit_usd=debits[symbol], debit_pct=share(debits[symbol], total),
                               net_usd=net[symbol]))
    return summaries, detail


def write(name, rows):
    with (OUT / name).open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def compare(folder):
    verify(ROOT / "source", "Receipt.json", "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9")
    verify(folder, "Agreement.json", "06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9")
    old, old_detail = summarize(ROOT / "source")
    new, new_detail = summarize(folder)
    for case, account in selected(folder, "Accounts.csv"):
        require(D(account["control"]) == 8 + old[case]["net_usd"], ("matched control", case))
    pairs = []
    for case in CASES:
        pair = dict(window=case[0], feed=case[1], micro=case[2])
        for field in old[case]:
            pair["old_" + field] = old[case][field]
            pair["new_" + field] = new[case][field]
        pairs.append(pair)
    by_coin = [dict(study=label, **row) for label, data in (("old", old_detail), ("new", new_detail))
               for row in data]
    require(len(pairs) == 8 and len(by_coin) == 112, "incomplete comparison")
    require(not any((OUT / f).exists() for f in ("Pairs.csv", "Coins.csv")), "outputs already exist")
    write("Pairs.csv", pairs)
    write("Coins.csv", by_coin)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--released", required=True, type=Path)
    study = (ROOT / cli.parse_args().released).resolve()
    require(study.is_relative_to(ROOT) and study != ROOT / "source", "expected a new study under progress50")
    with localcontext() as context:
        context.prec = 80
        compare(study)
