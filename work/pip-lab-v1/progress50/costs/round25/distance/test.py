from pathlib import Path
from runpy import run_path


failed_decision = run_path(str(Path(__file__).with_name("failure.py")))["failed_decision"]


def run():
    cases = (
        (("buy", "A", None, 0, 0), "charged"),
        (("sell", "1", "1", 0, 0), "charged"),
        (("buy", "A1" * 8, None, 200, 200), "charged"),
        (("sell", "A1" * 8, "A1" * 8, 200, 200), "charged"),
        (("buy", "A", None, 201, 200), "funds"),
        (("sell", "A", "A", 201, 200), "funds"),
        (("buy", "A", "A", 200, 201), "busy"),
        (("buy", "B", "A", 201, 200), "busy"),
        (("sell", "A", None, 201, 200), "absent"),
        (("sell", "A", "B", 201, 200), "mismatch"),
        (("buy", "A", None, None, 200), "unknown"),
        (("sell", "A", "A", None, 200), "unknown"),
        (("buy", "A", "B", None, 200), "unknown"),
        (("sell", "A", None, None, 200), "unknown"),
        (("sell", "A", "B", None, 200), "unknown"),
    )
    for args, expected in cases:
        assert failed_decision(*args) == expected, args

    invalid_symbol = ("", "a", "A1_", "A B", "A\n", "A" * 17, "É", "９", False, 1, b"A", [])
    invalid_money = (-1, True, False, 0.0, "0", [], float("nan"), float("inf"))
    invalid = (
        ("BUY", "hold", "", None, True, 1, []),
        invalid_symbol + (None,),
        invalid_symbol,
        invalid_money,
        invalid_money + (None,),
    )
    rejected = 0
    for index, values in enumerate(invalid):
        for value in values:
            args = ["buy", "A", "B", None, 200]
            args[index] = value
            try:
                failed_decision(*args)
            except ValueError:
                rejected += 1
            else:
                raise AssertionError(args)

    # Simulate only the caller's fee debit. A failed trade never moves principal.
    cash = 8_000_000
    position = None
    if failed_decision("buy", "A", position, 200, cash) == "charged":
        cash -= 200
    assert (cash, position) == (7_999_800, None)

    cash, position = 450, "A"
    attempts = ((200, "charged", 250), (200, "charged", 50),
                (200, "funds", 50), (None, "unknown", 50), (50, "charged", 0))
    for fee, expected, balance in attempts:
        result = failed_decision("sell", "A", position, fee, cash)
        if result == "charged":
            cash -= fee
        assert (result, cash, position) == (expected, balance, "A")

    print(f"{len(cases)} decisions, {rejected} invalid inputs, "
          f"{1 + len(attempts)} simulated fee steps passed")


if __name__ == "__main__":
    run()
