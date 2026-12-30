"""Independent PIP-230 allocation from the operator's completed monthly prices."""
import math


NAME = 'Stability mix'
SYMBOLS = ('GLD', 'IEF', 'SPY')


def _score(prices):
    if type(prices) is not tuple or len(prices) != 13:
        raise ValueError('thirteen monthly prices required')
    if any(type(x) is not float or not math.isfinite(x) or x <= 0 for x in prices):
        raise ValueError('invalid price')
    parts = [x.as_integer_ratio() for x in prices]
    total = 0
    for (x, dx), (y, dy) in zip(parts, parts[1:]):
        # Float denominators are powers of two, so the larger is a multiple of both.
        scale = max(dx, dy)
        left, right = x * (scale // dx), y * (scale // dy)
        size = left + right
        whole, fragment = divmod(20_000 * abs(right - left), size)
        total += whole + int(2 * fragment >= size)
    return max(1_200, total)


def weights(history):
    if (type(history) is not dict or any(type(k) is not str for k in history)
            or history.keys() != set(SYMBOLS)):
        raise ValueError('unexpected symbols')
    scores = [_score(history[k]) for k in SYMBOLS]
    common = math.lcm(*scores)
    inverse = [common // x for x in scores]
    total = sum(inverse)
    quotients = [divmod(10_000 * size, total) for size in inverse]
    leftover = 10_000 - sum(q for q, _ in quotients)
    targets = {}
    for i, symbol in enumerate(SYMBOLS):
        q, rem = quotients[i]
        ahead = sum(other > rem or (other == rem and j < i)
                    for j, (_, other) in enumerate(quotients))
        capped = min(5_000, q + int(ahead < leftover))
        path = history[symbol]
        targets[symbol] = capped if path[-1] > path[0] else 0
    return targets
