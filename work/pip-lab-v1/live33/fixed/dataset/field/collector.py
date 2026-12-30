"""Pure one-pair evidence projection. No clock reads, I/O, routing or scoring."""


class Pair:
    """One original assignment. All clocks and observations are supplied by the caller."""

    __slots__ = ("_method", "_bps", "_amount", "_begin", "_clock", "_previous",
                 "_entry", "_sale", "_pending", "_closed", "_complete")

    EVENTS = frozenset(("entry_refused", "sale_refused", "aborted", "unsupported",
                        "invalid", "expired", "timeout"))
    REASONS = frozenset((
        "unknown aborted unsupported invalid expired timeout cooldown rate_limit http "
        "unavailable stale_or_invalid malformed split_refused wrong_pool route_refused "
        "amount_mismatch impact price_band preflight market_expired clock batch_elapsed "
        "pair_elapsed rate_changed check_failed account chart deferral impact_unknown "
        "invalid_input no_reader pair_expired pair_mismatch pair_missing pair_time "
        "quantity_missing rate_invalid reader_error recency safety setup size_changed"
    ).split()) | frozenset(
        side + "_" + code for side in ("entry", "exit") for code in (
            "asset_or_amount bridge bridge_impact cooldown direct_required estimate_impact "
            "expired_or_missing fee_invalid http http_400 impact impact_unknown intermediate "
            "invalid_amount malformed market_expired preview_inputs preview_invalid "
            "preview_price preview_refused rate_limit response route_inconsistent "
            "route_refused setup slippage split_refused stale_or_invalid timeout "
            "unavailable unexpected_fields wrong_pool"
        ).split()
    ) | frozenset(
        side + "_" + edge + "_" + code
        for side in ("entry", "exit") for edge in ("candidate", "bridge")
        for code in ("bad_bps", "alternatives3", "alternatives_other", "both3",
                     "both_other", "malformed", "unknown")
    )

    @staticmethod
    def _units(x):
        return type(x) is int and 0 < x < 2**64

    @staticmethod
    def _time(us, ns):
        return (type(us) is int and 0 < us < 2**63 and
                type(ns) is int and 0 <= ns < 2**64)

    def __init__(self, method, amount, begin_us, begin_ns, previous=None):
        if not (type(method) is str and method in ("order", "build") and
                self._units(amount) and 500000 <= amount <= 1000000 and amount % 10000 == 0
                and self._time(begin_us, begin_ns)
                and (previous is None or (type(previous) is tuple and len(previous) == 2
                                         and self._time(*previous)))):
            raise ValueError("invalid assignment")
        self._method = "order" if method == "order" else "build"
        self._bps = 74 if method == "order" else 75
        self._amount = amount
        self._begin = self._clock = (begin_us, begin_ns)
        self._previous = previous
        self._entry = self._sale = self._pending = None
        self._closed = self._complete = False

    @property
    def last_dispatch(self):
        """Carry this tuple across all calls, including failed attempts."""
        return self._previous

    def _require(self, ok):
        if self._closed:
            raise ValueError("attempt closed")
        if not ok:
            self._closed = True
            self._pending = self._entry = self._sale = None
            raise ValueError("inconsistent observation")

    def _advance(self, us, ns):
        self._require(self._time(us, ns) and us >= self._clock[0] and ns >= self._clock[1])
        self._clock = (us, ns)

    def start(self, side, method, bps, amount, us, ns):
        """Record the actual method, direction and debit immediately before the reader call."""
        entry = self._entry is None
        self._require(self._pending is None and self._sale is None
                      and type(side) is str and side == ("entry" if entry else "sale")
                      and type(method) is str and method == self._method
                      and type(bps) is int and bps == self._bps
                      and self._units(amount) and amount == (self._amount if entry else self._entry[2]))
        self._advance(us, ns)
        if self._previous is not None:
            self._require(us - self._previous[0] >= 2_100_000 and ns - self._previous[1] >= 2_100_000_000)
        self._previous = (us, ns)
        self._pending = (amount, us, ns)

    def receive(self, side, amount, nominal, minimum, us, ns):
        """Bind the independently observed input and both original outputs to this call."""
        entry = self._entry is None
        self._require(self._pending is not None and type(side) is str
                      and side == ("entry" if entry else "sale")
                      and self._units(amount) and amount == self._pending[0]
                      and self._units(nominal) and self._units(minimum) and minimum <= nominal)
        self._advance(us, ns)
        leg = (amount, nominal, minimum, self._pending[1], self._pending[2], us, ns)
        if entry:
            self._entry = leg
        else:
            self._sale = leg
        self._pending = None

    def _header(self, event, reason):
        return dict(method=self._method, bps=self._bps, amount=self._amount, event=event, reason=reason)

    def fail(self, event, reason):
        """Close on the first known failure. No arbitrary message survives."""
        self._require(type(event) is str and event in self.EVENTS)
        self._require(not (event == "sale_refused" and self._entry is None))
        sale_started = self._entry is not None and (self._pending is not None or self._sale is not None)
        self._require(not (event == "entry_refused" and sale_started))
        if type(reason) is not str or len(reason) > 48 or reason not in self.REASONS:
            reason = "unknown"
        if ((event == "entry_refused" and reason.startswith("exit_")) or
                (event == "sale_refused" and reason.startswith("entry_"))):
            reason = "unknown"
        # A parser can refuse after receipt. A split code must still describe
        # the most recent local dispatch, even under a generic failure event.
        if (reason in ("split_refused","entry_split_refused","exit_split_refused") or
                reason.startswith(("entry_candidate_","exit_candidate_","entry_bridge_","exit_bridge_"))):
            if ((self._entry is None and self._pending is None) or
                    (reason.startswith("entry_") and sale_started) or
                    (reason.startswith("exit_") and not sale_started) or
                    (event == "sale_refused" and not sale_started)):
                reason = "unknown"
        self._closed = True
        self._pending = self._entry = self._sale = None
        return self._header(event, reason)

    def finish(self, finish_us, finish_ns, checks_ok, fresh_now):
        """Seal validation completion. Review and later freshness checks are external."""
        self._require(self._sale is not None and self._pending is None
                      and type(checks_ok) is bool and type(fresh_now) is bool)
        self._advance(finish_us, finish_ns)
        batch_ns = finish_ns - self._begin[1]
        pair_ns = finish_ns - self._entry[4]
        if batch_ns >= 20_000_000_000 or finish_us-self._begin[0] >= 20_000_000:
            return self.fail("expired", "batch_elapsed")
        if pair_ns > 12_000_000_000 or finish_us-self._entry[3] > 12_000_000:
            return self.fail("expired", "pair_elapsed")
        # Test full precision first. Round elapsed values down only for serialization.
        self._closed = self._complete = True
        return dict(self._header("pair", "observed"),
                    begin_us=self._begin[0], buy_us=self._entry[3], sale_us=self._sale[3],
                    finish_us=finish_us, batch_us=batch_ns//1000, pair_us=pair_ns//1000,
                    minimum=self._sale[2], exact_lot=True, checks_ok=checks_ok, fresh_now=fresh_now)

    def measures(self):
        """Private anonymous detail, never an additional key in the study record."""
        if not self._complete:
            return None
        keys = ("amount","nominal","minimum","dispatch_us","dispatch_ns","receipt_us","receipt_ns")
        return {"entry": dict(zip(keys,self._entry)), "sale": dict(zip(keys,self._sale))}
