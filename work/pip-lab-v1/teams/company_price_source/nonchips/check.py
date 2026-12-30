"""PIP-297 | No network, no daily adjusted data written. Python 3.12 -B -I -S."""
import csv
import hashlib
import importlib.util
import io
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = HERE.parent.parent / "company_only"
ANNUAL = PORT / "results/Holdings.csv"
MARCH = PORT / "results/ChallengeLots.csv"
INPUTS = {
    PORT / "study.py": "a97df9211e64865a483eb1e70fd3a84c37bf255394c0f2ebcad919ba8037dc7d",
    PORT / "Plan.md": "170ad2f7b69dfd5d30fda590c271bd808c3e71e01c7e6595fb95706f0fc30d20",
    HERE / "Plan.md": "8a7e69a74aa6fb278deae8d3a65873dd212a38b94aed877fa0d1672ef68d7850",
    HERE / "Sources.json": "bd6912eb4efe456f310c34e8eead53cfeb029c5cf0bae6a2b3a61a2a836b1cc2",
    ANNUAL: "654812d233e050c67b5a4f0ca3f93125d315d924e4f59edea58e9f28e995cd18",
    MARCH: "d86f57a60551ef6bfcfb8d009f0c167f61b16d2cb4550deb7986b516ad50f05e",
}
FY24, FY25, FRESH, CARRY, END = (
    "2024-12-31", "2025-12-31", "2026-01-02", "2026-01-07", "2026-06-30")
WINDOWS = [(FY24, FY25, "signal"), (FY25, END, "calendar"),
           (FRESH, END, "fresh"), (CARRY, END, "carried")]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(name, obj):
    if name.endswith(".csv"):
        buf = io.StringIO(newline="")
        out = csv.DictWriter(buf, list(obj[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(obj)
        data = buf.getvalue()
    else:
        data = json.dumps(obj, allow_nan=False, sort_keys=True, indent=2) + "\n"
    path = HERE / name
    assert path.parent == HERE and path.resolve() == path
    if not path.exists():
        with path.open("xb") as f:
            f.write(data.encode("ascii"))
    if path.read_bytes() != data.encode("ascii"):
        raise ValueError("Different output, kept old file: " + name)
    return digest(path)


def load_history():
    assert sys.version_info[:2] == (3, 12) and __debug__
    for path, expected in INPUTS.items():
        if digest(path) != expected:
            raise ValueError("Input changed: " + path.name)
    spec = importlib.util.spec_from_file_location("prior", PORT / "study.py")
    study = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(study)
    pinned = study.pins()
    assert pinned["multi_asset/Daily.parquet"] == (
        "89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b")
    names, months, _ = study.history()
    prices = {d: p for month in months for d, p in month if FY24 <= d <= END}
    assert list(prices)[-1] == END
    assert [d for d in prices if d > FY25][:4] == [
        FRESH, "2026-01-05", "2026-01-06", CARRY]
    assert all(t in p and math.isfinite(p[t]) and p[t] > 0
               for t in ("NEM", "GE", "CVS") for p in prices.values())
    eligible = [n for n in names if all(n in p for d, p in prices.items() if d <= FY25)]
    ranked = sorted(eligible, key=lambda n: (-prices[FY25][n] / prices[FY24][n], n))
    assert len(ranked) == 128
    return prices, ranked, pinned


def mark(item):
    # Infer the nearest US cent from the reported portfolio value. Allow $1 aggregate
    # discrepancy for display precision. Still require a unique cent within the band.
    value, count = item["value"], item["shares"]
    cents = round(100 * value / count)
    assert abs(cents * count - 100 * value) <= 100
    assert min(abs((cents + offset) * count - 100 * value) for offset in (-1, 1)) > 100
    return cents / 100


def compare(ticker, info, prices, ranked):
    days = list(prices)
    marks = {d: mark(item) for d, item in info["gspy"].items()}
    assert sorted(marks) == [FY24, FY25, END]
    events = info["events"]
    assert len({x["ex_date"] for x in events}) == len(events)
    for x in events:
        assert days[days.index(x["ex_date"]) - 1] == x["prior_day"]
        assert x["ex_date"] <= x["paid"]
        assert min(x["amount"], x["amount_over_prev"], x["amount_over_ex"]) > 0
    ratios = []
    for start, end, mode in WINDOWS:
        adj = prices[end][ticker] / prices[start][ticker]
        market = info["market_price_return_factors"][start]
        independent_start = marks.get(start, round(marks[end] / market, 2))
        assert abs(marks[end] / independent_start - market) < 1e-12, ticker
        period = [x for x in events if start < x["ex_date"] <= end]
        assert len(period) == (4 if mode == "signal" else (1 if ticker == "GE" else 2))
        unpaid = sum(x["amount"] for x in period if x["paid"] > end)
        cash = sum(x["amount"] for x in period) - unpaid
        prior = market * math.prod(1 / (1 - x["amount_over_prev"]) for x in period)
        ex = market * math.prod(1 + x["amount_over_ex"] for x in period)
        row = dict(ticker=ticker, mode=mode, start=start, end=end,
                   signal_rank=ranked.index(ticker) + 1,
                   price_factor=market, ex_events=len(period), paid_per_share_usd=cash,
                   due_per_share_usd=unpaid, price_plus_paid_cash_factor=market + cash / independent_start,
                   prior_close_factor=prior, ex_close_factor=ex, archive_factor=adj,
                   archive_minus_prior_pp=100 * (adj - prior),
                   archive_minus_ex_pp=100 * (adj - ex),
                   prior_exception=abs(adj - prior) > .0005,
                   ex_exception=abs(adj - ex) > .0005)
        ratios.append(row)
    proxy = info["proxy"]
    before, after, half = proxy["prior"], proxy["current"], proxy["half_unit"]
    low, high = (after - half) / (before + half), (after + half) / (before - half)
    signal = ratios[0]
    check = dict(ticker=ticker, start=FY24, end=FY25, proxy_factor=after / before,
                 proxy_lower=low, proxy_upper=high,
                 archive_minus_proxy_pp=100 * (signal["archive_factor"] - after / before),
                 archive_inside=low <= signal["archive_factor"] <= high,
                 ex_inside=low <= signal["ex_close_factor"] <= high)
    extremes = []
    for start, end, _ in WINDOWS[:2]:
        moves = [(a, b, prices[b][ticker] / prices[a][ticker])
                 for a, b in zip(days, days[1:]) if start < b <= end]
        a, b, factor = max(moves, key=lambda x: abs(x[2] - 1))
        other = info["extremes"][b]
        assert b not in {x["ex_date"] for x in events}
        extremes.append(dict(ticker=ticker, start=a, end=b, window_days=len(moves),
                             above_15pct=sum(abs(x - 1) > .15 for _, _, x in moves),
                             archive_return_pct=100 * (factor - 1), public_return_pct=100 * (other - 1),
                             archive_minus_public_pp=100 * (factor - other)))
    return ratios, check, extremes


def sensitivity(comparisons):
    rows = []
    for start, path in [("2016-01", ANNUAL), ("2025-03", MARCH), ("2026-01", None)]:
        lots = {}
        if path:
            with path.open(encoding="ascii", newline="") as f:
                for lot in csv.DictReader(f):
                    if (lot.get("start", start) == start and lot["strategy"] == "drift"
                            and lot["entered"] == CARRY and lot["exited"] == END):
                        assert lot["buys"] == lot["sales"] == "1"
                        key = (lot["cost"], lot["ticker"])
                        assert key not in lots
                        lots[key] = lot
            assert len(lots) == 10
        for case, rate in [("standard", .0005), ("stress", .002)]:
            for rec in comparisons:
                if rec["mode"] != ("carried" if path else "fresh"):
                    continue
                t = rec["ticker"]
                spent = float(lots[case, t]["spent"]) if path else 40000 / 5
                initial = (spent - 1) / (1 + rate)
                def gain(factor):
                    return initial * rec[factor] * (1 - rate) - 1 - spent
                archive = gain("archive_factor")
                if path:
                    assert abs(archive - float(lots[case, t]["net"])) < .00001
                paid = initial * (rec["price_plus_paid_cash_factor"] - rec["price_factor"])
                assert rec["due_per_share_usd"] == 0
                rows.append(dict(account_start=start, cost=case, ticker=t, entry=rec["start"],
                                 exit=END, spent_usd=spent, archive_net_usd=archive,
                                 reconstructed_net_usd=gain("prior_close_factor"),
                                 ex_close_net_usd=gain("ex_close_factor"),
                                 ex_minus_archive_usd=gain("ex_close_factor") - archive,
                                 price_only_net_usd=gain("price_factor"),
                                 cash_dividends_net_usd=gain("price_factor") + paid))
    return rows


def main():
    prices, ranked, pinned = load_history()
    source = json.loads((HERE / "Sources.json").read_bytes())
    comparisons, proxy, extremes = [], [], []
    for t, info in source["tickers"].items():
        r, p, x = compare(t, info, prices, ranked)
        comparisons.extend(r)
        proxy.append(p)
        extremes.extend(x)
    results = {"Comparisons.csv": comparisons, "Issuer.csv": proxy, "Extremes.csv": extremes,
               "Effects.csv": sensitivity(comparisons)}
    assert list(map(len, results.values())) == [12, 3, 6, 18]
    inputs = dict(pinned)
    for src in [*INPUTS, HERE / "check.py", HERE / "Supplement.md"]:
        inputs[src.relative_to(HERE.parents[2]).as_posix()] = digest(src)
    receipt = {"inputs_sha256": inputs,
               "outputs_sha256": {k: save(k, v) for k, v in results.items()},
               "counts": {k: len(v) for k, v in results.items()},
               "max_absolute_prior_gap_pp": max(abs(x["archive_minus_prior_pp"]) for x in comparisons),
               "ex_close_exceptions": sum(x["ex_exception"] for x in comparisons),
               "prior_close_exceptions": sum(x["prior_exception"] for x in comparisons)}
    print("Receipt.json", save("Receipt.json", receipt))


if __name__ == "__main__":
    main()
