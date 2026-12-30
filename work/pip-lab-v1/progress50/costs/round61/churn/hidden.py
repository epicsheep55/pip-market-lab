"""PIP-431. Separate settled drawdown, unrealized peaks and current lot loss."""
from decimal import Decimal as D, Inexact, localcontext


def measure(events, trough):
    """Use input order for equal confirmation times. Never fund from open marks."""
    zero = D(0)
    open_drop = lot_loss = worst = zero
    open_at = lot_at = worst_at = None
    prior_settled = paper_peak = current_loss = zero
    settled = settled_high = peak = last_at = None
    with localcontext() as ctx:
        ctx.prec = 96
        ctx.traps[Inexact] = True
        for event in events:
            kind, at = event["kind"], event["at"]
            equity, base = event["equity"], event["base"]
            if any(type(x) is not D or not x.is_finite() for x in (equity, base)):
                raise ValueError("missing or inexact balance")
            if last_at is None:
                if kind != "start" or equity != base or equity != 8:
                    raise ValueError("expected settled opening balance of eight")
                settled = settled_high = peak = equity
                first = event
            elif at < last_at:
                raise ValueError("confirmation order changed")
            elif kind == "sale":
                if base != equity:
                    raise ValueError("a settled event cannot retain an open loss")
                settled = equity
                settled_high = max(settled_high, settled)
            elif kind == "mark":
                if base != settled:
                    raise ValueError("lot base differs from prior settlement")
                if settled_high - equity > open_drop:
                    open_drop, open_at = settled_high - equity, event
                if base - equity > lot_loss:
                    lot_loss, lot_at = base - equity, event
            else:
                raise ValueError("invalid path event")
            last_at = at
            peak = max(peak, equity)
            if peak - equity > worst:
                worst_at, worst = event, peak - equity
                prior_settled = settled_high - base
                paper_peak = peak - settled_high
                current_loss = base - equity  # negative for a gain in the current lot

        if last_at is None:
            raise ValueError("empty path")
        if (worst > 0 and trough != worst_at) or (worst == 0 and trough not in (None, first)):
            raise ValueError("trough differs from earliest largest combined drop")
        if prior_settled + paper_peak + current_loss != worst:
            raise ArithmeticError("drawdown components do not reconcile")
    return dict(open_drop=open_drop, open_at=open_at, lot_loss=lot_loss, lot_at=lot_at,
                prior_settled=prior_settled, paper_peak=paper_peak, current_loss=current_loss)


def tests():
    count = 0

    def path(*items):
        events = []
        for hour, kind, amount in ((0, "start", "8"), *items):
            if kind != "mark":
                balance = D(amount)
            at = f"2000-01-01T{hour:02d}:00Z"
            events.append(dict(kind=kind, at=at, hour=at, equity=D(amount), base=balance,
                               symbol="" if kind == "start" else "X",
                               decision="" if kind == "start" else "1999-12-31T18:00Z"))
        return events

    def verify(events, trough, open_drop, open_at, lot_loss, lot_at, prior, paper, current):
        nonlocal count
        expected = dict(open_drop=D(open_drop), open_at=None if open_at is None else events[open_at],
                        lot_loss=D(lot_loss), lot_at=None if lot_at is None else events[lot_at],
                        prior_settled=D(prior), paper_peak=D(paper), current_loss=D(current))
        result = measure(events, None if trough is None else dict(events[trough]))
        for k, value in expected.items():
            if result[k] != value or type(result[k]) is not type(value):
                raise AssertionError((k, result[k], value))
            count += 1

    verify(path(), None, "0", None, "0", None, "0", "0", "0")
    verify(path((1, "mark", "8.1"), (2, "sale", "8.2")), 0,
           "0", None, "0", None, "0", "0", "0")
    verify(path((1, "sale", "7.3")), 1, "0", None, "0", None, ".7", "0", "0")
    verify(path((1, "mark", "9.1"), (2, "sale", "7.9")), 2,
           "0", None, "0", None, ".1", "1.1", "0")
    # The later high must not affect an earlier trough. A gain can offset prior losses.
    verify(path((1, "sale", "7"), (2, "mark", "8.2"), (3, "mark", "7.1"),
                (4, "sale", "8.3"), (5, "mark", "9.9"), (6, "sale", "9.9")),
           3, ".9", 3, "0", None, "1", ".2", "-.1")
    # Different maxima for settled-high decline and loss on the individual lot.
    verify(path((1, "mark", "9"), (2, "sale", "7.8"), (3, "mark", "7.4"),
                (4, "mark", "7.4"), (5, "sale", "8.1"), (6, "mark", "7.6"),
                (7, "mark", "7.6"), (8, "sale", "8.1")),
           3, ".6", 3, ".5", 6, ".2", "1", ".4")
    tied = path((1, "mark", "7.75"), (1, "sale", "7.75"))
    verify(tied, 1, ".25", 1, ".25", 1, "0", "0", ".25")
    for series, trough in (
        ([], None), (tied, tied[2]), (tied, None),
        ([tied[0], dict(tied[1], base=D("7"))], tied[1]),
        ([tied[0], dict(tied[2], base=D("8"))], tied[2]),
        ([tied[0], dict(tied[1], equity=None)], tied[1]),
        ([*tied, dict(tied[2], at=tied[0]["at"])], tied[1]),
    ):
        try:
            measure(series, trough)
        except ValueError:
            count += 1
        else:
            raise AssertionError("invalid path or trough accepted")
    return count
