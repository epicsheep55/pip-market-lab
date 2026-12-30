"""Exact diagnostics of one public timing pair. No live input."""
import csv, hashlib, io, json
from fractions import Fraction as Q
from math import ceil, floor
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "architecture" / "handoffs"
DIGESTS = {
    "tick-01.json": "827184ce52d143769f56f0e04abe10087c827cf9c7cd6681ff9c86bf25d77a03",
    "flags-01.csv": "68017b41431972cf586967c7134fbf3c941176a63f7af4f4c5e4e211310c0ab3",
    "public-05.json": "6dec3bf4969940b80a23119260801964bd582dc2609bbc9e3dd4e0f052f738ed",
    "floors-05.json": "1c0473e10111abd1931e49b4b3e01e80793a470b548932163b6afc6251b82a03",
}
P, H = 820000, Q(499, 500)


def checked(name):
    raw = (FOLDER / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGESTS[name]:
        raise ValueError("changed packet " + name)
    text = raw.decode("utf-8-sig")
    if name.endswith(".csv"):
        return list(csv.DictReader(io.StringIO(text)))
    return json.loads(text, parse_float=Q)


def ticks(p, step):
    if p <= 0 or step <= 0 or (p / step).denominator != 1:
        raise ValueError("invalid or off-step price")
    return int(p / step)


def gates(a, step):
    x = ticks(a, step) / H
    return [step * m for m in (ceil(x), floor(x) + 1, ceil(x * (P + 1) / P))]


def pnl(a, b, step):
    return floor(P * H * ticks(b, step) / ticks(a, step)) - P


def verify():
    for a, t, flat, pos, paid in [
        ("182.2", ".1", "182.6", "182.6", "182.6"),
        ("4.493", ".001", "4.503", "4.503", "4.503"),
        ("4.491", ".001", "4.500", "4.501", "4.501"),
        ("4.491", ".000001", "4.500", "4.500001", "4.500006"),
    ]:
        assert gates(Q(a), Q(t)) == list(map(Q, (flat, pos, paid)))
    for a, b, step in [("4.493", "4.502005", ".001"), ("182.2", "182.56", ".1")]:
        try:
            pnl(Q(a), Q(b), Q(step))
        except ValueError:
            continue
        raise AssertionError("accepted off-step observation")
    for n in range(1, 5001):
        z, w, u = gates(Q(n), Q(1))
        assert H * (z - 1) < n <= H * z
        assert H * (w - 1) <= n < H * w
        assert (z != w) == (n % 499 == 0)
        assert pnl(Q(n), u - 1, Q(1)) <= 0 < pnl(Q(n), u, Q(1))
    assert [pnl(Q("4.493"), Q(x), Q(".001")) for x in ("4.502", "4.503")] == [-1,181]
    assert [pnl(Q("182.2"), Q(x), Q(".1")) for x in ("182.5", "182.6")] == [-293,156]


def main():
    verify()
    t, f, p, s = map(checked, DIGESTS)
    assert t["source"] not in p["sources"] and p["sources"] == s["sources"]
    assert len(f) == len({(r["start"],r["team"],r["base"],r["quote"]) for r in f}) == 2
    assert t["slots"] == len(t["timing_rows"]) == 1
    print("# First closed timing comparison\n")
    print("At USD parity, each 5 USDT entry minimum exceeds 0.82 by 4.18. Neither flag is affordable. The values below use one 0.998 multiplier on bid divided by ask. No fills, lot increments, available depth, fees paid, FX or account access were observed.\n")
    print("| Flag | Ask to sale bid | Gross % | Modeled % | Break-even haircut on gross proceeds, bp | Bid for strict gain | Prior tick and first passing tick, micro-USDT change | Observed-price model, micro-USDT change |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    net = []
    for row in f:
        a,b,step,minimum = [Q(row[k]) for k in ("ask","later_bid","tick","minimum")]
        income = H*b/a - 1
        net.append(income)
        assert abs(Q(row["net_pct"]) - income*100) < Q("1e-10")
        assert minimum == 5 and P*b/a < 1000000*minimum
        assert row["status"] == "neither"
        flat, positive, paid = gates(a, step)
        assert flat == positive == paid
        print(f"| {row['base']} | {float(a):g} to {float(b):g} | {float(100*(b/a-1)):+.7f} | {float(income*100):+.7f} | {float(10000*(1-a/b)):.6f} | {float(positive):g} | {pnl(a,positive-step,step):+d} and {pnl(a,positive,step):+d} | {pnl(a,b,step):+d} |")
    assert abs(100 * sum(net)/len(net) - t["outcomes"]["flags"]["overall"]["net"]) < Q("1e-10")
    leader, = t["timing_rows"]
    observed, = [r for r in f if r["base"]+r["quote"]==leader["symbol"] and r["team"]==leader["team"]]
    assert leader["ask"] == Q(observed["ask"]) == leader["delay"]["value"]
    assert leader["sale"]["value"] == Q(observed["later_bid"])
    assert leader["bid"] == t["attribution"]["attribution"]["0"]["later_bid"] != leader["sale"]["value"]
    assert leader["difference"] == 0 and t["timing"]["all"]["matched"] == 1
    assert t["timing"]["excluding"]["TAO"]["n"] == 0
    lags = []
    for label, offset in (("delay",60),("sale",900)):
        checkpoint = leader["decision"] + offset
        arm = leader[label]
        issued, received = arm["at"]-checkpoint, arm["receipt"]-checkpoint
        assert arm["status"]=="seen" and not arm["subsequent_dispute"]
        assert 0 <= issued <= 90 and issued <= received <= 120
        lags.append(f"{float(issued):.3f} and {float(received):.3f}")
    print("\nWith ask n ticks, a sale m ticks recovers principal when 499m reaches 500n. Strict gain requires the next integer above 500n/499. Equality is possible exactly when 499 divides n. At synthetic ask 4.491 on a 0.001 grid, 4.500 is flat and 4.501 positive. Reject off-grid observations. With a single final floor, a gain of one micro-unit requires at least ceil(500n × 820001 / (499 × 820000)) ticks. These rules were checked for 5,000 ask sizes.")
    print("\nOne TAO pair had the same 182.2 ask at both times and a common later bid of 183.5. Its modeled difference is zero. The delayed book bid 182.1 serves a separate attribution. No UNI timing comparison was supplied. Neither flag changed score under a one-tick last-price perturbation. That test leaves execution prices unverified.")
    print(f"\nAfter the respective targets, issue and receipt offsets in seconds were {lags[0]} for the delayed ask and {lags[1]} for the sale. Both satisfy 90 seconds for issue and 120 for receipt. Market-stamp spans are {float(leader['original_span']):.3f} and {float(leader['delayed_span']):.3f} seconds. These are windowed observations. No validity through the receipt time is inferred.")
    cash = [r for r in p["records"] if r["comparison"]=="cash"]
    assert len(cash) == len(set((r["slot"],r["category"]) for r in cash)) == 17
    assert all(r["entry_gate"] == r["resale_gate"] == "too_high" for r in cash)
    assert sum(H*r["later_bid"] > r["ask"] for r in cash)==3
    assert s["all"]["obs"]==s["all"]["above"]==2443 and s["flagged"]["above"]==18
    assert [(x["minimum"],x["observations"]) for x in s["all"]["tiers"]]==[(1,143),(5,2300)]
    print("\nThe separate five-start panel has 17 unique category cash comparisons, three net positives, and zero within size on both screens. Its broader floor census covers 2,443 rows with 143 at 1 and 2,300 at 5 quote units. All 18 flagged census rows are above the cap. The two denominators differ. Earlier cumulative panels, repeated comparison records and this one timing pair are kept separate.")
    print("\nBoth modeled changes in the table would display as zero cents. Quote-unit micros show a hypothetical single final floor, with fractional base sizing. No actual precision is inferred. Rerun delay01.py using the four sealed summaries. It checks full SHA-256 digests before parsing.")


if __name__ == "__main__":
    main()
