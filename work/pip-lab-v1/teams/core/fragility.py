"""Post-score removal checks. No parameter selection or new strategy."""
import argparse
from statistics import median
from experiment import digest, emit, encode
from ledger import DOLLAR, WEEK, require
from replay import Prices, index, run, timestamp


class Removed(Prices):
    """Suppress the whole signal. Never rerank or substitute."""
    def __init__(self, prices, excluded):
        super().__init__(prices.opens, prices.closes)
        self.excluded = excluded

    def signal(self, i):
        growth, core = super().signal(i)
        return (None if i in self.excluded else growth, core)


def evaluate(check):
    prices = Prices.validated()
    size = 8 * DOLLAR
    weeks = range(index("2024-08-05"), index("2026-08-01")-121, WEEK)
    original = {i: prices.signal(i)[0] for i in weeks if prices.signal(i)[0]}
    require(len(original) == 82, "unexpected eligible weeks")
    out = {}
    for policy in ("unsplit", "early_cash", "delay_cash"):
        trace = []
        base = run(prices, policy, size, trace=trace)
        entries = [e for e in trace if e["event"] == "buy"]
        exits = [e for e in trace if e["event"] == "sale"]
        require(len(entries) == len(exits) > 0, "open lot")
        best = max(range(len(exits)), key=lambda j: exits[j]["pnl"])
        picked = {b["time"]: (b["name"], s["pnl"]) for b, s in zip(entries, exits)}
        rows = []
        for i, name in original.items():
            stamp = timestamp(i+1)
            if stamp not in picked:
                continue
            require(picked[stamp][0] == name, "wrong entry")
            row = run(Removed(prices, {i}), policy, size)
            rows.append(dict(decision=timestamp(i), symbol=name, actual_net=picked[stamp][1],
                             revised_final=row["final_mark"], revised_sales=row["growth_sales"],
                             removed_largest=stamp == entries[best]["time"]))
        require(len(rows) == len(exits), "omitted entry without counterpart")
        best_drop = next(e for e in rows if e["removed_largest"])
        symbol_tests = {}
        for name in sorted(set(original.values())):
            removed = {i for i, s in original.items() if s == name}
            row = run(Removed(prices, removed), policy, size)
            symbol_tests[name] = dict(original_signals=len(removed), revised_final=row["final_mark"],
                                      revised_sales=row["growth_sales"])
        values = [v["revised_final"] for v in rows]
        out[policy] = dict(base_final=base["final_mark"], actual_sales=len(exits),
                           best_sale=exits[best]["pnl"], best_sale_at=exits[best]["time"],
                           static_subtraction=base["final_mark"] - exits[best]["pnl"],
                           omit_best_replayed=best_drop["revised_final"],
                           one_entry_summary=dict(low=min(values), high=max(values),
                                                  median=median(values),
                                                  below_start=sum(v < size for v in values)),
                           without_signals_by_symbol=symbol_tests, one_entry_results=rows)
    doc = dict(scope="Post-score sensitivity for the $8 base trial, no new policy, no reranking",
               monetary_units="micro-USDT", dates="2024-08-01 to 2026-08-01 exclusive UTC",
               original_result_sha256=digest("results.json"), policies=out)
    emit("fragility.json", encode(doc, True), check)
    for k, v in out.items():
        print(k, {key: val for key, val in v.items() if key != "one_entry_results"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    evaluate(parser.parse_args().check)

