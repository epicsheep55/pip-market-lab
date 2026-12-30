"""Second numerical reader for one public Order reply. Pure standard library.

The caller binds scan, source, status, timing, request parameters and the actual
entry minimum used as raw for the return. No custody, cost or trade inference.
"""
from decimal import Decimal
from fractions import Fraction
import re


USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WSOL = "So11111111111111111111111111111111111111112"
_DIGITS = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BRIDGES = ("Raydium", "Raydium CLMM", "Raydium CP")
_TOP = 1 << 64


def _require(condition):
    if not condition:
        raise ValueError("independent quote conflict")


def _address(key):
    _require(type(key) is str and 32 <= len(key) <= 44)
    value = 0
    for symbol in key:
        digit = _DIGITS.find(symbol)
        _require(digit >= 0)
        value = value * 58 + digit
    leading = len(key) - len(key.lstrip("1"))
    _require(value > 0 and leading + (value.bit_length() + 7) // 8 == 32)


def _quantity(s):
    _require(type(s) is str and re.fullmatch(r"[1-9][0-9]{0,19}", s))
    value = int(s)
    _require(value < _TOP)
    return value


def _number(value):
    _require(type(value) in (int, float, Decimal))
    result = value if type(value) is Decimal else Decimal(str(value))
    _require(result.is_finite())
    return result


def _impact(data):
    # The primary is signed percentage points. Move the decimal point exactly
    # for the optional signed legacy ratio, without decimal-context rounding.
    readings = []
    if "priceImpact" in data:
        readings.append(_number(data["priceImpact"]))
    if "priceImpactPct" in data:
        ratio = data["priceImpactPct"]
        _require(type(ratio) is str and 0 < len(ratio) <= 40 and
                 re.fullmatch(r"-?[0-9]+(?:[.][0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?", ratio))
        sign, mantissa, power = Decimal(ratio).as_tuple()
        readings.append(Decimal((sign, mantissa, power + 2)))
    _require(readings and readings[0] == readings[-1])
    magnitude = readings[0].copy_abs()
    _require(magnitude <= 1)
    if not magnitude:
        return "0"
    # Do not allocate an unbounded expansion of an exponent from a public reply.
    _require(magnitude.adjusted() >= -1100)
    text = format(magnitude, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _group(steps, src, dst, target, token, seen):
    _require(steps and (not target or len(steps) == 1))
    pieces = []
    for step in steps:
        _require(type(step) is dict and step.get("candidateSwaps") in (None, []))
        info, weight = step["swapInfo"], step["bps"]
        _require(type(info) is dict and type(weight) is int and 1 <= weight <= 10_000)
        _require((info["inputMint"], info["outputMint"]) == (src, dst))
        if step.get("percent") is not None:
            _require(_number(step["percent"]) == Decimal(f"{weight//100}.{weight%100:02d}"))
        pool, label = info["ammKey"], info["label"]
        _address(pool)
        _require(type(label) is str and seen.setdefault(pool, label) == label)
        if target:
            _require(pool == token.pair and label == "Pump.fun Amm")
        else:
            _require(label in _BRIDGES and pool not in (token.pair, token.mint, USDC, WSOL))
        pieces.append((_quantity(info["inAmount"]), _quantity(info["outAmount"]), weight))
    total = sum(n for n, _, _ in pieces)
    delivered = sum(n for _, n, _ in pieces)
    _require(total < _TOP and delivered < _TOP and sum(w for _, _, w in pieces) == 10_000)
    slack = (len(pieces) - 1) * 10_000
    _require(all(abs(amount * 10_000 - total * w) <= slack for amount, _, w in pieces))
    return total, delivered


def _route(token, data, src, dst, raw, nominal):
    steps = data["routePlan"]
    _require(type(steps) is list and 1 <= len(steps) <= 6)
    seen = {}
    if token.quote_mint == USDC:
        debited, credited = _group(steps, src, dst, True, token, seen)
    else:
        # Exactly one audited hop, possibly several USDC/WSOL bridge portions.
        buying = src == USDC
        pivot = len(steps) - 1 if buying else 1
        debited, middle = _group(steps[:pivot], src, WSOL, not buying, token, seen)
        consumed, credited = _group(steps[pivot:], WSOL, dst, buying, token, seen)
        _require(middle == consumed)

    rate, asset = data.get("feeBps", 0), data.get("feeMint")
    _require(type(rate) is int and 0 <= rate < 10_000)
    _require(asset in (src, dst) or (not rate and asset is None))
    in_fee, out_fee = raw - debited, credited - nominal
    if in_fee:
        _require(asset == src and in_fee == raw * rate // 10_000 and out_fee == 0)
    else:
        # A gross first hop may report a source fee mint yet net the output.
        _require(out_fee == credited * rate // 10_000)
    platform = data.get("platformFee")
    if platform is not None:
        _require(type(platform) is dict and type(platform["feeBps"]) is int and
                 platform["feeBps"] == rate and platform.get("feeMint", asset) == asset)
        if "amount" in platform:
            stated = platform["amount"]
            if type(stated) is str:
                stated = 0 if stated == "0" else _quantity(stated)
            _require(type(stated) is int and stated == in_fee + out_fee)
            _require((not out_fee or asset == dst)
                     and (asset != src or in_fee == raw * rate // 10_000))


def _price(token, usdc, buying, raw, nominal, minimum):
    precision = token.mint_decimals
    _require(type(precision) is int and 0 <= precision <= 18)
    _require(type(usdc) in (float, int) and type(token.price) in (float, int))
    spot, conversion = _number(token.price), _number(usdc)
    _require(Decimal("1e-20") <= spot <= Decimal("1e20"))
    _require(Decimal("0.995") <= conversion <= Decimal("1.005"))
    # One raw token unit in micro-USDC. Fractions keep both endpoints exact.
    value = Fraction(spot) * 1_000_000 / (Fraction(conversion) * 10**precision)
    fair_output = raw / value if buying else raw * value
    _require(97 * fair_output <= 100 * minimum <= 100 * nominal <= 103 * fair_output)


def measure(token, data, src, dst, raw, *, usdc):
    """Validate one leg without mutation. Raise ValueError and disclose no input on failure."""
    try:
        _require(type(data) is dict and type(src) is str and type(dst) is str)
        _require(type(raw) is int and 0 < raw < _TOP)
        _address(token.mint)
        _address(token.pair)
        _require(len({token.mint, token.pair, WSOL, USDC}) == 4)
        _require(token.dex_id == "pumpswap" and token.quote_mint in (USDC, WSOL))
        buying = (src, dst) == (USDC, token.mint)
        _require((buying and raw == 500_000) or (src, dst) == (token.mint, USDC))
        _require(data["router"] == "metis" and data["swapMode"] == "ExactIn")
        _require(data.get("errorCode") is None and not data.get("error") and not data.get("errorMessage"))
        _require(all(data.get(k) in (None, "") for k in
                     ("transaction", "swapTransaction", "swapInstruction", "taker", "receiver", "payer")))
        _require((data["inputMint"], data["outputMint"]) == (src, dst))
        _require(_quantity(data["inAmount"]) == raw)
        _require(type(data["slippageBps"]) is int and data["slippageBps"] == 74)
        nominal = _quantity(data["outAmount"])
        minimum = _quantity(data["otherAmountThreshold"])
        # The 74 bp request leaves one basis point for integer rounding only.
        loss = nominal - minimum
        _require(0 <= loss and 10_000 * loss <= 75 * nominal)
        _require(abs(10_000 * loss - 74 * nominal) < 10_000)
        impact = _impact(data)
        _route(token, data, src, dst, raw, nominal)
        _price(token, usdc, buying, raw, nominal, minimum)
        return {"nominal": nominal, "minimum": minimum, "impact_pct": impact}
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, ArithmeticError, RecursionError):
        raise ValueError("independent quote conflict") from None
