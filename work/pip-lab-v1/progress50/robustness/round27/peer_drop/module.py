"""Concentration of paired net results, with both deletions taken separately."""
from collections import Counter
from decimal import Decimal, localcontext


def _net(row):
    value = Decimal(row["net"])
    if not value.is_finite() or Decimal(row["credit"]) - Decimal(row["debit"]) != value:
        raise ValueError("Invalid after-cost amount")
    return value


def _case(kucoin, binance):
    zero = Decimal(0)
    paired = []
    by_coin = Counter()
    for decision in sorted(kucoin.keys() & binance.keys()):
        k, b = kucoin[decision], binance[decision]
        coin = k["symbol"]
        if not coin or coin != b["symbol"] or k["entry"] != b["entry"]:
            raise ValueError("Inconsistent purchase at a shared decision")
        if k["decision"] != decision or b["decision"] != decision:
            raise ValueError("Decision key mismatch")
        left, right = _net(k), _net(b)
        worse = min(left, right)
        by_coin[coin] += worse
        paired.append((decision, coin, worse, left, right))
    top = min((c for c in by_coin if by_coin[c] > 0),
              key=lambda c: (-by_coin[c], c), default="")
    best, best_decision = min(((-v, d) for d, _, v, _, _ in paired if v > 0),
                              default=(zero, ""))
    floor = sum(by_coin.values(), zero)
    result = {"common": len(paired), "floor": str(floor), "top": top,
              "no_asset": str(floor - by_coin[top]), "removed_asset": str(by_coin[top]),
              "best_decision": best_decision, "removed_sale": str(-best),
              "no_best": str(floor + best)}
    # Keep the very same decisions removed when comparing the two price sources.
    for index, feed in ((3, "kucoin"), (4, "binance")):
        result[feed + "_no_asset"] = str(sum((r[index] for r in paired if r[1] != top), zero))
        result[feed + "_no_best"] = str(sum((r[index] for r in paired if r[0] != best_decision), zero))
    return result


def analyze(cases):
    with localcontext() as context:
        context.prec = 50
        return {"|".join(key): _case(*pair) for key, pair in cases.items()}
