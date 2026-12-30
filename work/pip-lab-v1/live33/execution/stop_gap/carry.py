"""PIP-461. Compare receipt-only HTTP age with an optional publication-time limit.

Invented milliseconds, no I/O beyond archived source and local audit helpers.
Each complete body arrives with its headers. No retries or body-transfer delay.
"""
import ast
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
MS = 1_000_000  # nanoseconds in one millisecond


def check():
    scanner = run_path(str(HERE / "audit.py"))
    headers = run_path(str(HERE / "headers.py"))
    post = run_path(str(HERE / "freshness.py"))["post_read_ok"]
    source = scanner["source"]("entry_quotes.py")
    one = scanner["one"]
    wall_reject = one(source, ast.If, 420).test
    gap = round(ast.literal_eval(one(source, ast.Assign, 22).value) * 1000)
    assert gap == 2100
    assert next(k.value.value for k in one(source, ast.Await, 301).value.keywords if k.arg == "ttl") == 8
    guard, _ = headers["guards"]()
    anchor = headers["T"] * 1000

    def trial(buy_ms, sale_ms, age="6", date_age=6, jump_ms=0):
        # Buy headers at an exact whole UTC second. Both legs return immediately on receipt.
        assert 0 < buy_ms < gap and 0 < sale_ms < 4000
        finish = gap + sale_ms
        start_wall = anchor - buy_ms
        sale_wall = start_wall + finish + jump_ms
        sale_date, sale_lag = divmod(sale_wall, 1000)
        for fields in (dict(age=age, date_age=date_age),
                       dict(age="0", date_age=0, delay=sale_lag / 1000)):
            assert headers["verdict"](guard, **fields) == "pass"
        buy = dict(age=age, date_ns=(anchor - 1000 * date_age) * MS,
                   wall_ns=anchor * MS, header_mono_ns=buy_ms * MS)
        reverse = dict(age="0", date_ns=sale_date * 1000 * MS,
                       wall_ns=sale_wall * MS, header_mono_ns=finish * MS)
        assert post(**buy, finish_mono_ns=buy_ms * MS)
        assert post(**reverse, finish_mono_ns=finish * MS)
        assert post(**buy, finish_mono_ns=gap * MS)  # Still valid at sale dispatch.
        assert not scanner["evaluate"](wall_reject, at=start_wall / 1000,
                                       back_at=(start_wall + gap) / 1000, now=sale_wall / 1000)
        assert finish <= 12000
        # Proposed extra condition only. No published market timestamp can be inferred.
        both_current = all(post(**msg, finish_mono_ns=finish * MS) for msg in (buy, reverse))
        initial = 1000 * max(int(age or 0), date_age)
        end_age = initial + finish - buy_ms
        assert both_current == (end_age <= 8000)
        return dict(local_pair_ms=finish, buy_http_ms=end_age, both_current=both_current)

    edge = [trial(102, duration) for duration in (1, 2, 3)]
    assert [row["buy_http_ms"] for row in edge] == [7999, 8000, 8001]
    # Earliest positive millisecond sale response after the required dispatch gap.
    first = trial(100, 1)
    assert first == dict(local_pair_ms=2101, buy_http_ms=8001, both_current=False)
    assert trial(100, 1, age=None) == first  # Date alone controls.
    assert trial(100, 1, date_age=0) == first  # Age alone controls.
    assert trial(100, 1, jump_ms=-1) == first  # Wall age reads exactly 8 seconds.
    assert trial(102, 1, jump_ms=2) == edge[0]  # Wall age would exceed 8 seconds.
    assert trial(100, 1, age="0", date_age=0)["both_current"]
    return dict(synthetic_cases=9, first_ms_example=first, boundaries=edge,
                receipts_passed=9, pair_guard_passed=9, publication_rule_installed=False,
                market_time_known=False)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
