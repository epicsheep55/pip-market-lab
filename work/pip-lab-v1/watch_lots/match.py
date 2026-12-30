"""Public reference evidence. No app import, no balances or accounts, no external calls."""
from __future__ import annotations

import collections
import hashlib
import json
import math
from fractions import Fraction as F

NAMES = set("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF".split())
VETO = ("RUG_GUARD", "MACRO_CHIEF")
DECLINES = {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
# Only public, well-known mint and program constants are used.
NATIVE = "So11111111111111111111111111111111111111112"
STABLE = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
PROGRAMS = ("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")
GOALS = {420000: "at_floor", 620000: "at_middle", 820000: "at_cap"}
PRIMARY = "tie absent backwards unpriced mistimed unknown_scale scale_conflict smaller larger exact".split()
KEYS = ("starts matched_tier at_floor at_middle at_cap at_other same_input not_larger_input bounded "
        "positive exact_tier exact_fit exact_guard").split() + PRIMARY
SUPPLEMENT = ("at_50 at_75 exact_at_42 exact_at_62 exact_at_82 exact_other exact_at_42_goal exact_at_62_goal "
              "also_reverse_clock lower_back equal_back higher_back equal_input lower_input "
              "changed_route no_full later_invalid idle_82_at_cap").split()


def need(ok, why="invariant"):
    if not ok:
        raise ValueError(why)


def enc(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def number(v, lo=0, hi=1e20):
    return type(v) in (int, float) and math.isfinite(v) and lo <= v <= hi


def frac(v):
    return F(str(v))


def fresh(t, at, allowed):
    return number(t) and 0 <= at - frac(t) <= allowed


def text_field(v):
    return type(v) is str and 1 <= len(v) <= 128 and bool(v.strip())


def canonical(value):
    symbols = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    if type(value) is not str or not 32 <= len(value) <= 44:
        return False
    decoded = 0
    for digit in value:
        if digit not in symbols:
            return False
        decoded = decoded * 58 + symbols.index(digit)
    return len(value) - len(value.lstrip("1")) + (decoded.bit_length() + 7)//8 == 32


def tier(c):
    calm = (number(c.get("btc_change_pct"), -2, 100) and number(c.get("sol_change_pct"), -3, 100)
            and number(c.get("volatility_pct"), 0, 12))
    if calm and number(c.get("liquidity_usd"), 100000) and number(c.get("whale_wallets"), 3):
        return 820000
    return 620000 if calm and number(c.get("liquidity_usd"), 50000) else 420000


def quality(v, c, at):
    if c.get("quote_full") is not True:
        return "no_full"
    a, b = c.get("quote_at"), c.get("exit_quote_at")
    ok = (v.get("quote_coverage") is True and c.get("quote_status") == "verified" and "quote_usdc_price" in c and c["quote_usdc_price"] is None
          and c.get("quote_pool") == c.get("pair") and c.get("quote_mint_in_scope") == c.get("mint")
          and c.get("dex_id") == "pumpswap" and c.get("quote_mint") in (NATIVE, STABLE)
          and c.get("token_program") in PROGRAMS and c.get("mint") not in (NATIVE, STABLE)
          and c.get("pair") not in (c.get("mint"), NATIVE, STABLE)
          and all(type(c.get(k)) is int and 0 < c[k] < 2**64
                  for k in ("entry_quote_raw", "tokens_quote_raw", "return_quote_raw"))
          and type(v.get("plan")) is dict and number(v.get("amount"), .000001, 1) and
          number(v["plan"].get("amount"), .000001, 1) and v["amount"] == v["plan"]["amount"]
          and frac(v["amount"]) * 1000000 == c["entry_quote_raw"] and number(c.get("impact_pct"), 0, 1)
          and fresh(a, at, 60) and fresh(b, at, 60) and 0 <= frac(b) - frac(a) <= 12)
    return "usable" if ok else "later_invalid"


def parse(v, start):
    need(v.get("mode") == "live" and v.get("source") == "live" and v.get("event") == "skip"
         and v.get("reference_only") is True and v.get("entered") is False and v.get("approved") is False
         and v.get("roster") == "flip12-v1" and v.get("faults") == [], "incompatible_record")
    need(type(v.get("cycle")) is int and v["cycle"] > 0 and number(v.get("at"), 1), "invalid_time")
    c, votes = v["evidence"], v["votes"]
    need(type(c) is dict and sha(enc(c)) == v["evidence_hash"] and c["source"] == "live"
         and all(c[k] == v[k] for k in ("symbol", "mint", "price"))
         and text_field(c.get("symbol")) and canonical(c.get("mint")) and canonical(c.get("pair"))
         and v.get("token_program") == dict(zip(PROGRAMS,("SPL","Token-2022"))).get(c.get("token_program"),"unknown")
         and type(v.get("quote_coverage")) is bool and type(v.get("migration_coverage")) is bool
         and number(v["price"], 1e-20) and number(c["price"], 1e-20), "evidence")
    need(type(votes) is list and len(votes) == 12 and all(type(x) is dict and
         set(x) == {"agent", "vote", "confidence", "reason"} and x["vote"] in ("YES","NO")
         and type(x["confidence"]) is int and 0 <= x["confidence"] <= 100 and type(x["reason"]) is str
         and x["reason"].strip() and len(x["reason"]) <= 512 for x in votes)
         and {x["agent"] for x in votes} == NAMES, "ballots")
    yes = {x["agent"] for x in votes if x["vote"] == "YES"}
    need(type(v["yes"]) is int and len(yes) == v["yes"] and not DECLINES & yes
         and [x for x in VETO if x not in yes] == v["vetoes"], "tally")
    at = frac(v["at"])
    need(0 <= at - start < 7200)
    guard = bool({"MIGRATION","RUG_GUARD"} <= yes and c.get("dex_id") == "pumpswap"
                 and c.get("migration_verified") is True and c.get("migration_mint") == c["mint"]
                 and c.get("migration_pool") == c["pair"] and v.get("migration_coverage") is True
                 and c.get("migration_source") == "Solana finalized · PumpSwap"
                 and fresh(c.get("migration_at"), at, 90))
    d = c.get("mint_decimals")
    q = quality(v, c, at)
    r = dict(t=at-start, cycle=v["cycle"], guard=guard, goal=tier(c),
             scale=d if type(d) is int and 0 <= d <= 18 else None,
             amount=None, units=None, back=None, buy=None, sell=None)
    if q == "usable":
        r.update(amount=c["entry_quote_raw"], units=c["tokens_quote_raw"], back=c["return_quote_raw"],
                 buy=frac(c["quote_at"])-start, sell=frac(c["exit_quote_at"])-start)
    path = tuple(c.get(k) for k in ("dex_id", "quote_mint", "token_program"))
    return (c["mint"], c["pair"]), path, q, r


SCOPE = ("rows", "pools", "opening_pools", "no_opening", "no_guard", "no_quote",
         "guarded_rows", "usable_rows", "guarded_usable_rows", "start_direct", "start_bridged")


def measure(rows, independent):
    """The only rows sent to the second calculator are anonymous projections."""
    groups = collections.defaultdict(list)
    keys = set()
    extra = dict.fromkeys(SUPPLEMENT, 0)
    info = dict.fromkeys(SCOPE, 0)
    counts = dict.fromkeys(KEYS, 0)
    for pool, path, q, row in rows:
        key = pool[0], row["cycle"]
        need(key not in keys, "duplicate")
        keys.add(key)
        groups[pool].append((path, q, row))
        info["rows"] += 1
        info["guarded_rows"] += int(row["guard"])
        info["usable_rows"] += int(q == "usable")
        info["guarded_usable_rows"] += int(row["guard"] and q == "usable")
    projected = []
    for i, tape in enumerate(groups.values()):
        info["pools"] += 1
        tape.sort(key=lambda z: (z[2]["t"], z[2]["cycle"]))
        early = [z for z in tape if z[2]["t"] < 5400]
        if early:
            info["opening_pools"] += 1
        else:
            info["no_opening"] += 1
        screened = [z for z in early if z[2]["guard"]]
        anchors = [z for z in screened if z[2]["amount"] is not None]
        if not anchors:
            if early:
                info["no_quote" if screened else "no_guard"] += 1
            projected.extend(dict(row, pool=i) for _, _, row in tape)
            continue
        path, _, a = anchors[0]
        for other, _, row in tape:
            z = dict(row, pool=i)
            # Preserve even mismatched observations as the first possible endpoint.
            if row["t"] > a["t"] and path != other:
                z.update(amount=None, units=None, back=None, buy=None, sell=None)
            projected.append(z)
        info["start_direct" if path[1] == STABLE else "start_bridged"] += 1
        counts["starts"] += 1
        counts[GOALS.get(a["amount"], "at_other")] += 1
        counts["matched_tier"] += int(a["amount"] == a["goal"])
        extra["at_50"] += int(a["amount"] == 500000)
        extra["at_75"] += int(a["amount"] == 750000)
        seen = collections.Counter(z["t"] for _, _, z in tape)
        visit = next((z for z in tape if 900 <= z[2]["t"]-a["t"] <= 1500), None)
        if seen[a["t"]] > 1:
            counts["tie"] += 1
            continue
        if visit is None:
            counts["absent"] += 1
            continue
        p, q, b = visit
        if seen[b["t"]] > 1:
            counts["tie"] += 1
        elif b["cycle"] <= a["cycle"]:
            counts["backwards"] += 1
        elif p != path or b["amount"] is None:
            counts["unpriced"] += 1
            extra["changed_route" if p != path else q] += 1
        elif b["buy"] <= a["t"] or not 900 <= b["sell"] - a["t"] <= 1500:
            counts["mistimed"] += 1
        elif None in (a["scale"], b["scale"]):
            counts["unknown_scale"] += 1
        elif a["scale"] != b["scale"]:
            counts["scale_conflict"] += 1
        else:
            counts["same_input"] += int(b["amount"] == a["amount"])
            counts["not_larger_input"] += int(b["amount"] <= a["amount"])
            counts["bounded"] += int(b["back"] <= b["amount"] <= a["amount"])
            if b["units"] != a["units"]:
                counts["smaller" if b["units"] < a["units"] else "larger"] += 1
                continue
            match = a["goal"] == a["amount"]
            counts["exact"] += 1
            counts["positive"] += int(b["back"] > a["amount"])
            counts["exact_tier"] += int(match)
            counts["exact_fit"] += int(match and a["amount"] in (420000, 620000))
            counts["exact_guard"] += int(b["guard"])
            extra["equal_input"] += int(b["back"] == a["amount"])
            extra["lower_input"] += int(b["back"] < a["amount"])
            extra["also_reverse_clock"] += int(900 <= b["sell"] - a["sell"] <= 1500)
            extra["equal_back" if b["back"] == a["back"] else
                  "higher_back" if b["back"] > a["back"] else "lower_back"] += 1
            extra[{420000:"exact_at_42",620000:"exact_at_62",820000:"exact_at_82"}.get(
                a["amount"], "exact_other")] += 1
            extra["exact_at_42_goal"] += int(match and a["amount"] == 420000)
            extra["exact_at_62_goal"] += int(match and a["amount"] == 620000)
            extra["idle_82_at_cap"] += int(match and a["amount"] == 820000)
    need(counts == independent(projected), "independent_count")
    return validate(dict(scope=info, pairs=counts, detail=extra))


def validate(result):
    i, c, x = result["scope"], result["pairs"], result["detail"]
    need(set(result) == {"scope","pairs","detail"} and set(i) == set(SCOPE))
    need(set(c) == set(KEYS) and set(x) == set(SUPPLEMENT))
    need(all(type(n) is int and 0 <= n <= 50000 for d in (i,c,x) for n in d.values()))
    need(c["starts"] <= i["guarded_usable_rows"] <= min(i["guarded_rows"], i["usable_rows"]))
    need(i["no_quote"] <= i["guarded_rows"] - i["guarded_usable_rows"])
    need(i["no_guard"] <= i["rows"] - i["guarded_rows"])
    need(max(i["guarded_rows"], i["usable_rows"]) <= i["rows"])
    need(i["guarded_rows"] + i["usable_rows"] - i["guarded_usable_rows"] <= i["rows"])
    need(i["rows"] >= i["pools"] == i["opening_pools"] + i["no_opening"])
    need(i["opening_pools"] == i["no_guard"] + i["no_quote"] + c["starts"])
    need(c["starts"] == i["start_direct"] + i["start_bridged"] == sum(c[k] for k in PRIMARY))
    need(c["starts"] == c["at_floor"] + c["at_middle"] + c["at_cap"] + c["at_other"])
    need(c["at_other"] >= x["at_50"] + x["at_75"])
    need(c["matched_tier"] <= c["starts"] - c["at_other"])
    need(x["exact_at_42_goal"] <= x["exact_at_42"] <= c["at_floor"])
    need(x["exact_at_62_goal"] <= x["exact_at_62"] <= c["at_middle"])
    need(x["idle_82_at_cap"] <= x["exact_at_82"] <= c["at_cap"])
    need(x["exact_other"] <= c["at_other"])
    need(c["exact"]-c["exact_tier"] <= c["starts"]-c["matched_tier"])
    need(c["tie"] + c["absent"] <= c["starts"] and c["starts"] - c["absent"] <= i["rows"] - i["pools"])
    need(c["smaller"] + c["larger"] + c["exact"] <= i["usable_rows"] - c["starts"])
    need(c["unpriced"] == x["no_full"] + x["changed_route"] + x["later_invalid"])
    need(c["exact"] == x["exact_at_42"] + x["exact_at_62"] + x["exact_at_82"] + x["exact_other"])
    need(c["exact"] == x["equal_input"] + x["lower_input"] + c["positive"])
    need(c["exact"] == x["higher_back"] + x["lower_back"] + x["equal_back"])
    need(c["exact_fit"] == x["exact_at_42_goal"] + x["exact_at_62_goal"])
    need(c["exact_tier"] == c["exact_fit"] + x["idle_82_at_cap"] <= c["matched_tier"])
    need(c["exact"] >= max(c["exact_tier"], c["exact_guard"], x["also_reverse_clock"]))
    compared = c["exact"] + c["smaller"] + c["larger"]
    need(max(c["bounded"], c["same_input"]) <= c["not_larger_input"] <= compared)
    need(c["bounded"] + c["positive"] <= compared)
    need(c["same_input"] <= c["bounded"] + c["smaller"] + c["larger"] + c["positive"])
    need(c["starts"] + c["exact_guard"] <= i["guarded_usable_rows"])
    need(c["exact"] - c["exact_guard"] <= i["usable_rows"] - i["guarded_usable_rows"])
    need(compared + c["mistimed"] + c["unknown_scale"] + c["scale_conflict"] <= i["usable_rows"] - c["starts"])
    need(x["no_full"] + x["later_invalid"] <= i["rows"] - i["usable_rows"])
    return result
