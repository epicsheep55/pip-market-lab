"""Read one previously sealed public slice. Return only ordinal and monetary results."""
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
BASE = HERE.parent / "creative_pools"
P = 620_000
FLOOR = 589_000
SOL = 1_000_000_000
MARKS = dict(opening=104_220_000, late=105_280_000)
SOURCES = {
    "teams/reverse_costs/Plan.md": "cda0cda98d1e2b9a0e6071a9989c4ef3f15797925c73e8e71d690eec8c49a813",
    "teams/reverse_costs/independent/replay.py": "5d7c4c80cfe4ab61a961d0cad3e39f2639794e0d51d06fb8f9883bd5f01fbb48",
    "teams/reverse_costs/independent/Seal.json": "ac5b28ae5957e21a71383c5cbf98da737cc5fd7a8beda9c64afb77e8a10ae9bc",
    "pump_trial/value.py": "b73c51521bb7a02f1c9d1d54d4d65e58da91812e31ec3090c96e7ff339723132",
    "teams/creative_pools/Seal.json": "931cc48d0f617cef973a1d9a35e37d884f7cbb30f979c65e34c65d23fcbb08d7",
    "teams/creative_pools/study.py": "fcb2042f5f7913a47047e926a781833eead8f55759ac811b07a14901a59006ff",
    "teams/creative_pools/policy.py": "08f536382fa81dddcb581508c67295c7f5d1e19209c3b018ffef0b70b069b1f9",
    "teams/creative_pools/Supplement_seal.json": "201e83f2d33ec99f36d7058f8dd2eab4093da7ee8650640565548ec8b4ccbd59",
    "teams/creative_pools/Supplement.json": "45295fd8ac8f201d9a369d791f8fcc5333e2b9727b59c7e97bcf99d0c5ed987d",
    "teams/creative_pools/supplement.py": "b203acf451ca7928e92f6e79869526ef7704e26ff58f8f97a078ccbbc6bda2d8",
    "teams/creative_pools/verify/Comparison.json": "46077de37ad4ea33f0ca25777c100dced4c1edda5ca3420bb56890b5b00ce651",
    "teams/creative_pools/verify/Overlap.json": "a2555e24f27fedb7ea6e7f14d095dd9fe0065bf904c0da58d9c610f933042150",
}


def checks():
    for name, digest in SOURCES.items():
        assert hashlib.sha256((LAB / name).read_bytes()).hexdigest() == digest, name
    comparison = json.loads((BASE / "verify/Comparison.json").read_bytes())
    assert not comparison["errors"]
    for section, folder in (("lead", BASE), ("independent", BASE / "verify")):
        for name, digest in comparison[section].items():
            assert (folder / name).resolve().parent == folder
            assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    overlap = json.loads((BASE / "verify/Overlap.json").read_bytes())["aggregate"]
    assert overlap == dict(distinct_assets=6, distinct_pools=6, selections=6,
                           shared_assets=0, shared_pools=0)


def charge(price, units):
    return (price * units + SOL - 1) // SOL


def funding(price):
    network = charge(price, 50_000)
    provisional = charge(price, 5_050_000)
    target = charge(price, (128 + 170) * 5080)
    bridge = charge(price, (128 + 165) * 5080)
    return dict(mark_micro=price, provisional_reserve=provisional,
                provisional_minimum=400_000 + provisional, provisional_ticket=P + provisional,
                cap=800_000, admitted=0, cash_retained=8_000_000,
                target_deposit=target, bridge_deposit=bridge, network_leg=network,
                funding_both=P + 2 * network + target + bridge,
                funding_target=P + 2 * network + target, funding_reuse=P + 2 * network,
                gross_floor=FLOOR + 2 * network, net_floor=FLOOR)


def price(m, view, mark, entry_cut, return_cut, post):
    """One linked round trip, with a fresh lot whenever the first conversion changes."""
    state, units = m.entry(view, P, mark, entry_cut)
    if state != "priced":
        return "entry_" + state, None, None
    market = view
    if post:
        spend = P * SOL * (10000 - entry_cut) // (mark * 10000)
        base, fees = m.pay(spend, view.rates)
        retained = base + fees[0]
        market = m.Snapshot(view.x - units, view.y + retained, view.physical + retained, view.rates)
    state, proceeds = m.liquidation(market, units, mark, return_cut)
    if state != "priced":
        return "exit_" + state, None, None
    return "priced", proceeds, proceeds - 2 * m.charge(mark, 50_000)


def get_review():
    spec = importlib.util.spec_from_file_location("numerical_review", HERE / "independent/replay.py")
    code = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(code)
    return code.evaluate


def compute(label):
    checks()
    audit = get_review()
    funding_record = funding(MARKS[label])
    assert funding_record["provisional_minimum"] > funding_record["cap"]
    assert funding_record["funding_both"] > funding_record["cap"]
    sys.path.insert(0, str(BASE))
    import supplement
    seal = supplement.seal("verify")
    original = json.loads((BASE / "Supplement.json").read_bytes())
    assert original["seal"] == seal
    record = original["results"][label]
    rows, mark, m, earlier = supplement.horizon(label)
    assert mark == MARKS[label] and earlier["admitted"] == 0
    assert [r["rank"] for r in rows] == [1, 2, 3] and all(r["modern"] is True for r in rows)
    assert len({r["key"] for r in rows}) == len({r["token"] for r in rows}) == 3
    assert earlier["admission"]["minimum_immediate_receipt"] == funding_record["gross_floor"]
    assert earlier["admission"]["ticket_required"] == funding_record["provisional_ticket"]
    assert earlier["admission"]["minimum_required"] == funding_record["provisional_minimum"]
    october = next(case for case in record["dated"] if case["rate"] == 5080)
    assert len(october["attempts"]) == 3 and all(
        row["reserve"] == funding_record["funding_both"]
        and row["target_only_reserve"] == funding_record["funding_target"]
        and row["bridge_needed"] and not row["estimate_fits"] for row in october["attempts"])
    original_markers = {(x["rank"], x["haircut_bps"]): x for x in record["immediate"]}
    results = []
    for row in rows:
        rank, view = row["rank"], row["view"]
        for label_state, post in (("unchanged", False), ("post_buy", True)):
            cases, review_digest = [], hashlib.sha256()
            for cut in range(10_000):
                primary = price(m, view, mark, cut, cut, post)
                second = audit(view.x, view.y, view.physical, tuple(view.rates), mark, cut, post)
                assert primary == second, (label, rank, label_state, cut)
                if cut in (75, 150):
                    anchor = original_markers[rank, cut][label_state]
                    assert primary == (anchor["state"], anchor["receipt"], anchor["reuse_change"] + P)
                cases.append(primary)
                review_digest.update((json.dumps(second, separators=(",", ":")) + "\n").encode())
            asym = {key: price(m, view, mark, buy, sell, post)
                    for key, buy, sell in (("improve_sale_only", 75, 0), ("improve_buy_only", 0, 75))}
            results.append(dict(rank=rank, reserves=label_state, grid=cases, asymmetric=asym,
                                review_sha256=review_digest.hexdigest()))
    checks()
    return dict(sample=label, funding=funding_record, results=results)


if __name__ == "__main__":
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or not __debug__ or sys.argv[1:] not in (["late"], ["opening"])):
        raise SystemExit("Run through the isolated verifier")
    try:
        output = compute(sys.argv[1])
        print(json.dumps(output, separators=(",", ":"), allow_nan=False))
    except Exception as exc:
        # Do not expose archive content in failure reports.
        tb = exc.__traceback__
        while tb:
            print(Path(tb.tb_frame.f_code.co_filename).name, tb.tb_lineno, file=sys.stderr)
            tb = tb.tb_next
        raise SystemExit(type(exc).__name__) from None
