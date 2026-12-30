"""PIP-219 offline status, closure, and independent reconciliation. No network client."""
from collections import Counter
from pathlib import Path
import json
import sys

sys.path.append(str(Path(__file__).resolve().parent))
from records import (ASSETS, CAPTURES, LAST_CLOSE, ROOT, SLOTS, SOURCE_HASHES, check, digest,
                     encode, inspect, instant, load, now, save, sha, verify_freeze)
from study import BUDGETS, D, compute, summarize

FINAL = ROOT / "Final.json"
MATCH = ROOT / "review" / "Match.json"
RESULT = ROOT / "Results.md"


def snapshot(terms, freeze, as_of, directory=CAPTURES):
    inventory, books = inspect(terms, freeze, as_of, directory)
    rows = compute(books, terms)
    return {"study": "PIP-219", "as_of": as_of.isoformat(), "freeze": freeze,
            "inputs": SOURCE_HASHES, "inventory": inventory, "rows": rows,
            "summary": summarize(rows), "orders": 0, "confirmed_fills": 0,
            "limits": "Indicative public books. Last-price checks, access and fills unknown."}


def finished(value):
    inventory = value["inventory"]
    return bool(inventory["halt"] or inventory["clocks"][SLOTS[-1]] == "complete" or
                instant(value["as_of"]) >= LAST_CLOSE)


def state(value):
    inv = value["inventory"]
    return {k: v for k, v in inv.items() if k != "grid"} | {
        "freeze": value["freeze"], "final_allowed": finished(value),
        "book_status_counts": dict(Counter(r["state"] for r in inv["grid"])),
        "immediate_priced": {b: value["summary"]["now"][b]["priced"] for b in BUDGETS}}


def verify_review(value, receipt):
    inv = value["inventory"]
    check(receipt["mode"] == "offline review of saved captures"
          and receipt["result_sha256"] == sha(encode(value))
          and receipt["expected_rows"] == 154 and receipt["differences"] == 0
          and receipt["fields_compared"] > 0 and receipt["summary_fields_compared"] > 0
          and receipt["inventory_fields_compared"] > 0
          and receipt["network_requests"] == receipt["orders"] == 0
          and receipt["operator_review_needed"] == inv["unknown_attempts"],
          "independent result mismatch")
    check(receipt["fully_priced"] == sum(row["status"] == "priced" for row in value["rows"])
          and receipt["unpriced"] == sum(row["status"] != "priced" for row in value["rows"]),
          "independent coverage mismatch")
    for item in inv["grid"]:
        state_name = item["state"] if item["state"] in {"valid", "stopped", "excluded"} else "missing"
        check(receipt["observations"][item["slot"]][item["asset"]] == state_name,
              "independent observation mismatch")
    for horizon in ("now", "4h"):
        for budget in BUDGETS:
            main = value["summary"][horizon][budget]
            comparison = receipt["groups"][budget + " " + horizon]
            check(comparison["statuses"] == main["statuses"]
                  and comparison["within_10bp"] == main["priced_both_within_10bp"]
                  and comparison["within_20bp"] == main["priced_both_within_20bp"]
                  and comparison["uniform_screen"] == main["uniform_screen"],
                  "independent threshold mismatch")


def dollars(text, budget):
    if text is None:
        return "—"
    places = 4 if budget == "3100" else 8
    value = D(text)
    return ("−" if value < 0 else "") + f"${abs(value):,.{places}f}"


def bps(distribution, k="median"):
    return "—" if distribution is None else f"{D(distribution[k]):.4f}"


def group_cash(group, field, budget, k="median"):
    distribution = group["cash"][field]
    return "—" if distribution is None else dollars(distribution[k], budget)


def label(slot):
    return slot[:2] + ":" + slot[2:]


def money(budget):
    return "$3,100" if budget == "3100" else "$0.62"


def outcome(result):
    return {"disproved": "failed the uniform screen", "unresolved": "remained unresolved",
            "within_visible_sample": "fit the visible sample"}[result["uniform_screen"]]


def render(value, receipt):
    inv, summary = value["inventory"], value["summary"]
    immediate, later = summary["now"], summary["4h"]
    top, tiny = immediate["3100"], immediate["0.62"]
    grid = inv["grid"]
    lines = [
        "# PIP-219 | What the public books could price",
        "",
        f"**The $3,100 budget {outcome(top)}.** The books priced both sides in "
        f"{top['priced']} of 42 immediate comparisons. Of these, {top['priced_both_within_10bp']} "
        "kept both prices within 10 basis points of the midpoint before fees. "
        f"The $0.62 comparison {outcome(tiny)} with {tiny['priced']} priced of 42.",
        "",
        "The larger budget represents the first 7.75% allocation from a hypothetical $40,000. "
        "Both sizes stayed fixed here. These estimates cannot establish profitable reinvestment, "
        "the $4,000 monthly goal, eligibility or any actual recovery of cash.",
        "",
        "## Immediate modeled purchase and sale",
        "",
        "| Budget | Priced | Unknown or blocked | Both sides ≤10 bp | Both ≤20 bp with fees | Median net | Median with fixed charges |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for b in BUDGETS:
        group = immediate[b]
        lines.append(f"| {money(b)} | {group['priced']} | {group['unpriced']} | "
                     f"{group['priced_both_within_10bp']} | {group['priced_both_within_20bp']} | "
                     f"{group_cash(group,'net',b)} | {group_cash(group,'net_fixed',b)} |")
    lines += ["", "Both-side counts use priced rows. Dollar medians compare modeled cash after the "
              "sale, including unused cash, with the starting budget. A dash means no measurement. "
              "All qualifying immediate round trips lose the spread and fees, plus extra depth cost "
              "where the best price alone has insufficient size.",
              "", "| Budget | Side | Measured | Over 10 bp | Over 20 bp with fee | Multiple levels | Median bp | Worst bp | Worst clock UTC |",
              "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for b in BUDGETS:
        for side in ("buy", "sell"):
            g = immediate[b][side]
            w = g["worst"]
            worst = "—" if w is None else w["asset"] + " " + label(w["slot"])
            lines.append(f"| {money(b)} | {side.title()} | {g['measured']} | {g['over_10bp']} | "
                         f"{g['over_20bp_with_fee']} | {g['multiple_levels']} | "
                         f"{bps(g['bp'])} | {bps(g['bp'],'max')} | {worst} |")
    paired = immediate["paired_large_minus_small"]
    lines += ["", "A measurable buy remains visible when the matching sale is unknown. "
              "Each side includes half the spread and any additional distance from the best quote. "
              "One basis point is 0.01%. On the "
              f"{paired['n']} books with both sizes fully priced, the median difference in basis "
              f"points for $3,100 minus $0.62 was {bps(paired['buy_bp'])} on purchase and "
              f"{bps(paired['sell_bp'])} on sale.",
              "", "| Budget | Median half-spreads combined | Median extra depth cost | Median taker fees | Median cash left unused | Median net sale proceeds |",
              "|---|---:|---:|---:|---:|---:|"]
    for b in BUDGETS:
        columns = [group_cash(immediate[b], k, b)
                   for k in ("spread_cost", "impact_cost", "total_fees", "cash_left", "recovered")]
        lines.append("| " + " | ".join([money(b)] + columns) + " |")
    lines += ["", "These are separate medians over priced rows. Their sum can differ from the "
              "median round trip. The recorded 0.10% fee applies to the gross value on each side. "
              "The older 0.20% total per side leaves about 0.10% for price differences. On a buy at "
              "exactly 10 bp from midpoint the combined cost is 20.01 bp. The additional $0.0031 "
              "per side comes only from the older fixed-cost assumption.",
              "", "### Where the immediate estimates were missing",
              "", "| Budget | No usable book | Ask depth unknown | Base limit | Buy value limit | Bid depth unknown | Sell value limit |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for b in BUDGETS:
        counts = immediate[b]["statuses"]
        reasons = ("entry_missing", "ask_depth_unknown", "base_limit", "buy_value_limit",
                   "bid_depth_unknown", "sell_value_limit")
        lines.append("| " + " | ".join([money(b)] + [str(counts.get(k, 0)) for k in reasons]) + " |")
    lines += ["", "### By asset",
              "", "| Asset | Valid books | $3,100 priced | $3,100 within 10 bp | $0.62 priced | $0.62 within 10 bp |",
              "|---|---:|---:|---:|---:|---:|"]
    for a in ASSETS:
        counts = [sum(row["state"] == "valid" and row["asset"] == a for row in grid)]
        for b in BUDGETS:
            priced = [r for r in value["rows"] if r["asset"] == a and r["budget"] == b and
                      r["horizon"] == "now" and r["status"] == "priced"]
            counts.extend([len(priced), sum(r["within_10bp"] for r in priced)])
        lines.append("| " + " | ".join([a] + list(map(str, counts))) + " |")
    lines += ["", "## Holding the original units to the next planned clock",
              "", "These 35 possible pairs per budget reuse the same observations. A better later "
              "price is a market move. It cannot reduce the earlier cost of entering a position. "
              "No missing clock is bridged, and there is no sale after the last clock.",
              "", "| Budget | Priced | Unknown or blocked | Gains | Losses | Flat | Gains with fixed charges | Gains omitting best | Median midpoint change in dollars | Median net |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for b in BUDGETS:
        g = later[b]
        lines.append(f"| {money(b)} | {g['priced']} | {g['unpriced']} | {g['positive']} | "
                     f"{g['negative']} | {g['flat']} | {g['positive_after_fixed']} | "
                     f"{g['positive_without_largest']} | {group_cash(g,'mark_change',b)} | "
                     f"{group_cash(g,'net',b)} |")
    for b in BUDGETS:
        g = later[b]
        best = g["largest_gain"]
        note = ("No priced gain was available to omit." if best is None else
                f"The largest gain was {dollars(best['net'], b)} on {best['asset']} from "
                f"{label(best['slot'])} UTC.")
        missing = g["statuses"].get("exit_missing", 0)
        lines += ["", f"**{money(b)}**. {note} {missing} priced entries lacked a usable next book."]
    lines += ["", "## Coverage on 29 December 2026 UTC",
              "", f"Recorded GET attempts total {inv['request_attempts']} of 42 possible. "
              f"Usable books total {inv['valid']}. Each pair was sampled separately. "
              "The clocks and assets overlap across calculations."]
    if inv["halt"]:
        lines += ["", f"**Collection stopped.** Recorded reason \u0060{inv['halt']}\u0060. "
                  "No replacement reads are allowed."]
    if inv["unknown_attempts"]:
        lines += ["", "**Review needed.** An interrupted slot was excluded. Its exact attempt "
                  "count is unknown. The recorded count covers the sealed clocks only."]
    lines += ["", "| UTC | Clock status | Usable | Excluded | Stopped | Other missing |",
              "|---|---|---:|---:|---:|---:|"]
    for slot in SLOTS:
        counts = Counter(r["state"] for r in grid if r["slot"] == slot)
        n = [counts[k] for k in ("valid", "excluded", "stopped")]
        lines.append("| " + " | ".join([label(slot), inv["clocks"][slot]] +
                                           list(map(str, n + [7 - sum(n)]))) + " |")
    lines += ["", "The [predeclared plan](Plan.md) describes the price, time and size screens. "
              "The prior rates assume payment in USDT at one dollar. The partial book contains "
              "no last trade for the minimum-funds check. Displayed sizes can change before an "
              "order reaches a market. No accounts, orders, transfers or confirmed fills were involved.",
              "", f"The [independent receipt](review/Match.json) checked "
              f"{receipt['inventory_fields_compared']:,} observation fields, "
              f"{receipt['fields_compared']:,} row fields and "
              f"{receipt['summary_fields_compared']:,} summary values across 154 planned "
              "rows with zero discrepancies. The [full record](Final.json) keeps the original "
              "observation identities, missing reasons, acquisition amounts, price effects and fees.",
              "", "A useful follow-up would test whether similar displayed prices persist on new "
              "dates at the sizes implied by changing capital. Unpriced depth would require a "
              "separately approved source. A single day cannot establish ongoing access, execution "
              "or monthly income.", ""]
    return "\n".join(lines).encode("utf-8")


def retain(path, data):
    if path.exists():
        check(path.read_bytes() == data, "existing evidence differs")
    else:
        with path.open("xb") as file:
            file.write(data)
    check(path.read_bytes() == data, "output integrity")


def main():
    check(sys.argv[1:] in (["status"], ["blocked"], ["final"], ["release"]),
          "use status, blocked, final or release")
    action = sys.argv[1]
    freeze, terms = verify_freeze()
    moment = now()
    if action == "blocked":
        inv, _ = inspect(terms, freeze, moment)
        check(not inv["halt"] and not FINAL.exists() and moment < LAST_CLOSE,
              "already closed or blocked")
        CAPTURES.mkdir(exist_ok=True)
        save(CAPTURES / "VenueBlocked.json",
             dict(utc=moment.isoformat(), freeze=freeze, previous=inv["head"]))
    if FINAL.exists():
        then = instant(load(FINAL)["as_of"])
        check(then <= moment, "future closure")
        moment = then
    value = snapshot(terms, freeze, moment)
    print(json.dumps(state(value), sort_keys=True))
    if FINAL.exists():
        check(FINAL.read_bytes() == encode(value), "closure differs")
    if action in ("status", "blocked"):
        return
    check(finished(value), "closure unavailable during observation period")
    if action == "final":
        retain(FINAL, encode(value))
        print("Final.json", digest(FINAL))
        return
    check(FINAL.is_file() and MATCH.is_file(), "first close and independently review the evidence")
    review = load(MATCH)
    verify_review(value, review)
    retain(RESULT, render(value, review))
    print("Results.md", digest(RESULT))


if __name__ == "__main__":
    main()
