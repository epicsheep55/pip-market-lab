"""Run with python -m replay from the repository root."""
from argparse import ArgumentParser
from decimal import Decimal

from .example import CRYPTO, STOCKS, compare


def money(amount):
    value = Decimal(amount.numerator) / amount.denominator
    return f"{value:,.4f}"


def main():
    parser = ArgumentParser(description="Offline Pip example with invented prices and fees.")
    parser.add_argument("--details", action="store_true", help="show each after-cost round")
    args = parser.parse_args()
    print("Pip | Invented prices and fees | USD | No market data")
    for case in (STOCKS, CRYPTO):
        best, paths = compare(case)
        print(f"\n{case.market} | idle cash {money(case.start)} | best gross round {best}")
        print(f"{'Scenario':<21}{'Final cash':>14}{'vs cash':>14}{'Fees':>12}")
        for label, rows in paths.items():
            end = rows[-1].cash
            print(f"{label:<21}{money(end):>14}{money(end-case.start):>14}"
                  f"{money(sum(r.fees for r in rows)):>12}")
        if args.details:
            print("  After-cost rounds")
            for row in paths["After costs"]:
                assets = ", ".join(f"#{i+1}" for i in row.columns) or "cash"
                print(f"  {row.number}  {assets:<8}  principal {money(row.principal):>10}"
                      f"  fees {money(row.fees):>7}  change {money(row.change):>9}"
                      f"  cash {money(row.cash):>10}")
    print("\nThe best round is removed with hindsight. All later positions are resized.")


if __name__ == "__main__":
    main()
