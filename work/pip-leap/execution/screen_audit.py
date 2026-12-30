"""Read only the three public summaries and print the original-size screen audit."""
import csv
from decimal import Decimal as D
from pathlib import Path

OUT = Path(__file__).resolve().parents[3] / "outputs"
REPLAY = OUT / "Pip-Market-Replay"
FRESH, STOP = "fresh size required", "opening stop"
CAP = D(".82")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def margin(p, net, limit):
    return net - p * (1 - D(limit) / 100)


def opening_possible(upper_net, cost):
    return upper_net > D(".85") * cost


def screen(row):
    """Saved screening amount only. Never extrapolate a receipt to another amount."""
    p, net, fee, resized = map(D, (row[k] for k in
        ("screen_usdc", "immediate_net_usd", "round_trip_network_usd", "resized_usdc")))
    check(p > 0 and net >= 0 and fee >= 0 and resized > 0, "invalid amount")
    check(p != resized, "unexpected equal-size record needs separate review")
    check(row["current"] in ("True", "False"), "missing recorded impact / gap verdict")
    check(row["one_new_account"] in (STOP, FRESH) and
          row["two_new_accounts"] in (STOP, FRESH), "unknown opening status")
    gap = 100 * (p - net) / p
    # The impact inputs are absent. Respect the saved composite veto.
    current = row["current"] == "True" and margin(p, net, "5") >= 0
    m = margin(p, net, "4.75")
    # Synthetic adverse case at the original size. The fixed fee is already in net.
    adverse = (net + fee) * D(".99") - fee
    cap = p + fee <= CAP
    tight = current and m >= 0
    stress = current and margin(p, adverse, "5") >= 0
    return dict(gap=gap, margin=m, current=current, tight=tight, cap=cap,
                tight_cap=tight and cap, stress=stress, stress_cap=stress and cap,
                stress_tight=tight and margin(p, adverse, "4.75") >= 0,
                one=row["one_new_account"], two=row["two_new_accounts"])


def inputs():
    method = (REPLAY / "Method.md").read_text(encoding="utf-8-sig")
    for phrase in ("1% impact and 5% resale", "at most 4.75%", "zero confirmed fills",
                   "above 85%", "all seven still differ", "no paired executable"):
        check(phrase in method, "review changed Method.md before using the audit")
    rows = read(REPLAY / "Reviews.csv")
    controls = read(OUT / "Pip-Markets" / "Eight.csv")
    check(len(rows) == len({r["cycle"] for r in rows}) == 7, "review count")
    check(len(controls) == len({r["symbol"] for r in controls}) == 8, "control count")
    for r in rows:
        v = screen(r)
        check(abs(v["gap"] - D(r["gap_pct"])) < D("1e-12"), "gap mismatch")
        check(str(v["tight"]) == r["tight"] and str(v["current"]) == r["current"],
              "saved decision mismatch")
    return rows, controls


def total(rows, column="price_model_net_usd"):
    if any(not r.get(column) for r in rows):
        return None
    return sum((D(r[column]) for r in rows), D(0))


def report():
    rows, controls = inputs()
    decisions = [(r, screen(r)) for r in rows]
    print("# Entry screen audit for 26 December 2026\n")
    print("Seven prior approvals, zero confirmed fills. P and I are the original ticket in USDC "
          "and its immediate net USD value. The gap is 100 × (P − I) / P. I already includes both "
          "network allowances. The current column preserves the recorded 1% impact and 5% resale "
          "decision. The summaries omit raw impact. Tight adds I ≥ 0.9525P. Only the final column "
          "uses subsequent prices.\n")
    print("|Cycle|Asset|P|I|Gap %|Current|Tight|Tight margin USD|P + fees ≤ 0.82|Two new|Resized USDC|Later model USD|")
    print("|---|---|---:|---:|---:|---|---|---:|---|---|---:|---:|")
    for r, a in decisions:
        verdict = lambda key: "pass" if a[key] else "fail"
        print(f'|{r["cycle"]}|{r["asset"]}|{r["screen_usdc"]}|{r["immediate_net_usd"]}|'
              f'{a["gap"]:.6f}|{verdict("current")}|{verdict("tight")}|{a["margin"]:+.10f}|'
              f'{verdict("cap")}|{a["two"]}|{r["resized_usdc"]}|{r["price_model_net_usd"]}|')
    print("\n## Approval changes at the original sizes\n")
    print("|Rule|Retained|Excluded cycles|Later model USD|")
    print("|---|---:|---|---:|")
    for key, label in [(None, "Prior approvals"), ("current", "Current"), ("tight", "Tight"),
                       ("cap", "Principal plus fees only"), ("tight_cap", "Tight plus cap"),
                       ("stress", "Current plus synthetic haircut"),
                       ("stress_tight", "Tight plus synthetic haircut"),
                       ("stress_cap", "Current plus synthetic haircut and cap")]:
        selected = [r for r, a in decisions if key is None or a[key]]
        denied = ", ".join(r["cycle"] for r in rows if r not in selected)
        value = total(selected) if selected else None
        print(f'|{label}|{len(selected)}|{denied or "—"}|{value if value is not None else "—"}|')
    removed = [r for r, a in decisions if a["current"] and not a["tight"]]
    if removed and total(removed) and all(D(r["price_model_net_usd"]) < 0 for r in removed):
        largest = min(removed, key=lambda r: D(r["price_model_net_usd"]))
        fraction = D(largest["price_model_net_usd"]) / total(removed)
        print(f'\nThe tighter rule excludes {len(removed)} additional losses totaling '
              f'${-total(removed)}. {largest["asset"]} accounts for {fraction:.1%} of the '
              'difference. These totals combine isolated illustrations. The next full bar, '
              'subsequent 15-minute price path and first low breaching the stop were '
              'unavailable at entry.')
    print("\nThe cap diagnostic assumes par, both fees within $0.82 and no deposits. "
          "The hypothetical haircut replaces I with 0.99 × (I + F) − F, where F is the fixed "
          "round-trip allowance. This differs from the later adverse sale column in Reviews.csv. "
          "Neither extra test is a saved veto. Empty selections have no observed returns.\n")
    print("## Funding and missing evidence\n")
    for key, name in (("one", "One new account"), ("two", "Two new accounts")):
        pending = sum(a[key] == FRESH for r, a in decisions)
        print(f"- {name} would leave {len(rows)-pending} opening failures and "
              f"{pending} unresolved. Between 0 and {pending} could remain eligible.")
    print("\nMethod.md requires initial net above 85% of total entry cost and uses a 97% "
          "optimistic mark less the exit allowance. The table uses saved funding labels. "
          "Every size changed, including with a reusable bridge. Withhold all seven until "
          "the exact entry amount and a simultaneous reverse quote for the resulting units, "
          "fees, account state and freshness can be checked. A later sale needs its own receipt. "
          "No quote can be scaled or inferred from later bars. No full-reuse result is supplied.\n")
    print("## Separate minimum-size control\n")
    excluded = [c for c in controls if D(c["minimum_usdt"]) > CAP]
    gross = [c["symbol"] for c in excluded if D(c["gross_pct"]) > 0]
    net = [(c["symbol"], c["modeled_pnl_on_0_82_usdt"]) for c in excluded
           if D(c["modeled_pnl_on_0_82_usdt"]) > 0]
    print(f'{len(excluded)}/{len(controls)} rows in Eight.csv fail the 0.82 USDT size check '
          f'with a minimum of {min(D(c["minimum_usdt"]) for c in controls)} USDT. '
          f'Gross positives were {", ".join(gross)}. Positive modeled P&L was '
          f'{", ".join(s+" +"+v+" USDT" for s,v in net)}. The bid came later. '
          "These are separate markets with no matched entry-time resale test. "
          "The seven review outcomes contain no net winners and no rejected comparison group. "
          "A false-rejection rate cannot be estimated. Repeated assets limit independence.\n")
    print("Sources are outputs/Pip-Market-Replay/{Method.md, Reviews.csv} and "
          "outputs/Pip-Markets/Eight.csv. Run screen_audit.py to print this report.")


if __name__ == "__main__":
    report()
