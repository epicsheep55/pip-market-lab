"""Closed synthetic receipt test. The isolated loader binds only pinned trial03 sources."""
from decimal import Decimal
from time import monotonic_ns, time

from agents.proof import quote_problem, quoted_costs, recent_sale, route_risk
from agents.risk import rug_issues
from agents.trade import plan_and_limits
from data.entry_quotes import clear_quote, enrich_quotes
from data.market_checks import _request
from data.recheck import bind_pair, recheck
from data.reference_rate import Stamp, capture, reference_usdc
from data.route_preview import eligible, priced
from data.select_preview import disconnected, reference_options


def wall():
    return time(), monotonic_ns()


def hold(reason, tape=None):
    return dict(synthetic=True, authority=False, status="hold", reason=reason,
                inputs=tape.inputs if tape else [], templates=tape.templates if tape else [])


def _bind(fixture, memory, dispatch):
    """Internal dependencies come from proof.py. The returned adapter takes no transport."""
    async def replay(units, *, lane="ordinary", fault="none"):
        if type(units) is not int or units not in (400000, 600000, 800000):
            return hold("size")
        if type(lane) is not str or lane not in (
                "ordinary", "guarded_order", "guarded_build", "study_order", "study_build"):
            return hold("lane")
        if type(fault) is not str or fault not in (
                "none", "entry_amount", "reverse_amount", "stale_entry", "stale_reverse",
                "entry_impact", "reverse_impact", "entry_75", "reverse_75", "reported_75", "wrong_cycle"):
            return hold("fault")
        c, book = fixture(units)
        plan, limits = plan_and_limits(c, book)
        debit = Decimal(str(plan.amount))
        if (limits.mode != "balance_no_pause" or debit*1000000 != units
                or limits.min_entry != Decimal(".40") or limits.max_entry != Decimal(".80")):
            return hold("plan")
        if debit + Decimal(str(plan.gas_usd)) > min(limits.max_entry, Decimal(str(book["equity"]))/10):
            return hold("cost_cap")
        now, tick = wall()
        stamp = Stamp(now, tick, 0, 0.)
        proof = capture(c, cycle=17, slot=5000, block=4990, raw_usdc=Decimal(1),
                        price_clock=stamp, mint_clock=stamp)
        cycle = 18 if fault == "wrong_cycle" else 17
        def scope():
            return (cycle == 17 and disconnected(book, "live", True)
                    and book["reference_only"] is True and plan_and_limits(c, book) == (plan, limits)
                    and not rug_issues(c, time()) and recent_sale(c, time()) and eligible(c, time()))
        if (reference_usdc(c, proof, cycle=cycle, now=now, tick_ns=tick) != 1. or not scope()
                or not priced(c, 1.)):
            return hold("evidence")
        method = "Build" if lane.endswith("build") else "Order"
        tape = memory(c, method, units, fault)
        review = []
        if lane == "ordinary":
            # A separate ordinary-reader unit test, never a fallback or a reference record.
            q = await enrich_quotes(tape, c, plan)
        else:
            chosen = reference_options(book, c, plan.amount, mode="live", watching=True,
                disarmed=scope, cycle=cycle, proof=proof, clock=wall, reference_usdc=reference_usdc,
                eligible=eligible, priced=priced, on_selected=review.append)
            if chosen is None or len(review) != 1:
                return hold("selector")
            if lane.startswith("study_"):
                q = await dispatch(tape, c, plan, method=method, usdc=chosen["usdc"],
                                   reference_guard=chosen["reference_guard"], request=_request)
            elif lane == "guarded_order":
                # Explicit incompatibility probe. Never turn a refusal into an ordinary call.
                q = await enrich_quotes(tape, c, plan, reference_guard=chosen["reference_guard"],
                                        usdc=chosen["usdc"])
            else:
                q = await enrich_quotes(tape, c, plan, **chosen)
            q = recheck(q, plan, bind_pair(review[0], q), *wall(),
                        clear_quote=clear_quote, quote_problem=quote_problem)
        if not q.quote_full:
            if q != clear_quote(q, q.quote_status):
                raise AssertionError("partial evidence escaped")
            return hold(q.quote_status, tape)
        now, tick = wall()
        if (not scope() or reference_usdc(c, proof, cycle=cycle, now=now, tick_ns=tick) != 1.
                or quote_problem(q, plan, now) or tape.inputs != [units, q.tokens_quote_raw]
                or tape.next != q.return_quote_raw
                or [r["input"] for r in tape.templates] != tape.inputs
                or [r["minimum"] for r in tape.templates] != [q.tokens_quote_raw, q.return_quote_raw]
                or (q.quote_usdc_price is not None if lane == "ordinary" else q.quote_usdc_price != 1.)):
            return hold("review", tape)
        if [r["bps"] for r in tape.templates] != ([74, 74] if method == "Order" else [75, 75]):
            return hold("reported_bps", tape)
        if q.impact_pct > 1:
            return hold("impact", tape)
        debit_raw, net_raw, fees = quoted_costs(q, plan)
        reason = route_risk(q, plan, now)
        return dict(synthetic=True, authority=False, status="receipt_only", inputs=tape.inputs,
                    templates=tape.templates,
                    reverse_minimum=q.return_quote_raw, bound_rate=q.quote_usdc_price,
                    fee_estimate=int(fees), net_before_rent=int(net_raw), required=int(debit_raw*Decimal(".95")),
                    reason=reason)
    return replay
