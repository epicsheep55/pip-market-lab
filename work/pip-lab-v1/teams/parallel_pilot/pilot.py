"""PIP-250. A local ranked evidence queue. No requests, jobs or order interface."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from heapq import nsmallest
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
HISTORY = ROOT.parent / "solana_catalog" / "Snapshot.json"
PIN = "53146f1618c2177ef6ce4d72057c9f3a5d7c9f3b9991dc6aa6bf6c8962c2bc49"
PLAN = "73d95e5197c79e84d47182d02cd37eb536074776a621e35feda6b394d08a690e"
FORMAT = "PIP250.1"
MAX_BYTES, MAX_ROWS = 64 << 20, 100_000
TICKET, CAP, MAX_LOSS = 620_000, 800_000, 6_200
LANES = ("liquidity", "activity", "turnover")
QUOTES = ("USDC", "USDT", "WSOL")
ROW_KEYS = frozenset("mint pool quote symbol ambiguous_symbol tvl volume_24h observation_ms received_ms".split())
CLOCKS = ("buy_ms", "buy_received_ms", "sell_ms", "sell_received_ms")
POSITIVE = ("ticket_micro", "minimum_micro", "buy_depth_micro", "bought_units",
            "sell_units", "sell_depth_units", "sale_micro")
NONNEGATIVE = ("buy_cost_micro", "sell_cost_micro", "locked_micro")
PROOF_KEYS = frozenset(("mint", "pool", "quote", "verified_identity", "all_costs",
                        *CLOCKS, *POSITIVE, *NONNEGATIVE))
SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,15}")
NUMBER = re.compile(r"(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,18})?")
MINT = re.compile(r"S[0-9]{1,24}")
POOL = re.compile(r"P[0-9]{1,24}")
PUBLIC_ID = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
SCALE = 10**18


def require(condition, description):
    if not condition:
        raise ValueError(description)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _reject_number(_):
    raise ValueError("only integer JSON numbers are supported")


def decode(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "input bytes")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                     parse_constant=_reject_number, parse_float=_reject_number)
    require(type(obj) is dict, "object required")
    return obj


def integer(value, lower=1, upper=10**27):
    return type(value) is int and lower <= value <= upper


def stamp(value):
    return integer(value, 1, 253_402_300_799_999)


def matches(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def activity(value):
    """Exactly scale a validated decimal string to 18 places without rounding."""
    if not matches(NUMBER, value):
        return None
    whole, _, fraction = value.partition(".")
    return int(whole) * SCALE + int(fraction.ljust(18, "0"))


def read_catalog(raw):
    digest = sha256(raw).hexdigest()
    obj = decode(raw)
    if digest == PIN:
        # This source retained no individual receipt time. Never substitute complete_ms.
        rows = [{**{k: row[k] for k in ROW_KEYS if k != "received_ms"}, "received_ms": None}
                for row in obj["shortlist"]]
        upstream = {
            "study": obj["experiment"], "source": obj["attribution"],
            "total_ms": obj["total_ms"], "raw_pools": obj["rows"],
            "eligible_pools": obj["eligible_pools"], "unique_mints": obj["unique_bases"],
            "unavailable_individually": obj["unique_bases"] - len(rows),
            "unknown_observation_times": obj["reported_time_unknown"],
            "shared_label_mints": obj["mints_with_shared_symbol"],
        }
        return digest, "historical", obj["complete_ms"], rows, upstream
    require(set(obj) == {"format", "mode", "decision_ms", "rows"}
            and obj["format"] == FORMAT and obj["mode"] == "synthetic",
            "unknown archive or wrong source digest")
    require(stamp(obj["decision_ms"]) and type(obj["rows"]) is list
            and len(obj["rows"]) <= MAX_ROWS, "snapshot shape")
    for row in obj["rows"]:
        require(type(row) is dict and row.keys() == ROW_KEYS, "row keys")
    return digest, "synthetic", obj["decision_ms"], obj["rows"], None


def read_proofs(raw, digest, mode):
    if raw is None:
        return {}, 0
    obj = decode(raw)
    require(set(obj) == {"snapshot_sha256", "proofs"} and obj["snapshot_sha256"] == digest
            and type(obj["proofs"]) is list and len(obj["proofs"]) <= MAX_ROWS,
            "unbound proof or wrong envelope")
    groups = defaultdict(list)
    for item in obj["proofs"]:
        require(type(item) is dict and item.keys() == PROOF_KEYS and
                matches(POOL if mode == "synthetic" else PUBLIC_ID, item["pool"]), "proof record")
        groups[item["pool"]].append(item)
    return groups, len(obj["proofs"])


def read_memory(raw, mode, now):
    if raw is None:
        return {}
    obj = decode(raw)
    require(set(obj) == {"format", "mode", "decision_ms", "entries"}
            and obj["format"] == FORMAT and obj["mode"] == mode and stamp(obj["decision_ms"])
            and obj["decision_ms"] <= now and type(obj["entries"]) is dict
            and len(obj["entries"]) <= MAX_ROWS, "incompatible memory or time reversal")
    for name, item in obj["entries"].items():
        require(matches(MINT if mode == "synthetic" else PUBLIC_ID, name)
                and type(item) is dict and set(item) == {"through_ms", "nominated_ms", "blockers"}
                and stamp(item["through_ms"]) and item["through_ms"] <= obj["decision_ms"]
                and (item["nominated_ms"] is None or
                     (stamp(item["nominated_ms"]) and item["nominated_ms"] <= obj["decision_ms"]))
                and type(item["blockers"]) is list and len(item["blockers"]) <= 32
                and all(type(s) is str and re.fullmatch("[a-z_]{1,48}", s) for s in item["blockers"]),
                "memory record")
    return obj["entries"]


def screen_rows(rows, mode):
    """Account for every input once. Repeated pool IDs invalidate the entire set."""
    pool_pattern, mint_pattern = (POOL, MINT) if mode == "synthetic" else (PUBLIC_ID, PUBLIC_ID)
    pools = Counter(r["pool"] for r in rows if matches(pool_pattern, r["pool"]))
    profiles, shared = defaultdict(set), defaultdict(set)
    for r in rows:
        if matches(mint_pattern, r["mint"]) and matches(SYMBOL, r["symbol"]):
            profiles[r["mint"]].add(r["symbol"])
            shared[r["symbol"].upper()].add(r["mint"])
    excluded, accepted = Counter(), []
    for r in rows:
        pool, mint, symbol = r["pool"], r["mint"], r["symbol"]
        if not matches(pool_pattern, pool) or not matches(mint_pattern, mint):
            excluded["identity"] += 1
        elif pools[pool] != 1:
            excluded["duplicate_pool"] += 1
        elif (not matches(SYMBOL, symbol) or type(r["ambiguous_symbol"]) is not bool
              or r["quote"] not in QUOTES or pool == mint):
            excluded["identity"] += 1
        elif len(profiles[mint]) != 1:
            excluded["conflict"] += 1
        else:
            tvl, volume = activity(r["tvl"]), activity(r["volume_24h"])
            if tvl is None or volume is None:
                excluded["activity_format"] += 1
            elif tvl < 10_000 * SCALE:
                excluded["low_tvl"] += 1
            elif volume < 1_000 * SCALE:
                excluded["low_volume"] += 1
            else:
                accepted.append((r, tvl, volume,
                                 r["ambiguous_symbol"] or len(shared[symbol.upper()]) > 1))
    return accepted, excluded, pools


def assess(r, proofs, now):
    """Return every applicable blocker. Never impute a price or a missing time."""
    reasons = []
    obs, receipt = r["observation_ms"], r["received_ms"]
    if not stamp(obs):
        reasons.append("missing_observation")
    if not stamp(receipt):
        reasons.append("missing_receipt")
    if (stamp(obs) and obs > now) or (stamp(receipt) and receipt > now):
        reasons.append("future_catalog")
    if stamp(obs) and stamp(receipt) and obs > receipt:
        reasons.append("catalog_order")
    if stamp(obs) and now - obs > 60_000:
        reasons.append("stale_catalog")
    if r["quote"] != "USDC":
        reasons.append("unsupported_denomination")
    if len(proofs) != 1:
        reasons.append("duplicate_proof" if proofs else "missing_proof")
        return tuple(reasons), None, None
    p = proofs[0]
    if any(p[k] != r[k] for k in ("pool", "mint", "quote")):
        reasons.append("wrong_route")
    if p["verified_identity"] is not True:
        reasons.append("unverified_identity")
    if p["all_costs"] is not True:
        reasons.append("incomplete_costs")
    times = [p[key] for key in CLOCKS]
    if not all(map(stamp, times)):
        reasons.append("missing_proof_time")
    else:
        if max(times) > now:
            reasons.append("future_proof")
        if times != sorted(times) or (stamp(receipt) and receipt > times[0]):
            reasons.append("proof_order")
        if now - times[0] > 15_000:
            reasons.append("stale_proof")
    if (not all(integer(p[k]) for k in POSITIVE) or
            not all(integer(p[k], 0) for k in NONNEGATIVE)):
        reasons.append("amounts")
        return tuple(reasons), None, None
    if p["ticket_micro"] != TICKET:
        reasons.append("ticket")
    if p["minimum_micro"] > TICKET:
        reasons.append("minimum")
    if p["buy_depth_micro"] < TICKET or p["sell_depth_units"] < p["sell_units"]:
        reasons.append("depth")
    if p["bought_units"] != p["sell_units"]:
        reasons.append("quantity")
    if reasons:
        return tuple(reasons), None, None
    outlay = TICKET + p["buy_cost_micro"] + p["locked_micro"]
    margin = p["sale_micro"] - TICKET - p["buy_cost_micro"] - p["sell_cost_micro"]
    if outlay > CAP:
        reasons.append("first_outlay")
    if margin < -MAX_LOSS:
        reasons.append("friction")
    return tuple(reasons), margin, outlay


@dataclass(frozen=True, slots=True)
class Candidate:
    mint: str
    pool: str
    quote: str
    symbol: str
    ambiguity: bool
    tvl: int
    volume: int
    observation: int | None
    received: int | None
    blockers: tuple[str, ...]
    margin: int | None
    outlay: int | None

    def preference(self):
        return bool(self.blockers), -self.tvl, -self.volume, self.pool

    def summary(self):
        return dict(mint=self.mint, pool=self.pool, quote=self.quote, symbol=self.symbol,
                    ambiguous_symbol=self.ambiguity, observation_ms=self.observation,
                    received_ms=self.received, blockers=list(self.blockers),
                    margin_micro=self.margin, first_outlay_micro=self.outlay)


def _rank(lane, groups):
    if lane == "liquidity":
        def key(c):
            return -c.tvl, -c.volume, c.pool
    elif lane == "activity":
        def key(c):
            return -c.volume, -c.tvl, c.pool
    else:
        def key(c):
            return Fraction(-c.volume, c.tvl), -c.volume, -c.tvl, c.pool
    # A quote cannot occupy more than its cap, including selections from all lanes.
    top = [c for quote in QUOTES for c in nsmallest(4, groups[quote], key=key)]
    return sorted(top, key=key), nsmallest(6, groups["comparable"], key=key)


def merge(lists, quote_limit):
    queue, selected, used = [], set(), Counter()
    for _ in range(2):
        for lane, candidates in zip(LANES, lists, strict=True):
            for candidate in candidates:
                if candidate.mint in selected or used[candidate.quote] >= quote_limit:
                    continue
                selected.add(candidate.mint)
                used[candidate.quote] += 1
                queue.append(dict(rank=len(queue) + 1, lane=lane, **candidate.summary()))
                break
    return queue


def run(snapshot: bytes, proof: bytes | None = None, memory: bytes | None = None,
        workers: int = 1) -> dict:
    """Consume the exact bytes once. The caller chooses whether to carry prior memory."""
    require(type(workers) is int and workers in (1, 3), "one or three workers")
    digest, mode, now, rows, upstream = read_catalog(snapshot)
    proofs, nproofs = read_proofs(proof, digest, mode)
    entries = read_memory(memory, mode, now)
    valid, excluded, pools = screen_rows(rows, mode)
    reps = {}
    for r, tvl, volume, flag in valid:
        blockers, margin, outlay = assess(r, proofs.get(r["pool"], ()), now)
        c = Candidate(r["mint"], r["pool"], r["quote"], r["symbol"], flag, tvl, volume,
                      r["observation_ms"] if stamp(r["observation_ms"]) else None,
                      r["received_ms"] if stamp(r["received_ms"]) else None, blockers, margin, outlay)
        if c.mint in reps:
            excluded["alternate_pool"] += 1
            if c.preference() >= reps[c.mint].preference():
                continue
        reps[c.mint] = c
    groups = {q: [] for q in (*QUOTES, "comparable")}
    audit, blockers, holds = [], Counter(), Counter()
    for mint in sorted(reps):
        c = reps[mint]
        previous = entries.get(mint)
        last = previous["nominated_ms"] if previous else None
        valid_clock = (c.observation is not None and c.received is not None
                       and c.observation <= c.received <= now)
        through = c.observation if valid_clock else now
        repeat = previous and (not valid_clock or c.observation <= previous["through_ms"])
        if repeat:
            hold = "replay"
        elif last is not None and now - last < 300_000:
            hold = "cooldown"
        else:
            hold = None
        # Even a held, untimed repeat advances the lower bound for fresh evidence.
        # Never move it backward or extend a nomination merely by rereading a row.
        if previous:
            through = max(through, previous["through_ms"])
        entries[mint] = dict(through_ms=through, nominated_ms=last, blockers=list(c.blockers))
        if hold:
            holds[hold] += 1
        else:
            groups[c.quote if c.blockers else "comparable"].append(c)
        blockers.update(c.blockers)
        audit.append(dict(**c.summary(), hold=hold))
    require(len(entries) <= MAX_ROWS, "memory full")
    # Each bounded worker sees the same immutable representatives. Only the reducer allocates.
    sealed = {name: tuple(items) for name, items in groups.items()}
    if workers == 1:
        results = [_rank(name, sealed) for name in LANES]
    else:
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="pip250") as pool:
            futures = [pool.submit(_rank, name, sealed) for name in LANES]
            results = [f.result() for f in futures]
    queue = merge([x[0] for x in results], 4)
    comparisons = merge([x[1] for x in results], 6)
    for item in queue + comparisons:
        entries[item["mint"]]["nominated_ms"] = now
    counts = dict(input=len(rows), accepted_pools=len(valid), representatives=len(reps),
                  ambiguous=sum(c.ambiguity for c in reps.values()),
                  missing_observations=blockers["missing_observation"],
                  proofs=nproofs, orphan_proofs=sum(len(v) for k, v in proofs.items() if k not in pools),
                  comparable=len(groups["comparable"]), requestable=sum(len(groups[q]) for q in QUOTES),
                  memory_held=sum(holds.values()), requests=len(queue), comparisons=len(comparisons))
    require(len(rows) == len(reps) + sum(excluded.values())
            and len(reps) == counts["requestable"] + counts["comparable"] + counts["memory_held"]
            and len({x["mint"] for x in queue + comparisons}) == len(queue) + len(comparisons),
            "accounting failed")
    return dict(format=FORMAT, plan_sha256=PLAN, mode=mode, research_only=True,
                snapshot_sha256=digest, proof_sha256=sha256(proof).hexdigest() if proof else None,
                prior_memory_sha256=sha256(memory).hexdigest() if memory else None,
                decision_ms=now, upstream=upstream, counts=counts, excluded=dict(excluded),
                blockers=dict(blockers), holds=dict(holds), queue=queue, comparisons=comparisons,
                audit=audit, memory=dict(format=FORMAT, mode=mode, decision_ms=now, entries=entries),
                approvals=0, orders=0, completed_sales=0, realized_net_micro=None)


def compact(result):
    # No raw token or pool identities in a hub summary. See the local audit for exact keys.
    return {**{k: result[k] for k in ("format", "mode", "research_only", "snapshot_sha256",
            "proof_sha256", "prior_memory_sha256", "decision_ms", "upstream", "counts", "blockers",
            "excluded", "holds", "approvals", "orders", "completed_sales", "realized_net_micro")},
            "queue": [{k: row[k] for k in ("rank", "lane", "quote", "ambiguous_symbol", "blockers")}
                      for row in result["queue"]],
            "decision_sha256": sha256(canonical(result)).hexdigest()}


def local(path):
    """Local inputs stay under the pilot folder. The one archived source is hard-coded."""
    require(path and not Path(path).is_absolute() and ".." not in Path(path).parts
            and ":" not in path and path.lower().endswith(".json"), "local JSON path")
    source = (ROOT / path).resolve(strict=True)
    require(source.is_relative_to(ROOT) and source.is_file()
            and source.stat().st_size <= MAX_BYTES, "pilot input only")
    return source.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", help="local invented catalog JSON under this folder")
    parser.add_argument("--proof", help="local proof JSON bound to the catalog bytes")
    parser.add_argument("--memory", help="prior memory JSON under this folder")
    parser.add_argument("--workers", choices=(1, 3), default=1, type=int)
    parser.add_argument("--view", choices=("summary", "full", "memory"), default="summary")
    args = parser.parse_args()
    try:
        catalog = local(args.synthetic) if args.synthetic else HISTORY.read_bytes()
        require(args.synthetic is not None or sha256(catalog).hexdigest() == PIN,
                "archived source changed")
        result = run(catalog, local(args.proof) if args.proof else None,
                     local(args.memory) if args.memory else None, args.workers)
        require(bool(args.synthetic) == (result["mode"] == "synthetic"), "mode")
        output = result if args.view == "full" else (
            result["memory"] if args.view == "memory" else compact(result))
        print(canonical(output).decode("utf-8"))
    except (OSError, ValueError, OverflowError, RecursionError):
        parser.exit(2, "Rejected local input. Check format, clocks and file digests.\n")


if __name__ == "__main__":
    main()
