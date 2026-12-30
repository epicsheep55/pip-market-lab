"""Independent fictional challenges for the normalized projections. No data readers."""
from copy import deepcopy
from hashlib import sha256
from itertools import permutations
from pathlib import Path
import json
import sys


HERE = Path(__file__).resolve().parent
OTHER = HERE.parent / "progression"
STAMP = "2026-12-31T"
END = STAMP + "20:03:00Z"
FIXED = {"AAPL", "AMZN", "GOOGL", "NVDA"}
NAMES = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split()
V1 = "fe58e03da38a3822f65fa6091a6cb05c9522099c5886e01a25662b510f629048"
V2 = "ceaef3258a8e22da9d13282522d4d404876d7f04da3d00209e2e9c8a2498e99f"
V3 = "c2429a8fe9b30436e48dc6a09b4f1178a6aded518329e68aa6e7c1b320e91025"


def clock(t):
    return STAMP + t + "Z"


def receipt(slot, start, end, **extra):
    return dict(slot=slot, requested=clock(start), received=clock(end), replayed=True, **extra)


def tw(prior=False, late=False):
    h = "15:36:" if late else "08:00:"
    return receipt("late" if late else "early", h+"00", h+"01", http_status=200,
                   date="2026-12-30" if prior else "2026-12-31", server=clock(h+"00"),
                   rows=1100, supported=1080, basket=None if prior else 10,
                   reference=None if prior else 1075)


def pair(a="AAPL", b="AMZN"):
    names = FIXED | {a, b}
    opening = receipt("opening", "15:00:00", "15:00:01", sealed=clock("15:02:00"),
                      seal_id="b"*64, pair=[a, b], asks={s: ["100", 43, 39] for s in names})
    later = receipt("later", "20:00:00", "20:00:01", opening_id="b"*64,
                    cost_bps=[0, 5, 20], bids={s: ["99", 39] for s in names})
    return opening, later


def evaluate(path, expected_hash):
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    assert digest == expected_hash
    api = {}
    exec(compile(raw, "<projection>", "exec"), api)
    checked = 0

    def probe(market, *args, at=END):
        nonlocal checked
        before = deepcopy(args)
        answer = api[market](at, *args)
        assert before == args
        assert all(type(answer[k]) is int and answer[k] == 0
                   for k in ("orders", "qualifying_sales", "milestone_credit"))
        assert answer["execution_allowed"] is False
        if market == "taiwan":
            assert answer["verified_pairs"] == 0
        checked += 1
        return answer

    failures = []

    def challenge(key, result, expected):
        if result["status"] != expected:
            failures.append(key)

    late = tw(late=True)
    for when, expected in (("08:00:26", "observed"), ("08:00:26.000001", "failed")):
        challenge("taiwan_duration_" + when, probe("taiwan", dict(tw(), received=clock(when))), expected)
    for stamp, expected in (("2026-12-29T16:00:00Z", "observed"),
                            ("2026-12-29T15:59:59.999999Z", "failed"), ("invalid", "failed")):
        challenge("prior_server_" + stamp, probe("taiwan", dict(tw(True), server=stamp), late), expected)
    challenge("duplicate_target", probe("taiwan", tw(), late), "failed")
    challenge("unverified_prior", probe("taiwan", dict(tw(True), replayed=False), late), "failed")
    challenge("tw_precision", probe("taiwan", dict(tw(), received=clock("08:00:01.0000001"))), "failed")
    for basket in range(11):
        for ref in (basket, 1065 + basket, 1066 + basket):
            answer = probe("taiwan", dict(tw(), basket=basket, reference=ref))
            expected = "failed" if ref > 1065 + basket else ("observed" if ref == 1075 else "unpriced")
            assert answer["status"] == expected
    for elapsed, status in (("15:01:00", "observed"), ("15:01:00.000000001", "failed")):
        op, sale = pair()
        op["received"] = clock(elapsed)
        challenge("us_duration_" + elapsed, probe("us", op, sale), status)
    for field, price, expected in (("ask", "0.000001", "failed"),
                                   ("ask", "0.0000010001", "observed"),
                                   ("bid", "10000000", "unpriced"),
                                   ("bid", "9999999.9999", "observed")):
        op, sale = pair()
        if field == "ask":
            op["asks"]["AAPL"] = [price, 39, 39]
        else:
            sale["bids"]["AAPL"] = [price, 39]
        challenge(field + "_" + price, probe("us", op, sale), expected)
    overlap = [0, 0, 0]
    for a, b in permutations(NAMES, 2):
        op, sale = pair(a, b)
        result = probe("us", op, sale)
        if {a, b} == {"GOOG", "GOOGL"}:
            assert result["status"] == "failed" and not result["locked"]
            continue
        both = {a, b} | FIXED
        overlap[len({a, b} & FIXED)] += 1
        assert result["priced"] == sorted(both) and result["pair_priced"] is True
        assert result["fixed_priced"] == 4 and result["observed_readings"] == 2
        sale["bids"][a][1] = 38
        shortage = probe("us", op, sale)
        assert shortage["priced"] == sorted(both - {a}) and shortage["unpriced"] == [a]
        assert shortage["pair_priced"] is False and shortage["fixed_priced"] == 4 - int(a in FIXED)
        assert shortage["status"] == "unpriced"
    assert overlap == [182, 110, 12]
    op, sale = pair()
    op["asks"]["AAPL"] = ["4000", 1, 0]
    del sale["bids"]["AAPL"]
    zero = probe("us", op, sale)
    assert zero["news_pair"] is True and zero["pair_priced"] is False
    assert zero["no_entry"] == ["AAPL"] and zero["fixed_priced"] == 3
    return dict(sha256=digest, projections=checked, ordered_pairs_by_fixed_overlap=overlap,
                wrong_status=failures, selection_without_units=zero["news_pair"],
                priced_pair_without_units=zero["pair_priced"])


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
    assert __debug__ and sys.dont_write_bytecode
    runs = dict(rejected=evaluate(OTHER / "rejected-v1/progression.py", V1),
                intermediate=evaluate(OTHER / "rejected-v2/progression.py", V2),
                current=evaluate(OTHER / "progression.py", V3))
    print(json.dumps(dict(synthetic_only=True, observations=0, orders=0, runs=runs), indent=2))
    assert len(runs["rejected"]["wrong_status"]) == 7
    assert runs["intermediate"]["wrong_status"] == ["ask_0.000001", "bid_10000000"]
    assert not runs["current"]["wrong_status"]
