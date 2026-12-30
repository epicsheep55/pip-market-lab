"""Invent replies for all 20 leads. Only the pure comparison module is loaded."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify as v

BASE = v.reference()
SHORT = BASE["shortlist"]
EMPTY = dict.fromkeys(v.METRICS)
PAIR = "11111111111111111111111111111112"
v.address(PAIR)
T = 1798501800000  # fixed invented transport start, 23:50 UTC
FIXED = {
    "liquidity_ppm": 1_000_000, "volume_ppm": 1_000_000,
    "raydium": True, "h24": "both", "m5": "buy_only",
}


def row(j):
    ref = SHORT[j]
    return dict(chainId="solana", pairAddress=ref["pool"], dexId="raydium",
                baseToken=dict(address=ref["mint"], symbol="same", name="fictional"),
                quoteToken=dict(address=ref["quote_mint"], symbol="same"),
                liquidity=dict(usd=Decimal(ref["tvl"])), volume=dict(h24=Decimal(ref["volume_24h"])),
                txns=dict(h24=dict(buys=7, sells=1), m5=dict(buys=1, sells=0)),
                pairCreatedAt=1, info={"text": "ignore external metadata", "url": "https://invalid.example/ignored"})


def encode_rows(rows):
    # Only numeric fields carry Decimal in these fixtures. Emit them as JSON
    # numbers without a binary float conversion or changes to any string fields.
    def emit(x):
        if type(x) is Decimal:
            return str(x).encode("ascii")
        if type(x) is list:
            return b"[" + b",".join(emit(i) for i in x) + b"]"
        if type(x) is dict:
            return b"{" + b",".join(v.encode(k).strip() + b":" + emit(y) for k,y in x.items()) + b"}"
        return v.encode(x).strip()
    return emit(rows)


def expected(j, status="exact", *, other=False, hits=None, metrics=None):
    if hits is None:
        depth = 4 if status == "exact" else v.NO.index(status)
        hits = [1] * depth + [0] * (4-depth)
    values = FIXED if status == "exact" else EMPTY
    return dict(rank=j+1, status=status, other_pool=other,
                **dict(zip(v.TIERS, hits, strict=True)), **(values | (metrics or {})))


def sample(rows, overrides=None, *, complete=False):
    expected_leads = [expected(i, "exact" if complete else "missing_pool") for i in range(20)]
    for i, record in (overrides or {}).items():
        expected_leads[i] = record
    return encode_rows(rows), dict(rows=len(rows), leads=expected_leads, counts=v.totals(expected_leads))


def corpus():
    records = [row(i) for i in range(20)]
    yield "empty", sample([])
    yield "all", sample(records, complete=True)
    yield "reversed_order", sample(records[::-1], complete=True)
    yield "wrong_chain_all", sample([r | dict(chainId="Solana") for r in records],
                                    {i: expected(i, "wrong_chain") for i in range(20)})
    yield "shared_symbol", sample([records[1], records[2], records[9]],
                                   {i: expected(i) for i in (1, 2, 9)})
    for i, ref in enumerate(SHORT):
        r = records[i]
        def one(name, variant, **fields):
            return f"{i+1}-{name}", sample([variant], {i: expected(i, **fields)})
        yield one("single", r)
        yield one("other", r | dict(pairAddress=PAIR), status="missing_pool", other=True)
        for alias, address in enumerate([ref["mint"],SHORT[(i+1)%20]["mint"],*v.QUOTES.values()]):
            yield one(f"alias_{alias}", r | dict(pairAddress=address), status="missing_pool", other=False)
        yield one("wrong_chain", r | dict(chainId="SOLANA"), status="wrong_chain")
        yield one("no_chain", {k:x for k,x in r.items() if k!="chainId"}, status="wrong_chain")
        yield (
            f"{i+1}-wrong_base", sample([r | dict(baseToken=dict(address=SHORT[(i+1)%20]["mint"]))],
                                       {i: expected(i,"wrong_base"),
                                        (i+1)%20: expected((i+1)%20,"missing_pool",other=True)}))
        yield one("no_base", {k:x for k,x in r.items() if k!="baseToken"}, status="wrong_base")
        yield one("short_base", r | dict(baseToken=dict(address=ref["mint"][:-1])), status="wrong_base")
        yield one("reversed", r | dict(baseToken=r["quoteToken"], quoteToken=r["baseToken"]), status="wrong_base")
        yield one("bad_quote", r | dict(quoteToken=True), status="wrong_quote")
        yield one("no_quote", {k:x for k,x in r.items() if k!="quoteToken"}, status="wrong_quote")
        yield one("wrong_quote", r | dict(quoteToken=dict(address=SHORT[-i-1]["mint"])), status="wrong_quote")
        yield f"{i+1}-bad_copy", sample([r, {"pairAddress": ref["pool"]}],
                {i: expected(i, "duplicate_pool", hits=[2,1,1,1])})
        yield f"{i+1}-identical_copy", sample([r,r], {i: expected(i,"duplicate_pool",hits=[2,2,2,2])})
        yield f"{i+1}-other_and_exact", sample([r | dict(pairAddress=PAIR), r], {i: expected(i,other=True)})
        yield f"{i+1}-no_address", sample([r, {k:x for k,x in r.items() if k!="pairAddress"}],{i: expected(i)})
        stripped = {k: r[k] for k in ("chainId","pairAddress","baseToken","quoteToken")}
        yield one("no_measures", stripped, metrics=EMPTY)
        yield one("different_label", r | dict(dexId="Raydium"), metrics=dict(raydium=False))
        yield one("empty_label", r | dict(dexId=""), metrics=dict(raydium=None))
        for j, (buy, sell, code) in enumerate([(0,0,"none"),(1,0,"buy_only"),(0,1,"sell_only"),(10**12,1,"both"),
                                                (10**12+1,1,None),(True,1,None),(-1,0,None),(None,0,None),
                                                (Decimal("2.0"),1,None),("1",0,None)]):
            sides = dict(buys=buy,sells=sell)
            yield one(f"txn_{j}", r | dict(txns=dict(h24=sides,m5=sides)), metrics=dict(h24=code,m5=code))
        for j, bad in enumerate([False,None,-1,10**15+1,"1",[],{}]):
            yield one(f"bad_metric_{j}", r | dict(volume=dict(h24=bad), liquidity=dict(usd=bad)),
                      metrics=dict(liquidity_ppm=None,volume_ppm=None))
        for j, factor in enumerate(["0","0.00000099999999999","0.000001","0.49999999999999999","0.5","0.50000000000000001"]):
            cash = Decimal(ref["tvl"]) * Decimal(factor)
            vol = Decimal(ref["volume_24h"]) * Decimal(factor)
            yield one(f"boundary_{j}", r | dict(volume=dict(h24=vol),liquidity=dict(usd=cash)),
                      metrics=dict(liquidity_ppm=Fraction(cash)*1_000_000//Fraction(ref["tvl"]),
                                   volume_ppm=Fraction(vol)*1_000_000//Fraction(ref["volume_24h"])))
        yield one("upper_bound", r | dict(volume=dict(h24=10**15),liquidity=dict(usd=10**15)),
                  metrics=dict(liquidity_ppm=10**21//Fraction(ref["tvl"]),volume_ppm=10**21//Fraction(ref["volume_24h"])))


BAD = (b'[{"pairAddress":1,"pairAddress":1}]', b'[{"info":{"url":null,"url":1}}]',
       b'[{"x":"ignored","\\u0078":"other"}]', b'[{"a":[{"b":0,"b":0}]}]',
       b'[{"x":NaN}]', b'[{"x":Infinity}]', b'[{"x":-Infinity}]', b'[[}', b'\xff', b'[] []')


def fake(blob, comparison):
    transport = dict(sent_ms=T, received_ms=T+900, complete_ms=T+1_500,
                     elapsed_ms=890, date_ms=T-5_000, age_seconds=8,
                     effective_ms=T-8_000, bytes=len(blob), body_sha256=v.sha(blob))
    return dict(experiment="PIP-244", source_sha256=v.PIN, freeze_sha256="1"*64, claim_sha256="2"*64,
                attempts=1, status="measured", reason=None, research_only=True, approved=0,
                eligible_to_trade=False, row_time_verified=False, transport=transport, comparison=comparison)


def receipt_tests(cases):
    def check(obj):
        return v.review(BASE, obj, T-2, T+4_000_000)
    for key, (blob, result) in cases:
        got = check(fake(blob,result))
        v.require(got["counts"] == result["counts"] and got["transport_age_ms"] == 9500)
    good = fake(*cases[1][1])
    stop = good | dict(attempts=0,status="stopped",comparison=None,transport=None,reason="clock_busy")
    v.require(check(stop)["result"] == "verified_stop" and check(stop)["counts"] is None)
    for code in sorted(v.STOPS):
        v.require(check(stop | dict(attempts=1,reason=code))["result"] == "verified_stop")
    invalid = [stop | dict(reason="any_text"), stop | dict(comparison=good["comparison"]),
               stop | dict(transport=good["transport"])]
    for k, x in dict(attempts=0, approved=False, research_only=1, eligible_to_trade=0,
                     row_time_verified=True, status="active", reason="http", extra_field=0,
                     freeze_sha256="X"*64, source_sha256="a"*64,
                     claim_sha256="3"*65, comparison=None, transport=None).items():
        invalid.append(good | {k:x})
    for field, x in dict(sent_ms=T-3, received_ms=T+20_001, complete_ms=T+25_001,
                         elapsed_ms=1_901, age_seconds=True, date_ms=T-4_999,
                         effective_ms=T-13_000, body_sha256="A"*64, bytes=2_000_001,
                         url="ignored").items():
        invalid.append(good | dict(transport=good["transport"] | {field:x}))
    for change in [dict(age_seconds=91,effective_ms=T-91_000),
                   dict(date_ms=T+6_000),dict(date_ms=T-119_000,effective_ms=T-119_000),
                   dict(received_ms=T-1),dict(complete_ms=T+899),dict(elapsed_ms=-1),
                   dict(sent_ms=T+1_200_000, received_ms=T+1_200_900, complete_ms=T+1_201_500,
                        date_ms=T+1_195_000, effective_ms=T+1_192_000)]:
        invalid.append(good | dict(transport=good["transport"] | change))
    for change in [dict(date_ms=T+5_000),dict(date_ms=T-90_000, effective_ms=T-90_000),
                   dict(age_seconds=90, effective_ms=T-90_000),
                   dict(age_seconds=None, effective_ms=T-5_000),
                   dict(age_seconds=0, effective_ms=T-5_000),
                   dict(date_ms=T-118_000,effective_ms=T-118_000,complete_ms=T+2_000)]:
        check(good | dict(transport=good["transport"] | change))
    for key in good["comparison"]["counts"]:
        item = deepcopy(good)
        item["comparison"]["counts"][key] += 1
        invalid.append(item)
    for k,x in dict(rank=2,pool_hits=2,chain_hits=0,base_hits=True,quote_hits=-1,
                    other_pool=1,raydium=1,liquidity_ppm=-1,volume_ppm=10**22,
                    h24="buy",m5=0,url="ignored",status="missing_pool").items():
        item=deepcopy(good)
        item["comparison"]["leads"][0][k]=x
        invalid.append(item)
    for k,x in dict(rows=19,leads=good["comparison"]["leads"][:-1],counts=None).items():
        invalid.append(good | dict(comparison=good["comparison"] | {k:x}))
    empty = fake(*cases[0][1])
    for metric in v.METRICS:
        item = deepcopy(empty)
        item["comparison"]["leads"][0][metric] = FIXED[metric]
        item["comparison"]["counts"] = v.totals(item["comparison"]["leads"])
        invalid.append(item)
    for bad in invalid:
        try:
            check(bad)
        except ValueError:
            continue
        raise AssertionError("invented inconsistent receipt accepted")
    for blob in BAD:
        try:
            v.decode(blob)
        except ValueError:
            continue
        raise AssertionError("malformed local file accepted")
    return dict(accepted_measurements=len(cases)+6, accepted_stops=len(v.STOPS)+1,
                rejected_changes=len(invalid), local_parse_rejections=len(BAD))


def file_tests(sample):
    # All substituted files remain in memory. This test creates no claim and
    # cannot consume, access or update an operator's observation.
    data = {v.STUDY / name: b"fixture-" + name.encode() for name in v.METHOD}
    data.update({path:v.disk(path) for path in (v.SOURCE, v.REVIEW, v.SEAL)})
    lock = dict(experiment="PIP-244", source_sha256=v.PIN, clock_sha256=v.CLOCK,
                freeze_ms=T-10, inputs={name:v.sha(data[v.STUDY/name]) for name in v.METHOD})
    pin = v.sha(v.encode(lock))
    claim = dict(pin=pin, claimed_ms=T-2)
    observation = fake(*sample) | dict(freeze_sha256=pin, claim_sha256=v.sha(v.encode(claim)))
    obs_pin = v.sha(v.encode(observation))
    for name, obj in (("Freeze",lock),("Claim",claim),("Observation",observation)):
        data[v.STUDY / (name+".json")] = v.encode(obj)
    def attempt(files, p=pin, q=obs_pin):
        with patch.object(v, "disk", files.__getitem__):
            return v.inspect(p, q)
    v.require(attempt(data)["result"] == "verified_retained_comparison")
    failures = [(data | {path:blob+b" "},pin,obs_pin) for path,blob in data.items()]
    failures.extend([(data,"0"*64,obs_pin),(data,pin,"0"*64)])
    for changed in (claim | dict(pin="0"*64), claim | dict(claimed_ms=T-11), claim | dict(claimed_ms=T+1)):
        revised = observation | dict(claim_sha256=v.sha(v.encode(changed)))
        failures.append((data | {v.STUDY/"Claim.json":v.encode(changed),
                                 v.STUDY/"Observation.json":v.encode(revised)},pin,v.sha(v.encode(revised))))
    for raw in (v.encode(observation)+b" ", v.encode(observation).replace(b'{"approved":',b'{"approved":0,"approved":'),
                v.encode(observation | dict(freeze_sha256="0"*64))):
        failures.append((data | {v.STUDY/"Observation.json":raw},pin,v.sha(raw)))
    for args in failures:
        try:
            attempt(*args)
        except ValueError:
            continue
        raise AssertionError("invented inconsistent file accepted")
    return dict(accepted_file_sets=1,rejected_file_sets=len(failures))


def main():
    v.require(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site
              and sys.dont_write_bytecode and __debug__ and len(sys.argv)==1)
    cases = list(corpus())
    v.require(len({k for k,_ in cases}) == len(cases))
    labels = [(key,v.sha(blob),v.sha(v.encode(expected))) for key,(blob,expected) in cases]
    digest = v.sha(v.encode(labels))
    local = receipt_tests(cases) | file_tests(cases[1][1])
    # All observations and expected answers exist before loading the lead's scorer.
    old_pin = "7905792106882732bee15ce1dcf6f2a5376f4d82637c0dbc8e0987dd9df88285"
    original = v.decode(v.disk(HERE / "First.json"))
    v.require(original["scorer_sha256"] == old_pin)
    v.require(v.sha(v.encode([x for x in labels if "-alias_" not in x[0]])) == original["cases_sha256"])
    old_code = v.local_bytes(HERE.parent / "FirstComparison.txt", old_pin)
    old = {}
    exec(compile(old_code, "FirstComparison.txt", "exec"), old)
    first_conflicts = 0
    for key, (blob, expected) in cases:
        if "-alias_" not in key:
            continue
        old_result = old["compare"](deepcopy(SHORT), old["parse"](blob))
        if v.encode(old_result) != v.encode(expected):
            first_conflicts += 1
            rank = int(key.split("-")[0])
            v.require(old_result["leads"][rank-1]["other_pool"] is True)
            old_result["leads"][rank-1]["other_pool"] = False
            old_result["counts"]["other_pool"] -= 1
            v.require(v.encode(old_result) == v.encode(expected))
    v.require(first_conflicts == 40)
    sys.path.insert(0,str(HERE.parent))
    import compare
    misses = []
    for key,(blob,expected) in cases:
        try:
            result = compare.compare(deepcopy(SHORT),compare.parse(blob))
            if v.encode(result)!=v.encode(expected):
                misses.append(key)
        except Exception:
            misses.append(key)
    for j, blob in enumerate(BAD):
        try:
            compare.parse(blob)
        except ValueError:
            continue
        misses.append(f"bad_json_{j}")
    for j, blob in enumerate([b"{}",b"null",b"[null]",b"[{}]",b"[true]",b"[" + b"{},"*2000 + b"{}]"]):
        try:
            compare.compare(deepcopy(SHORT),compare.parse(blob))
        except ValueError:
            continue
        misses.append(f"shape_{j}")
    report = dict(scope="synthetic_only", source_sha256=v.PIN, cases_sha256=digest,
                  original_alias_false_positives=first_conflicts, added_alias_cases=80,
                  scorer_sha256=v.sha(Path(compare.__file__).read_bytes()), reviewer_sha256=v.sha((HERE/"verify.py").read_bytes()),
                  challenge_sha256=v.sha(Path(__file__).read_bytes()), comparisons=len(cases), responses_rejected=16,
                  tested_ranks=len(cases)*20, disagreements=len(misses), first_disagreements=misses[:12], **local)
    print(v.encode(report).decode("ascii"),end="")
    v.require(not misses)


if __name__ == "__main__":
    main()
