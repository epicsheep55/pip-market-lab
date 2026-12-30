"""Offline PIP-234 demo. No external data, process, session or order interface."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import replace
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from invented import CASES, WIDTHS, NOW, snapshot
from preview import card
from screen import Quote, screen
from seat import reserve

CONDITIONS = ("normal", "empty", "denied", "expired")
HISTORIES = ("initial", "repeat", "all")


def prepare(rows, case, condition, history, capacity, turns):
    """Create immutable, invented JSON batches. No external payload is accepted."""
    if condition not in CONDITIONS or history not in HISTORIES:
        raise ValueError("invalid scenario")
    if type(capacity) is not int or not 0 <= capacity <= 12:
        raise ValueError("capacity must be 0 through 12")
    data = snapshot(rows, case)
    data["capacity"] = capacity
    if condition == "empty":
        data["quotes"] = []
    elif condition == "denied":
        data["providers"] = {k: replace(b, denied=True) for k, b in data["providers"].items()}
    elif condition == "expired":
        data["quotes"] = [replace(q, at=NOW - 61) for q in data["quotes"]]
    if history == "repeat":
        names = {p["asset"] for t in turns for p in screen(**data, turn=t)["shortlist"]}
        data["last"].update((asset, NOW - 301) for asset in sorted(names))
    elif history == "all":
        for m in data["catalog"].values():
            if m.asset:
                data["last"].setdefault(m.asset, NOW - 301)
    groups = defaultdict(list)
    for q in data.pop("quotes"):
        groups[q.venue].append((q.venue, q.pair, q.at, q.bid, q.ask,
                                q.buy_depth, q.sell_depth, q.volume))
    batches = tuple((k, json.dumps(v, separators=(",", ":"), allow_nan=False).encode("ascii"))
                    for k, v in sorted(groups.items()))
    return batches, data


def decode(batch):
    venue, raw = batch
    rows = json.loads(raw)
    if type(rows) is not list or any(type(r) is not list or len(r) != 8 or r[0] != venue
                                    for r in rows):
        raise ValueError("inconsistent invented batch")
    return [Quote(*row) for row in rows]


def pool(workers):
    if type(workers) is not int or workers not in (1, 4):
        raise ValueError("choose direct or up to four decoding threads")
    return nullcontext(None) if workers == 1 else ThreadPoolExecutor(max_workers=4)


def evaluate(batches, data, turn, executor):
    pieces = map(decode, batches) if executor is None else executor.map(decode, batches)
    quotes = [q for batch in pieces for q in batch]
    return reserve(quotes=quotes, **data, turn=turn)


def demo(rows=20000, case="noisy", condition="normal", history="initial",
         capacity=12, turn=0, workers=1):
    """Return an aggregate-only record, with two distinct meanings of 'fresh'."""
    batches, data = prepare(rows, case, condition, history, capacity, (turn,))
    with pool(workers) as executor:
        result, status = evaluate(batches, data, turn, executor)
    first_time = sum(p["asset"] not in data["last"] for p in result["shortlist"])
    selected = result["counts"]["selected"]
    return dict(schema="pip.breadth.demo.1", research_only=True, origin="invented",
                case=case, condition=condition, history=history, capacity=capacity, turn=turn,
                worker_limit=workers, batches=len(batches), ticket_millionths=data["ticket"],
                screen=card(result, NOW, NOW, "invented"), seat_status=status,
                first_time_nominations=first_time, repeat_nominations=selected - first_time,
                network_requests=0, completed_market_reviews=0, submitted_orders=0)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12 with -B -I -S")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--rows", type=int, choices=WIDTHS, default=20000)
    parser.add_argument("--case", choices=CASES, default="noisy")
    parser.add_argument("--workers", type=int, choices=(1, 4), default=1)
    parser.add_argument("--capacity", type=int, choices=range(13), default=12)
    parser.add_argument("--turn", type=int, default=0)
    parser.add_argument("--condition", choices=CONDITIONS, default="normal")
    parser.add_argument("--history", choices=HISTORIES, default="initial")
    params = vars(parser.parse_args())
    if not 0 <= params["turn"] <= 10**9:
        parser.error("turn must be between zero and one billion")
    print(json.dumps(demo(**params), indent=2, allow_nan=False))
