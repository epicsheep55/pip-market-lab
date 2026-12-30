"""Synthetic chronology only. No prices, signals or timestamps from a study."""
from hashlib import sha256
import json


def encode(x):
    return (json.dumps(x, ensure_ascii=True, indent=1, sort_keys=True, allow_nan=False)+"\n").encode("ascii")


def seal(research, obs, d):
    files = {"Research.json":encode(research), "Observations.json":encode(obs)}
    prior = sha256(files["Research.json"]).hexdigest()
    cut_prior = prior
    cuts = []
    for c in obs["cycles"]:
        if c.get("enrolled_us") is None:
            continue
        p = c["position"]
        view = {k:c[k] for k in ("position","screen_us","screen_ns","enrolled_us","enrolled_ns","assigned_slots")}
        labels = [label for label in d["diagnostics"] if label["position"] == p]
        records = [dict(original=dict(row,attempt=None),inputs={
                   k:v for k,v in label.items() if k not in
                   ("macro_observed","chart_ready","votes","faults","yes","interrupted")})
                   for row,label in zip(c["rows"],labels,strict=True)]
        raw = encode(dict(view,original=records,previous=cut_prior))
        files[f"Cut{p:02d}.json"] = raw
        cut_prior = sha256(raw).hexdigest()
        cuts.append(dict(position=p,digest=cut_prior))
    for i in range(3):
        end = 4*i+4
        block = dict(previous=prior, cycles=obs["cycles"][end-4:end],
                     requests=[r for r in d["requests"] if end-4 < r["position"] <= end],
                     halt=d["halt"] if d["halt"] and d["halt"]["position"] <= end else None)
        raw = encode(block)
        files[f"Round{i+1}.json"] = raw
        prior = sha256(raw).hexdigest()
    files["Detail.json"] = encode(dict(d,terminal=prior,cuts=cuts))
    return files


LO = 1_900_000_000_000_000


def tick(us):
    return (us-LO)*1000+1_234_567_890_123


def fixture():
    base = dict(mode="live",execution="real",risk_mode="fixed",cash=10.,equity=10.,budget=10.,
                connected=False,armed=False,authorized=False,pending=False,funded=False,stale=[],
                reference_only=True,positions=[],halt_until=0,protective_stops_active=False)
    native = dict(base, cash=7.4,equity=8.,capital=8.,capital_exact="8.00",funded=True,
                  risk_mode="balance_no_pause",halt_policy="no_pause")
    release = dict(profile=native, transport=base, scheduled=["Order"]*12, first=1,network_retries=0,
                   code=sha256(b"synthetic code").hexdigest(),plan=sha256(b"synthetic plan").hexdigest(),
                   study="synthetic")
    research = dict(release,sealed_us=LO-5_000_000,start_us=LO,until_us=LO+900_000_000)
    obs = dict(start_us=LO,until_us=research["until_us"], cycles=[])
    counts = dict(listing=24,gecko_lists=24,dex_quotes=12,rug=12,sales=12,mint=12,price=12,
                  migration=12,macro=24,entry=12,sale=12)
    d = dict(screens=[], requests=[], diagnostics=[], details=[], halt=None, counts=counts,
             statuses={k+"_200":v for k,v in counts.items()}, guard={},problems={},
             scope="Anonymous 600000 nominal cases only", authorization=False)
    for p in range(1,13):
        t = LO+30_000_000*(p-1)+5_000
        price, begin, lock, buy, ready, sale, finish, review = (
            t+100_000*k for k in (3,20,24,30,31,55,57,58))
        h = dict(position=p,reads=5,profiles="ok",boosts="empty",new_pools="empty",trending_pools="empty",
                 leads=1,watch_ids=0,watch="idle",quotes=1,priced=1,expired=0,invalid=0,
                 ranked=1,slots="1",selected=1,state="selected",quote_1="ok")
        d["screens"].append(dict(position=p,health=h))

        def leg(amount,nominal,us):
            return dict(amount=amount,nominal=nominal,minimum=(nominal*9926+9999)//10000,
                        dispatch_us=us,dispatch_ns=tick(us),receipt_us=us+40_000,receipt_ns=tick(us+40_000))
        entry = leg(600000,1_000_000+p,buy)
        exit_leg = leg(entry["minimum"],597000+p,sale)
        d["requests"].append(dict(position=p,slot=0,kind="price",us=price,ns=tick(price),
                                  slots=[1],recipient_slots=[1],status=200,send_us=price,
                                  send_ns=tick(price),send_wall_ns=price*1000))
        for k, q in (("entry", entry),("sale",exit_leg)):
            d["requests"].append(dict(position=p,slot=1,kind=k,us=q["dispatch_us"],ns=q["dispatch_ns"],
                                      method="order",bps=74,amount=q["amount"],status=200,
                                      send_us=q["dispatch_us"],send_ns=q["dispatch_ns"],
                                      send_wall_ns=q["dispatch_us"]*1000))
        detail = dict(position=p,slot=1,measures=dict(entry=entry,sale=exit_leg),dispatches=2,
                      prepared_starts=2,entry_bps=74,
                      sale_bps=74,begin_ns=tick(begin),finish_ns=tick(finish),finish_us=finish,
                      begin_us=begin,review_ns=tick(review),entry_minimum=entry["minimum"],fresh_all=True,
                      amounts={k:[leg["amount"],leg["nominal"],leg["minimum"]]
                               for k,leg in (("entry",entry),("sale",exit_leg))},
                      entry_ok_us=ready,entry_ok_ns=tick(ready))
        d["details"].append(detail)
        attempt = dict(method="order",bps=74,amount=600000,event="pair",reason="observed",
                       begin_us=begin,buy_us=buy,sale_us=sale,finish_us=finish,batch_us=finish-begin,
                       pair_us=finish-buy,minimum=exit_leg["minimum"],exact_lot=True,checks_ok=True,fresh_now=True)
        row = dict(slot=1,coin=p,pool=p,amount=600000,started=False,selected=True,
                   preflight=True,attempt=attempt)
        obs["cycles"].append(dict(position=p,screen_us=t,screen_ns=tick(t),review_us=review,
                                  review_ns=tick(review),rows=[row],enrolled_us=lock,
                                  enrolled_ns=tick(lock),assigned_slots=[1],
                                  batch_review=[(review+30000)*1000,tick(review+30000)],
                                  batch_publish=[(review+60000)*1000,tick(review+60000)]))
        flags = dict.fromkeys("report mint usd_mark rate safety migration recent_sale tape_checked macro".split(),True)
        flags.update(adverse=False,creator_history=False)
        d["diagnostics"].append(dict(position=p,slot=1,target_8=600000,target_10=750000,
                                     method="order",bps=74,gas_micro=20000,
                                     features=dict(liquidity_usd=60000.,whale_wallets=None,
                                         btc_change_pct=0.,sol_change_pct=0.,volatility_pct=1.),
                                     flags=flags,reason="assigned",rug=[]))
    return seal(research,obs,d),release
