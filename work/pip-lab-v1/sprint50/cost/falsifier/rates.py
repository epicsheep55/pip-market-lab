"""Independent cent-by-cent stress. No archived code is executed."""
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2] / 'live33/fixed'
SCALE = 100000  # microdollars times SCALE gives cost = lamports * SOL cents


def receipt(relative, digest):
    b = (FIXED / relative).read_bytes()
    assert sha256(b).hexdigest() == digest
    return json.loads(b)


def blocked(c, p, buy, back, n):
    paid = p * SCALE
    fee = 50000 * c
    deposit = n * 754475 * c
    total = paid + fee + deposit
    net_before = back * SCALE - 2 * fee
    if p == 500000:
        if total > 620000 * SCALE:
            return 'reservation'
    else:
        if 400000 * SCALE + 5050000 * c > 800000 * SCALE:
            return 'floor'
        broad = 800000 * SCALE - 5050000 * c
        available = broad if broad >= paid else 800000 * SCALE - 1558950 * c
        if available // SCALE < p:
            return 'size'
        if total > 800000 * SCALE:
            return 'entry'
        conservative = min(buy * SCALE, 97 * paid // 100, back * SCALE) - fee
        if conservative * 20 <= 17 * total:
            return 'opening'
    if 20 * net_before < 19 * paid:
        return 'recovery'
    return None


def sweep():
    assert sys.version_info[:2] == (3, 12) and __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    examples = receipt('costs/eight/public/Examples.json',
                       'e7c7d318400dd1a63c8a14a1ee96db3259e9b3d5b375173b58c7412e1123e69c')
    static = receipt('robustness/eight/Result.json',
                     '8cd055644dc11742d027f0430ece39c13866fc261f82a7831ad440eea0fe0697')
    upper, = {r['static_max_minimum_if_74'] for r in static['static'] if r['principal'] == 500000}
    assert upper == 496300
    fixtures = [(500000, None, upper)]
    for k, p in [('small', 400000), ('middle', 600000)]:
        r = examples[k]
        assert r['amount'] == p and r['reserve'] == 1508950
        assert r['usdc_usd'] == r['spot_usd'] == '1' and r['token_decimals'] == 6
        assert r['buy_min'] == r['sell_in'] == p - p * 75 // 10000
        assert r['sell_min'] == r['buy_min'] - r['buy_min'] * 75 // 10000
        fixtures.append((p, r['buy_min'], r['sell_min']))
    rows = []
    for p, buy, back in sorted(fixtures):
        for n in range(3):
            valid = [c for c in range(1, 30001) if blocked(c, p, buy, back, n) is None]
            last = valid[-1]
            assert valid == list(range(1, last + 1)) and last < 30000
            reason = blocked(last + 1, p, buy, back, n)
            assert reason and blocked(last, p, buy, back, n) is None
            rows.append([p // 10000, n, last, reason])
    assert all(800000 * SCALE + 50000 * c > 800000 * SCALE for c in range(1, 30001))
    return {'columns': ['ticket_cents', 'deposits', 'max_SOL_USD_cents', 'next_cent_block'],
            'rows': rows, 'scope': 'synthetic_cost_arithmetic_only', 'protocol': 'Rates.md',
            'authority': False, 'market_credit': 0}


if __name__ == '__main__':
    data = json.dumps(sweep(), separators=(',', ':')) + '\n'
    output = HERE / 'Maxima.json'
    if sys.argv[1:] == ['write']:
        with output.open('x', encoding='utf-8', newline='\n') as f:
            f.write(data)
    else:
        assert sys.argv[1:] == [] and output.read_bytes() == data.encode()
    print(data)
