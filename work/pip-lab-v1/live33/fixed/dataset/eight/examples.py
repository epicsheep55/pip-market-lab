"""Invented, deterministic examples. No quote source, account or network access."""
import json


def example(name="pair_order"):
    """A new independent object per invocation, including nested fields."""
    if name not in ("pair_order", "pair_build", "no_nomination", "unsupported_40",
                    "unsupported_40_build", "held", "attempted", "attempted_sale",
                    "refused", "refused_sale", "excluded_80", "relabel_50", "relabel_75",
                    "observed_claim", "blocked_sale"):
        raise ValueError("unknown_example")
    build = name in ("pair_build", "unsupported_40_build")
    method, bps = ("build",75) if build else ("order",74)
    key = dict(position=1, slot=1, coin=1, pool=1, method=method)
    obj = dict(key, v=1, origin="synthetic", route="guarded", status="valid_exact_pair",
               tier_bps=750, amount=600000, bps=bps, reason=None, cost=None, entry=None, sale=None)
    if name == "no_nomination":
        obj.update(status="no_nomination", slot=None, coin=None, pool=None, tier_bps=None, amount=None)
        return obj
    if name.startswith("unsupported_40"):
        obj.update(status="unsupported_amount", amount=400000, tier_bps=500, reason="below_floor")
        return obj
    if name == "excluded_80":
        obj.update(status="held_before_pricing", tier_bps=1000, amount=800000, reason="market")
        return obj
    if name == "held":
        obj.update(status="held_before_pricing", reason="market")
        return obj

    def request(kind, amount, nominal=None):
        leg = dict(key, kind=kind, bps=bps, amount=amount)
        quote = None if nominal is None else dict(leg, nominal=nominal,
            minimum=(nominal*(10000-bps)+9999)//10000)
        return dict(leg, quote=quote)

    pending = name in ("attempted", "refused")
    debit = {"relabel_50":500000, "relabel_75":750000}.get(name, 600000)
    obj["entry"] = request("entry", debit, None if pending else 1000000)
    if not pending and name != "blocked_sale":
        lot = obj["entry"]["quote"]["minimum"]
        obj["sale"] = request("sale", lot, None if name in ("attempted_sale","refused_sale") else 3*lot//5)
    if name == "blocked_sale":
        obj.update(status="refused", reason="pair_elapsed")
    elif name in ("attempted","attempted_sale"):
        obj.update(status="attempted")
    elif name in ("refused","refused_sale"):
        obj.update(status="refused", reason="entry_impact" if pending else "exit_wrong_pool")
    else:
        obj["cost"] = "cost_unknown"
    if name == "observed_claim":
        obj["origin"] = "observed"
    return obj


def encoded(name="pair_order"):
    return (json.dumps(example(name), sort_keys=True, ensure_ascii=True, allow_nan=False,
                       separators=(",",":"))+"\n").encode("ascii")
