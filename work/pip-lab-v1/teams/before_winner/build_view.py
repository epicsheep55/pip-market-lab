"""Create or check an offline reader for the recorded research."""
import argparse
import json

from analyze import HERE, DATES, START, COSTS, BASKET, CASH, FOLLOW, WAIT, csv_rows, keyed, require


def view_data():
    annual = csv_rows("Annual.csv")
    month = csv_rows("Months.csv")
    sales = csv_rows("Withdrawals.csv")
    published = keyed("Signal.csv")
    data = {"dates": DATES, "signal": {k: row["distribution_pct"] for k, row in published.items()}}
    for bps in COSTS:
        key = str(bps)
        settings = {"grow": {}, "surplus": {}, "draw": {}, "annual": {}}
        for ticker in (BASKET, FOLLOW, WAIT, CASH, *published):
            rows = [r for r in month if r["bps_side"] == key and r["choice"] == ticker]
            require([r["date"] for r in rows] == DATES[1:], f"missing months for {ticker}")
            settings["grow"][ticker] = [[int(START), 0]] + [[float(r["mark"]), 0] for r in rows]
        for mode, preserve in (("surplus", "True"), ("draw", "False")):
            for ticker in (BASKET, "NVDY", CASH):
                rows = [r for r in sales if r["bps_side"] == key and r["choice"] == ticker
                        and r["only_surplus"] == preserve]
                require([r["date"] for r in rows] == DATES[1:], f"missing redemptions for {ticker}")
                settings[mode][ticker] = [[int(START), 0]] + [
                    [float(r["remaining"]), float(r["paid"])] for r in rows]
        for row in annual:
            k = row["choice"]
            if row["bps_side"] == key and k in published:
                settings["annual"][k] = [float(row[field]) for field in ("first_gain", "second_gain", "m24")]
        data[key] = settings
    return json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    template = (HERE / "view.html.in").read_text(encoding="utf-8")
    result = template.replace("__DATA__", view_data()).encode("utf-8")
    page = HERE / "Compare.html"
    if args.write:
        page.write_bytes(result)
    require(page.read_bytes() == result, "comparison diverges from recorded evidence")
    print(f"Comparison checked across all three fee settings, {len(result)} bytes.")
