"""Entry-only lot sensitivity. All later returns allow fractions."""
import argparse
from analyze import COSTS, D, HERE, csv_bytes, digest, json_bytes, keyed, load_data, require


def cases():
    names, rates, *_ = load_data()
    nav = {k: D(r["nav_2023_10_31"]) for k, r in keyed("OpeningNAV.csv").items()}
    require(sorted(nav) == names, "wrong opening roster")
    records = []
    summary = dict(low=min(nav.values()), high=max(nav.values()), one_of_each=sum(nav.values()),
                   no_market_prices=True, date="2023-10-31", cases=[])
    for amount in (D("8"), D("40000")):
        for bps in COSTS:
            cost = D(bps) / 10000
            block = []
            for t in names:
                allocation = amount / len(names)
                unit = nav[t]
                quantity = (allocation * (1-cost)) // unit
                deployed = quantity * unit
                spent = deployed / (1-cost)
                idle = allocation - spent
                require(0 <= idle < unit / (1-cost), "budget, quantity or rounding error")
                r, s = rates[t]
                first = deployed * (1+r) * (1-cost)
                second = first * (1+s)
                block.append(dict(amount=amount, bps_side=bps, ticker=t, nav=unit, shares=int(quantity),
                                  equity=deployed, fee=spent-deployed, cash=idle,
                                  one_year=idle+first, two_years=idle+second))
            records.extend(block)
            sums = {k: sum(r[k] for r in block) for k in ("equity", "fee", "cash", "one_year", "two_years")}
            require(abs(sums["equity"] + sums["fee"] + sums["cash"] - amount) < D("1e-22"), "unfunded")
            summary["cases"].append(dict(amount=amount, bps_side=bps,
                                         funds_entered=sum(row["shares"] > 0 for row in block), **sums))
    summary["hashes"] = {k: digest(k) for k in ("OpeningNAV.csv", "sizing.py", "SizingProtocol.md",
                                                 "analyze.py", "returns/Returns.csv")}
    return {"Sizing.json": json_bytes(summary), "Sizing.csv": csv_bytes(records)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    for name, data in cases().items():
        filename = HERE / name
        if args.write and not filename.exists():
            filename.write_bytes(data)
        require(filename.is_file() and filename.read_bytes() == data, f"mismatch in {name}")
    print("Verified two starting sizes, 16 unit values and three cost cases.")
