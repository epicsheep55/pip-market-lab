"""Check recorded clocks, review labels and one-to-one sale links. No pricing."""
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import product


START = {"full": datetime(2025, 8, 1, tzinfo=UTC),
         "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
STEP = 6 * HOUR
CASES = list(product(START, ("kucoin", "binance"), ("0", "200")))
LABELS = ("blank", "busy", "late", "close", "open", "bought")


def _require(ok, detail):
    if not ok:
        raise ValueError(detail)


def _case(row):
    return row["window"], row["feed"], row["micro"]


def _stamp(t):
    return t.strftime("%Y-%m-%dT%H:00Z")


def _forced(symbol, decision, occupied_to):
    if not symbol:
        return "blank"
    if occupied_to is not None and decision <= occupied_to:
        return "busy"
    if decision + 73 * HOUR >= END:
        return "late"
    return None  # No inference between close refusal, open refusal and purchase.


def _exit(sale, case, decision, symbol):
    _require(_case(sale) == case and sale["decision"] == _stamp(decision)
             and sale["symbol"] == symbol, "sale does not match bought review")
    _require(sale["entry"] == _stamp(decision + HOUR), "entry clock")
    end = datetime.fromisoformat(sale["exit"])
    _require(_stamp(end) == sale["exit"] and end < END, "exit clock")
    delay = end - decision
    _require((sale["reason"] == "time" and delay == 73 * HOUR) or
             (sale["reason"] == "stop" and HOUR <= delay <= 72 * HOUR),
             "exit reason and clock")
    return end


def proof(sales, reviews, accounts, agreement):
    """Consume each original row once, in table order. Indices are zero-based."""
    try:
        return _proof(sales, reviews, accounts, agreement)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError("missing or malformed review input") from exc


def _proof(sales, reviews, accounts, agreement):
    _require([_case(a) for a in accounts] == CASES, "account identities or order")
    for key, value in (("entry_delay_hours", 1), ("hold_hours", 72),
                       ("missing", 0), ("unresolved", 0)):
        _require(type(agreement[key]) is int and agreement[key] == value, key)
    totals, usage, results = Counter(), Counter(), []
    decisions, processed = {}, {}
    ir = i_sale = at_exit = blank_occupied = blank_late = busy_late = 0
    for account in accounts:
        case = _case(account)
        window, feed, micro = case
        counts, flags = Counter(dict.fromkeys(LABELS, 0)), Counter()
        occupied_to, stops = None, 0
        start_index, sale_index = ir, i_sale
        for slot in range((END - START[window]) // STEP):
            decision = START[window] + slot * STEP
            row = reviews[ir]
            stamp = _stamp(decision)
            _require(_case(row) == case and row["decision"] == stamp,
                     f"review calendar or identity at index {ir}")
            symbol, status = row["symbol"], row["status"]
            _require(type(symbol) is str and symbol == symbol.strip(), f"symbol {ir}")
            _require(decisions.setdefault((feed, stamp), symbol) == symbol,
                     f"inconsistent recorded nomination {ir}")
            forced = _forced(symbol, decision, occupied_to)
            occupied = occupied_to is not None and decision <= occupied_to
            late = decision + 73 * HOUR >= END
            at_exit += decision == occupied_to
            blank_occupied += not symbol and occupied
            blank_late += not symbol and late
            busy_late += bool(symbol) and occupied and late
            if forced:
                _require(status == forced and row["used"] == "", f"expected {forced} at {ir}")
            else:
                _require(status in ("close", "open", "bought"), f"free review {ir}")
                key = feed, micro, stamp
                repeated = key in processed
                _require(row["used"] == ("shared_day" if repeated else "computed"),
                         f"first or repeated flag {ir}")
                _require(processed.setdefault(key, status) == status,
                         f"repeated review outcome {ir}")
                flags[("repeated_" if repeated else "first_") + status] += 1
                if status == "bought":
                    sale = sales[i_sale]
                    occupied_to = _exit(sale, case, decision, symbol)
                    stops += sale["reason"] == "stop"
                    i_sale += 1
            counts[status] += 1
            ir += 1
        expected = dict(sales=counts["bought"], stops=stops, refused_close=counts["close"],
                        refused_open=counts["open"], missing=0, unresolved=0)
        for name, value in expected.items():
            _require(account[name] == str(value), f"{case} {name}")
        _require(account["problem"] == "" and i_sale-sale_index == counts["bought"],
                 f"{case} settlement coverage")
        totals.update(counts)
        usage.update(flags)
        results.append(dict(window=window, feed=feed, micro=micro, first_review_index=start_index,
                            first_sale_index=sale_index, reviews=ir-start_index,
                            counts=dict(counts), usage=dict(flags)))
    _require(ir == len(reviews) and i_sale == len(sales), "extra review or sale")
    _require(dict(usage) == agreement["usage"] and
             all(type(n) is int for n in agreement["usage"].values()), "agreement usage")
    return dict(accounts=results, reviews=ir, matched_sales=i_sale, counts=dict(totals),
                usage=dict(usage), reviews_at_exit_hour=at_exit,
                blank_while_occupied=blank_occupied, blank_in_late_zone=blank_late,
                busy_in_late_zone=busy_late,
                scope="Recorded refusals and repeat flags only. No selection or price review.")
