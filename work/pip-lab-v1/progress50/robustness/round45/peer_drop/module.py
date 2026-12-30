"""Count shared ZEC wins inside each full account's own feed and charge."""
from collections import defaultdict
from decimal import Decimal as D, localcontext


def _cash(value):
    return format(value, "f") if value else "0"


def analyze(cases):
    with localcontext() as context:
        context.prec = 60
        entries, endpoints = defaultdict(set), defaultdict(set)
        ledgers = {}
        for key, rows in cases.items():
            rule, window, feed, micro = key
            if window != "full":
                continue
            zec, cash, seen = [], D(8), set()
            for row in rows:
                value = D(row["credit"]) - D(row["debit"])
                if not value.is_finite() or value != D(row["net"]):
                    raise ValueError("Settlement net mismatch")
                cash += value
                if row["symbol"] != "ZEC":
                    continue
                if not row["entry"] or not row["exit"] or row["entry"] in seen:
                    raise ValueError("Missing endpoints or duplicate ZEC entry")
                seen.add(row["entry"])
                entry = (feed, micro, row["entry"])
                endpoint = (*entry, row["exit"])
                zec.append((entry, endpoint, value))
                if value > 0:
                    entries[entry].add(rule)
                    endpoints[endpoint].add(rule)
            ledgers[key] = (zec, cash)

        output = {}
        for key, (zec, cash) in ledgers.items():
            winners = [(entry, endpoint, value) for entry, endpoint, value in zec if value > 0]
            shared = [v for e, _, v in winners if len(entries[e]) > 1]
            exact = [v for _, p, v in winners if len(endpoints[p]) > 1]
            shared_gain = sum(shared, D(0))
            exact_gain = sum(exact, D(0))
            gross_wins = sum((v for _, _, v in winners), D(0))
            zec_net = sum((v for _, _, v in zec), D(0))
            output["|".join(key)] = {
                "zec_n": len(zec), "winners": len(winners),
                "shared_entries": len(shared), "shared_endpoints": len(exact),
                "shared_entry_gain": _cash(shared_gain), "shared_endpoint_gain": _cash(exact_gain),
                "unshared_win_gain": _cash(gross_wins - shared_gain),
                "unshared_endpoint_win_gain": _cash(gross_wins - exact_gain),
                "zec_net": _cash(zec_net),
                "zec_without_shared_entries": _cash(zec_net - shared_gain),
                "zec_without_shared_endpoints": _cash(zec_net - exact_gain),
                "cash_without_shared_entries": _cash(cash - shared_gain),
                "cash_without_shared_endpoints": _cash(cash - exact_gain)}
        return output
