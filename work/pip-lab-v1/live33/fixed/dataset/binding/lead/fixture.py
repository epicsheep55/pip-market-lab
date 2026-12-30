"""Completely invented records, using only public structure and fixed source pins."""
import json
from hashlib import sha256


def serialize(obj):
    return (json.dumps(obj, sort_keys=True, indent=1, allow_nan=False) + "\n").encode("ascii")


def fixture():
    profile = dict(mode="live", execution="real", risk_mode="fixed",
                   cash=10., equity=10., budget=10., connected=False, armed=False,
                   authorized=False, pending=False, funded=False, stale=[],
                   reference_only=True, positions=[], halt_until=0, protective_stops_active=False)
    smaller = dict(profile, cash=7.4, equity=8., capital=8., capital_exact="8.00", funded=True,
                   risk_mode="balance_no_pause", halt_policy="no_pause")
    release = dict(trial="e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04",
        code=sha256(b"invented code").hexdigest(), plan=sha256(b"invented plan").hexdigest(),
        pins={
            "discover":"97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c",
            "safety":"ceee0623ace45761eb628b97aa8680a718efeb8b6d1957b6d76cbad66c3af6c9",
            "observe":"6a56de246f8459e4e9c18c816b0e314fae08a356cba31c6ae30113f6478152c8",
            "route":"0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
            "collector":"205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e"},
        readers={
            "protocol/Protocol.md":"281ac7f9d9c6f324f4a55b1232d7e61abae8be82e54e243eca23ed114fd8990e",
            "protocol/accounting.py":"b13c277427fdc65104757c73e97dcca73a6952ba658a812042a06901dc569b27",
            "protocol/controls/schedule.py":"9408ecd6d75b312162c55033071310a511de578f2779dda077fc3d3a0634ecb5",
            "field/Reader.json":"d37b473fd023109d026b9367e06cf1a187029720e147f920bc1a8216aa9f050c",
            "field/Input.md":"df043901da583a5d554d22694fd082801c707935f41c1fa702aa0e99583e32c2",
            "field/second.py":"122e9a2582f5bfbbe4df505e6b0c2a7ea1fcbf6ddee7b5e40557caeb270262fa",
            "field/controls/adapter.py":"e800db6c042e01de5c5e66d69a2fe6b5db969048e71b89db62ac57c61c3a9287"},
        prior_last_scan=17769, scheduled=list("ABBABAABABBA"), study="public-only reference 1", first=1,
        profile=profile, synthetic_sizing=smaller, network_retries=0, scope="no wallet, no fees, no signing")
    lo = 1_900_000_000_000_000
    hi = lo + 1_800_000_000
    files = {"Research.json": serialize(dict(release, sealed_us=lo-5_000_000, start_us=lo, until_us=hi))}
    previous = sha256(files["Research.json"]).hexdigest()
    cycles, requests, details, diagnostics, screens = [], [], [], [], []
    def tick(us):
        return (us-lo)*1000 + 123_456_789_123_457
    for p in range(1, 13):
        t = lo + (p-1)*30_000_000 + 2000
        method, bps = ("order", 74) if p in (1,4,6,7,9,12) else ("build", 75)
        price, buy, sale, finish, review = (t+k*100_000 for k in (10,35,60,62,63))
        begin = buy-50_000
        for slot, kind, us in ((0,"price",price), (1,"entry",buy), (1,"sale",sale)):
            requests.append(dict(position=p, slot=slot, kind=kind, us=us, ns=tick(us)))
        def leg(amount, nominal, at):
            return dict(amount=amount, nominal=nominal, minimum=(nominal*(10000-bps)+9999)//10000,
                        dispatch_us=at, dispatch_ns=tick(at), receipt_us=at+50_000, receipt_ns=tick(at+50_000))
        entry = leg(750000, 1_000_000+p, buy)
        exit_leg = leg(entry["minimum"], 748000+p, sale)
        measures = dict(entry=entry, sale=exit_leg)
        details.append(dict(position=p, slot=1, measures=measures, dispatches=2,
            begin_ns=tick(begin), finish_ns=tick(finish), review_ns=tick(review), entry_bps=bps, sale_bps=bps))
        a = dict(method=method, amount=750000, bps=bps, reason="observed", event="pair",
                 begin_us=begin, buy_us=buy, sale_us=sale, finish_us=finish, batch_us=finish-begin,
                 pair_us=finish-buy, minimum=exit_leg["minimum"], exact_lot=True, checks_ok=True, fresh_now=True)
        row = dict(slot=1, coin=p, pool=p, selected=True, started=False, preflight=True, amount=750000, attempt=a)
        cycles.append(dict(position=p, screen_us=t, review_us=review, rows=[row]))
        health = dict(position=p, reads=5, profiles="ok", boosts="empty", new_pools="empty",
            trending_pools="empty", leads=1, watch_ids=0, watch="idle", quotes=1, priced=1, expired=0,
            invalid=0, ranked=1, slots="1", selected=1, state="selected", quote_1="ok")
        screens.append(dict(position=p, health=health))
        roles = ("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN "
                 "TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF").split()
        flags = dict.fromkeys("report mint usd_mark rate safety migration recent_sale tape_checked macro".split(), True)
        flags.update(adverse=False, creator_history=False)
        diagnostics.append(dict(reason="assigned", rug=[], flags=flags, position=p, slot=1,
            target_8=600000, macro_observed=True, chart_ready=False, votes=dict.fromkeys(roles, False), faults=0, yes=0))
        if p%4 == 0:
            block = dict(previous=previous, cycles=cycles[-4:], requests=requests[-12:], halt=None)
            raw = serialize(block)
            files[f"Round{p//4}.json"] = raw
            previous = sha256(raw).hexdigest()
    files["Observations.json"] = serialize(dict(start_us=lo, until_us=hi, cycles=cycles))
    counts = dict(listing=24, dex_quotes=12, gecko_lists=24, rug=12, sales=12, price=12,
                  mint=12, migration=12, entry=12, sale=12, macro=24)
    files["Detail.json"] = serialize(dict(terminal=previous, halt=None, screens=screens, diagnostics=diagnostics,
        details=details, requests=requests, counts=counts, statuses={k+"_200":v for k,v in counts.items()},
        guard={}, problems={}, scope="Anonymous reference cases only", authorization=False))
    return files, release
