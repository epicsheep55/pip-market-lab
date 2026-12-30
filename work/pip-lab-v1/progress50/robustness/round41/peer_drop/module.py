"""Leave out one peer constituent, with equal weights at both levels."""
from fractions import Fraction as F
from itertools import product


COINS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")


def _omissions(row):
    names = row["peer_symbols"].split()
    if not names or len(names) != len(set(names)) or row["symbol"] in names or not set(names) <= set(COINS):
        raise ValueError("Invalid peer identities")
    peers = {}
    for coin in names:
        term = row["terms"][coin]
        peers[coin] = F(term["credit"]) - F(term["debit"])
    total = sum(peers.values())
    count = len(peers)
    peer = row["peer"]
    if peer != total / count or row["diff"] != row["picked"] - peer:
        raise ValueError("Original peer arithmetic disagrees")
    # A missing key means the omitted coin was not a peer. None means it was the sole peer.
    return {coin: (total - net) / (count - 1) if count > 1 else None for coin, net in peers.items()}


def _summarize(values):
    n, affected, lost, picked, peer = values
    return {"n": n, "affected": affected, "lost": lost,
            "picked": str(picked / n) if n else None,
            "peer": str(peer / n) if n else None,
            "diff": str((picked - peer) / n) if n else None}


def analyze(rows):
    keys = product(("full", "restart"), ("kucoin", "binance"), ("0", "200"),
                   ("00", "06", "12", "18"), ("all", "other"))
    cells = {key: {coin: [0, 0, 0, F(0), F(0)] for coin in COINS} for key in keys}
    for row in rows:
        if row["picked"] is None:
            if row["peer"] is not None or row["diff"] is not None:
                raise ValueError("Partial matched row")
            continue
        changes = _omissions(row)
        windows = ("full", "restart") if row["restart"] == "1" else ("full",)
        cohorts = ("all",) if row["symbol"] == "ZEC" else ("all", "other")
        for window, cohort in product(windows, cohorts):
            cell = cells[window, row["feed"], row["micro"], row["phase"], cohort]
            for coin, stat in cell.items():
                adjusted = changes.get(coin, row["peer"])
                stat[1] += coin in changes
                if adjusted is None:
                    stat[2] += 1
                    continue
                stat[0] += 1
                stat[3] += row["picked"]
                stat[4] += adjusted
    return {"|".join(key): {coin: _summarize(stat) for coin, stat in cell.items()}
            for key, cell in cells.items()}
