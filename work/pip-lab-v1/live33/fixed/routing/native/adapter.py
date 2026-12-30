"""Pure decoder adapter. All dependencies and the synthetic fixture are bound by the lab loader."""
from copy import deepcopy
from dataclasses import fields, is_dataclass, replace
from decimal import Context, Decimal, localcontext
from fractions import Fraction
import json
import math


def _require(condition):
    if not condition:
        raise ValueError


def _same(a, b):
    """Type-sensitive equality, including the nested fields of frozen models."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return (all(type(k) is str for k in a) and a.keys() == b.keys()
                and all(_same(a[k], b[k]) for k in b))
    if type(a) in (tuple, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if is_dataclass(b):
        return all(_same(getattr(a, key.name), getattr(b, key.name)) for key in fields(b))
    if type(a) is float:
        return math.isfinite(a) and a.hex() == b.hex()
    if type(a) is Decimal:
        return a.is_finite() and a.as_tuple() == b.as_tuple()
    return type(a) in (str, int, bool, type(None)) and a == b


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        _require(key not in obj)
        obj[key] = value
    return obj


def _reject_constant(_):
    raise ValueError


def _clean(obj, depth=0):
    _require(depth <= 20)
    if type(obj) is dict:
        _require(len(obj) <= 128 and all(type(k) is str and len(k) <= 128 for k in obj))
        return {k: _clean(v, depth+1) for k, v in obj.items()}
    if type(obj) is list:
        _require(len(obj) <= 256)
        return [_clean(v, depth+1) for v in obj]
    _require(obj is None or type(obj) is bool or type(obj) is int and abs(obj) < 2**64
             or type(obj) is float and math.isfinite(obj)
             or type(obj) is str and len(obj) <= 196608)
    return obj


def _body(value):
    if type(value) is str:
        _require(len(value.encode("utf8")) <= 196608)
        value = json.loads(value, object_pairs_hook=_unique, parse_constant=_reject_constant)
    _require(type(value) is dict)
    body = _clean(value)
    _require(len(json.dumps(body, ensure_ascii=True, allow_nan=False)) <= 196608)
    return body


def _timed(clocks):
    _require(type(clocks) is tuple and len(clocks) == 6)
    samples = []
    for stamp in clocks:
        _require(type(stamp) is tuple and len(stamp) == 2)
        wall, tick = stamp
        _require(type(wall) is float and 0 < wall < 253402300800
                 and type(tick) is int and 0 <= tick < 2**64)
        samples.append((Fraction(str(wall)), Fraction(tick, 10**9)))
    for i in (0, 1):
        selected, entry, done, reverse, finish, review = [s[i] for s in samples]
        _require(selected <= entry <= done <= reverse <= finish <= review)
        _require(reverse-entry >= Fraction(21, 10) and finish-entry <= 12
                 and finish-selected < 20 and review-entry <= 60)


def _leg(reader, c, point, data, expected, src, dst, raw, rate):
    body = _body(data)
    nominal = reader._raw(body["outAmount"])
    reader._route(c, body, src, dst, raw, nominal)
    # This calls the existing parse_build with its instruction/account checks,
    # then enforces the existing price limits on nominal and minimum output.
    minimum, impact = reader.measure(body, point, c, src, dst, raw, usdc=rate)
    _require(type(minimum) is int and 0 < minimum <= nominal and 0 <= impact <= 1.)
    _require(minimum == reader._raw(body["otherAmountThreshold"])
             and minimum == (nominal*9925 + 9999)//10000)
    # An equally priced alternative can share the exact same minimum.
    _require(_same(body, expected))
    return nominal, minimum, impact


def _hold(stage):
    return dict(status="hold", reason=stage, synthetic=True, authority=False)


def _bind(engine, trusted):
    """Only the local, externally pinned loader supplies the dependency set and template."""
    sealed = deepcopy(trusted)

    def checked(row):
        stage = "envelope"
        try:
            _require(all(type(k) is str for k in row) and row.keys() == sealed.keys())
            for field in ("profile", "candidate", "cycle", "proof", "plan", "point"):
                stage = field
                _require(_same(row[field], sealed[field]))
            c, profile, proof = row["candidate"], row["profile"], row["proof"]
            plan, point, cycle = row["plan"], row["point"], row["cycle"]
            stage = "plan"
            original, limits = engine.native_plan(c, profile)
            _require(_same(plan, original) and limits.mode == "balance_no_pause"
                     and limits.min_entry == Decimal(".40") and limits.max_entry == Decimal(".80"))
            native = Decimal(str(plan.amount))*1_000_000
            _require(native == 400000)
            size = engine.size_case(profile, raw=400000, native_raw=int(native), rate=proof.raw_usdc)
            _require(size is not None and size.minimum_shortfall_usd == 0)
            stage = "clocks"
            clocks = row["clocks"]
            _timed(clocks)
            _require(_same(clocks, sealed["clocks"]))
            stage = "evidence"
            reader = engine.reader
            _require(reader.SLIP == 75 and c.quote_mint == reader.USDC
                     and c.token_program == reader.TOKEN_PROGRAM
                     and c.migration_source == "Solana finalized · PumpSwap")
            rate = None
            for now, tick_ns in clocks:
                current = engine.reference_usdc(c, proof, cycle=cycle, now=now, tick_ns=tick_ns)
                _require(type(current) is float and Decimal(str(current)) == size.assumed_usd_per_usdc
                         and (rate is None or current == rate) and reader.eligible(c, now) is True
                         and reader.priced(c, current) is True and not engine.rug_issues(c, now)
                         and engine.recent_sale(c, now) is True)
                rate = current

            stage = "entry"
            nominal, minimum, impact = _leg(reader, c, point, row[stage], sealed[stage],
                                           reader.USDC, c.mint, size.input_micro_usdc, rate)
            stage = "reverse"
            returned, guaranteed, reverse_impact = _leg(reader, c, point, row[stage], sealed[stage],
                                                        c.mint, reader.USDC, minimum, rate)
            stage = "review"
            # Deliberately local and anonymous. Never emit a reusable candidate or instructions.
            local = replace(c, source="mock", quote_full=True, quote_status="verified",
                            quote_at=clocks[1][0], exit_quote_at=clocks[3][0],
                            entry_quote_raw=size.input_micro_usdc, tokens_quote_raw=minimum,
                            return_quote_raw=guaranteed, quote_pool=c.pair, quote_mint_in_scope=c.mint,
                            impact_pct=max(impact, reverse_impact), quote_usdc_price=rate)
            at = clocks[-1][0]
            _require(not engine.quote_problem(local, plan, at))
            debit, net, fees = engine.quoted_costs(local, plan)
            _require(engine.route_risk(local, plan, at)
                     == "Entry and immediate exit could cost over 5% before rent")
            _require(net < debit * Decimal(".95") and all(v == int(v) for v in (debit, net, fees)))
            return dict(status="priced_fixture", reason="after_cost_veto", synthetic=True,
                        authority=False, entry_input=size.input_micro_usdc, entry_nominal=nominal,
                        entry_minimum=minimum, reverse_input=minimum, reverse_nominal=returned,
                        reverse_minimum=guaranteed, assumed_fees_micro_usd=int(fees),
                        net_before_rent_micro_usd=int(net), required_net_micro_usd=int(debit*Decimal(".95")))
        except Exception:
            return _hold(stage)

    def assess(**row):
        """Inspect two already supplied response objects or JSON strings. No I/O or requests."""
        with localcontext(Context(prec=96)):
            return checked(row)
    return assess
