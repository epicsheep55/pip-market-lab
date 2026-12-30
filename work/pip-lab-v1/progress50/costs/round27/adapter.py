"""Synthetic single-lot ledger with dated deposit returns, never a source of trades."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
old_file = HERE.parent / "round26/adapter.py"
if sha256(old_file.read_bytes()).hexdigest() != "144639f9e92e2b57f77ef57dd8ca6f62ae9dfd684f1e0094f60593e9971b89dd":
    raise ValueError("Review the prior release before use")
old = run_path(str(old_file))
utc, digest, require, simulate = (old[k] for k in ("utc", "digest", "require", "simulate"))
amounts = run_path(str(HERE / "efficiency/split.py"))["amounts"]
link = run_path(str(HERE / "separation/link.py"))["link"]
conserve = run_path(str(HERE / "breadth/conserve.py"))["verify"]
chronology = run_path(str(old["EVIDENCE"] / "calculator/chronology.py"))["validate"]


def sample():
    """A new frozen synthetic rule. No earlier receipt is converted or relabelled."""
    p = old["sample"]()
    rule = p["rule"]
    del rule["hash"]
    rule["costs"] += " | setup returns separate v1"
    rule["hash"] = digest(rule)
    p["signal"]["rule"] = rule["hash"]
    p["signal"]["id"] = "synthetic-returns-1"
    sale_time = p["events"][1]["at"]
    p["events"][2]["at"] = sale_time + 86_400
    p.update(as_of=sale_time+259_200, due_at=sale_time+172_800)
    return p


def _inputs(p):
    template = sample()
    require(type(p) is dict and p.keys() == template.keys() and p["synthetic"] is True,
            "One synthetic account required")
    require(type(p["rule"]) is dict and digest(p["rule"]) == digest(template["rule"]),
            "Wrong rule or prepaid deposit convention")
    events, signal, role = p["events"], p["signal"], p["role"]
    require(type(events) is list and len(events) >= 2 and all(type(e) is dict for e in events),
            "Expected one purchase, one exit observation and optional returns")
    buy, sale = events[:2]
    require(type(signal) is dict and signal.keys() == template["signal"].keys()
            and signal["rule"] == p["rule"]["hash"] and type(signal["id"]) is str
            and signal["id"] and signal["id"].strip() == signal["id"]
            and signal["asset"] == buy.get("asset") == sale.get("asset"),
            "Unmatched signal or asset")
    missing = role == "missing"
    require(role in ("timed", "stop", "missing") and buy.get("kind") == "buy"
            and sale.get("kind") == ("missing" if missing else "sell")
            and all(e.get("kind") == "refund" for e in events[2:]), "Unsupported events")
    require(not missing or (len(events) == 2 and p["due_at"] is None), "Open rent cannot be claimed yet")
    require(missing or (role == "stop") == (p["stop_at"] is not None), "Wrong sale role")
    require(not any(e.get("id") == signal["id"] for e in events[2:]),
            "Return identifier reused the trade identifier")
    if p["due_at"] is not None:
        require(utc(p["due_at"]) >= utc(sale.get("at")) and bool(buy.get("rent")),
                "Expected return must belong to a deposit after sale")
    require(all(utc(e.get("at")) <= utc(p["as_of"]) for e in events),
            "A future release is not spendable")
    if missing:
        expected = p["stop_at"] if p["stop_at"] is not None else buy["at"] + p["rule"]["hold_seconds"]
        require(sale["at"] == expected, "Missing observation at the wrong exit")
    if p["stop_at"] is not None:
        require(utc(buy["at"]) < utc(p["stop_at"]) < utc(buy["at"] + p["rule"]["hold_seconds"]),
                "Stop must follow entry and precede the scheduled exit")
    return missing


def adapt(packet):
    """Produce a cash snapshot plus an envelope for Evidence's independent supplement reader."""
    missing = _inputs(packet)
    events, signal = packet["events"], packet["signal"]
    buy, sale = events[:2]
    state = simulate(events)
    entry, exit_row = state["rows"][:2]
    require(entry["status"] == "bought" and exit_row["status"] == ("missing" if missing else "sold")
            and all(r["status"] == "refunded" for r in state["rows"][2:]),
            "Only one fully specified lot and linked returns are supported")
    require(exit_row["cash"] >= entry["cash"], "Negative sale proceeds cannot be exported")
    row = dict(id=signal["id"], rule=signal["rule"], status="open" if missing else "closed",
               signal=utc(signal["at"]), entry=utc(buy["at"]), exit=None if missing else utc(sale["at"]),
               stop_at=None if packet["stop_at"] is None else utc(packet["stop_at"]),
               signal_ref=digest(["synthetic signal", signal]), entry_ref=digest(["synthetic buy", buy]),
               exit_ref=None if missing else digest(["synthetic sale", packet["role"], sale]),
               before=entry["before"], after_entry=entry["cash"], after=exit_row["cash"],
               reason="Missing required exit" if missing else None)
    chronology(row, packet["rule"], utc(packet["as_of"]))
    split = amounts(buy, None if missing else sale)
    require(split["entry_fee"] + split["setup"] == entry["fee"]
            and split.get("exit_fee", 0) == exit_row["fee"], "Charge split mismatch")
    items = {k: dict(amount=v, source=digest(["synthetic source", k, sale if k == "exit_fee" else buy]))
             for k, v in split.items()}
    proof = dict(role="costs", record=digest(row), items=items)
    row["costs_ref"] = digest(proof)
    receipts = {row["costs_ref"]: proof}
    if missing:
        row["review_ref"] = None
    else:
        review = dict(role="evidence", record=digest(row), costs_ref=row["costs_ref"], confirmed=True)
        row["review_ref"] = digest(review)
        receipts[row["review_ref"]] = review
    case = dict(rule=deepcopy(packet["rule"]), rows=[row], history=[], receipts=receipts,
                as_of=utc(packet["as_of"]), reviews=[], market=[False]*4, candidate_rule=[False]*4,
                challenges=[False]*4)
    claims = []
    if buy["rent"]:
        due = packet["due_at"]
        claims.append(dict(trade_id=row["id"], refundable_setup=buy["rent"],
                           due_at=None if due is None else utc(due)))
    refunds = [link(event, row["id"], row["rule"], utc(event["at"]), i, row["review_ref"])
               for i, event in enumerate(events[2:], 2)]
    require(len({r["source_ref"] for r in refunds}) == len(refunds), "Repeated return evidence")
    envelope = dict(case=case, claims=claims, refunds=refunds)
    require(conserve(state, envelope) is True, "Synthetic balance review failed")
    return dict(synthetic=True, verified_trades=0, live_authority=False, envelope=envelope,
                cash=state["cash"], reserved=state["reserved"], returned=state["refunded"],
                fees=state["fees"], net=state["net"], held=bool(missing or state["reserved"]))
