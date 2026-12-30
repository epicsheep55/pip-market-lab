"""PIP-470. Fabricated receipts against the standalone PIP-464 components.

Both component checks explicitly disclaim full-calendar completeness. They
expect a caller to authenticate all admissions and opening refusals. This
demonstrates why that link matters. It does not test an integrated driver.
"""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import runpy

IDEAS = Path(__file__).resolve().parents[3] / "ideas" / "next"
PINS = {
    "Protocol.md": "e6dcdb6b89008d7ab7db1f6a44290746a4b1055e2873cef6a25443335f86a8f5",
    "critic/books.py": "f17fedf5136f92424c5a796bf63a034fa49999330988ef589dbe633a44761b44",
    "critic/endpoint.py": "e5247eb31066bf0fb8ea70b19aa664369e4fbd4a2dd71298dacaf4f90fbcc6f7",
    "residual/custody.py": "0d19662a10465b5f7535b32095a5a0366674f0a0cabe2ab6efe89e536b8ef671",
}
ARMS = (("kucoin", 0), ("kucoin", 200), ("binance", 0), ("binance", 200))
EXTRA = 750


def receipt(d, arm, state):
    """Fixed examples only. No source price, signal or booking replay."""
    feed, micro = arm
    row = dict(d=d, feed=feed, micro=micro, symbol="BNB", hours=24,
               entry=d + 1, cap=D(".62"))
    if state == "refusal":
        return dict(row, exit=None, status="open_refusal", reason="open",
                    units=D(0), buy=D(0), sell=D(0), debit=D(0), credit=D(0), net=D(0))
    loss = state == "loss"
    debit = D(".61081" if micro else ".61061")
    credit = D((".426373" if micro else ".426573") if loss else
               (".6152839" if micro else ".6154839"))
    return dict(row, exit=d + (2 if loss else 25), status="sold",
                reason="stop" if loss else "time", units=D(".0061"), buy=D(100),
                sell=D(70 if loss else 101), debit=debit, credit=credit, net=credit - debit)


def endings(rows):
    return {arm: D(8) + sum(r["net"] for r in rows if (r["feed"], r["micro"]) == arm)
            for arm in ARMS}


def rejected(call):
    try:
        call()
    except ValueError:
        return True
    return False


def verify():
    for rel, pin in PINS.items():
        assert sha256((IDEAS / rel).read_bytes()).hexdigest() == pin, rel
    books = runpy.run_path(str(IDEAS / "critic/books.py"))["books"]
    score = runpy.run_path(str(IDEAS / "critic/endpoint.py"))["check"]
    custody = runpy.run_path(str(IDEAS / "residual/custody.py"))
    # Exactly 25 shared sales per block, plus one group with two refusals
    # and two losses. Removing that group does not change shared sale counts.
    appointments = sorted([2184*b + 30*j for b in range(4) for j in range(25)] + [EXTRA])
    prior = Counter((d, "BNB", 24, f, m) for d in appointments for f, m in ARMS)
    observed = Counter((d, f, m, "open_refusal" if d == EXTRA and f == "kucoin" else "sold")
                       for d in appointments for f, m in ARMS)
    clean = [receipt(d, arm, "gain" if d != EXTRA else
                     ("refusal" if arm[0] == "kucoin" else "loss"))
             for d in appointments for arm in ARMS]
    omitted = [r for r in clean if r["d"] != EXTRA]
    erased = [receipt(EXTRA, (r["feed"], r["micro"]), "refusal")
              if r["d"] == EXTRA else r for r in clean]
    changed = [dict(r, symbol="ZEC") if r["d"] == 0 else r for r in clean]
    moved = [dict(r, d=EXTRA+6, entry=EXTRA+7, exit=None if r["exit"] is None else EXTRA+8)
             if r["d"] == EXTRA else r for r in clean]
    results = {}
    for name, rows in (("intact", clean), ("omit_all_four", omitted),
                       ("erase_two_fills", erased), ("rename_all_arms", changed),
                       ("move_whole_decision", moved)):
        # Give the component internally consistent reported balances, then
        # challenge each claim against the separate fixed controls above.
        assert books(rows, endings(rows))
        fields = "d symbol hours feed micro status net".split()
        passed, floors, sold = score([{f: r[f] for f in fields} for r in rows])
        committed = Counter(tuple(r[x] for x in fields[:5]) for r in rows)
        statuses = Counter(tuple(r[x] for x in ("d", "feed", "micro", "status")) for r in rows)
        assert (committed == prior and statuses == observed) == (name == "intact")
        assert list(sold) == [25] * 4
        assert passed == (name in {"omit_all_four", "erase_two_fills"})
        results[name] = dict(passed=passed, first_floor=str(floors[0]),
                             first_protected=str(floors[0]-D(".0044739")),
                             sold_together=list(sold), decisions=len(rows) // 4,
                             sold_legs=sum(r["status"] == "sold" for r in rows),
                             admissions_match=committed == prior,
                             opening_statuses_match=statuses == observed)
    assert results["erase_two_fills"]["admissions_match"]
    assert results["rename_all_arms"]["opening_statuses_match"]
    balances = endings(clean)
    pooled = dict.fromkeys(ARMS, sum(balances.values()) / 4)
    assert len(set(balances.values())) == 4 and rejected(lambda: books(clean, pooled))
    assert rejected(lambda: books(erased, balances)) and rejected(lambda: books(omitted, balances))

    # Validity of a frame is distinct from availability by the decision time.
    frame = tuple(dict(feed=f, symbol=s, hour=-1, publication=0, receipt=1800,
                       revision=0, final=True, open=D(100), low=D(90), close=D(95))
                  for f, s in custody["ORDER"])
    assert not custody["parse"](-1, frame)[1]
    for f in ("kucoin", "binance"):
        late = tuple(dict(r, receipt=1801) if r["feed"] == f and r["symbol"] == "BNB"
                     else r for r in frame)
        useful, errors = custody["parse"](-1, late)
        assert errors and (f, "BNB") not in useful and len(useful) == 13
    future = tuple(dict(r, hour=1, publication=7200, receipt=7200) for r in frame)
    assert not custody["parse"](1, future)[1] and all(r["receipt"] > 1800 for r in future)
    return dict(synthetic=True, cases=results, pooled_cash_rejected=True,
                original_balances_detect_loss_erasure=True, deadline_symmetric=True,
                changed_cases_detected_by_external_checks=4, fresh_sales=0,
                limit="The components explicitly delegate full-calendar and opening checks to the caller.",
                next_test="Bind every review, joint intent and opening result in the complete driver.")


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
