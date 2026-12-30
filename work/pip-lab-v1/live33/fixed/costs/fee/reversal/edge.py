"""Par thresholds at 74 bp. Counterfactual 3000 controls stay separate.

At a $1 mark and six decimals one raw token is worth one microdollar.
Changing the value per raw unit can change how much of the first haircut
survives rounding. A different decimal count alone need not reverse a result.
No quote, eligibility or actual fee is inferred.
"""


def _minimum(out):
    # Complement of the whole units lost, without a ceiling helper.
    return out - 37 * out // 5000


def tests(fn) -> int:
    count = 0
    for p in (400_000, 500_000, 600_000, 750_000, 800_000):
        for gas in ((20_000, 30_000, 3_000) if p <= 500_000 else (20_000, 3_000)):
            row = fn(p, gas)
            need, out, cap = (row[name] for name in ("need", "sell_out", "cap_out"))
            assert all(type(n) is int and n > 0 for n in (need, out, cap))

            # The first passing guaranteed amount and its first quoted output.
            assert 100 * (need - 1 - 2 * gas) < 95 * p == 100 * (need - 2 * gas)
            assert _minimum(out - 1) == need - 1 and _minimum(out) == need

            # For these five principals the buy upper band is integral.
            # Return sizing uses the entire buy minimum at the unchanged mark.
            buy_out, remainder = divmod(103 * p, 100)
            assert remainder == 0
            tokens = _minimum(buy_out)
            assert 100 * tokens >= 97 * p
            assert cap * 100 <= 103 * tokens < (cap + 1) * 100
            assert 100 * _minimum(cap) >= 97 * tokens
            assert row["fits"] is (out <= cap)
            assert row["fits"] is (100 * (_minimum(cap) - 2 * gas) >= 95 * p)
            if (p, gas) == (400_000, 20_000):
                assert (need, out, cap, _minimum(cap)) == (420_000, 423_131, 421_220, 418_103)
            count += 1

    # Separate synthetic unit convention. At $1.03 with two decimals, 40
    # raw units are worth 412000 microdollars. The buy minimum remains 40.
    # The same 420000 minimum now fits both bands at this NEW common mark.
    assert _minimum(40) == 40
    mark = 40 * 10_300
    assert 97 * 400_000 <= 100 * mark == 103 * 400_000
    assert 97 * mark <= 100 * _minimum(423_131) <= 100 * 423_131 <= 103 * mark
    assert _minimum(423_131) == 420_000
    return count + 1
