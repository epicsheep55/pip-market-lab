"""PIP-177. Existing local projections only. No identifying fields in stored results."""
import sys
import hashlib
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
sys.path.insert(0,str(HERE))
import policy as p

FIXED = {
    "pump_trial/Design.json":"207e9380a5bf8ea2ad1096084509679a2fcbd940b827bc3d784b305786fe6ce1",
    "pump_trial/Replay.json":"d3c9388f5bec702928248188001385fa1f6453d53e192e214ef40b53b638a93a",
    "opening_trial/Design-2.json":"ba12f5b793f0a10dd84f7a51ff744cc715394b7bee41dc03fd8efb2742c02df2",
    "opening_trial/Replay-2.json":"db622475f436c4e77f9b894ac374541ba134d0ae2a4a73ec4a611f5fda7af864",
    "pilot_rules/Design-2.json":"530bbe48c997512d20338972b4c6401dce3751e1fe309bf879ce3625f8303e07",
    "pilot_rules/Paths-2.json":"9a0e6cb328bd2696814fe97bbd4693292c99f3630f7d55035605abadbfb31002",
    "teams/pump_admission/Checks.json":"169d3df174ce5747bda1576f039d8bcef1fdc3779c007d6e208f3267b093b043",
    "pump_sample/Projection.json":"5ccd4e710462e7fccdbd6fe618f2c01ad0f1b08a80064295038fe1df7d31859b",
    "opening_trial/Projection.json":"19b901149ec7ecbcfe3c766fbccca870a607882860785a1e92e885a43a883d19",
}
PLAN = "65bec34687353a915928bff25fe03a66e61b0ff5af8085f604046026696d9584"

def offline(event, args):
    if event in ("socket.connect","socket.getaddrinfo","socket.sendto","urllib.Request","subprocess.Popen"):
        raise PermissionError("offline calculation only")
    if event=="open" and len(args)>=2 and isinstance(args[1],str) and any(ch in args[1] for ch in "awx+"):
        if not isinstance(args[0],str) or Path(args[0]).resolve().parent!=HERE:
            raise PermissionError("write outside study")
sys.addaudithook(offline)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):
    return json.loads(path.read_bytes())
def put(name, data):
    path = HERE/name
    assert path.resolve()==path and path.parent==HERE
    encoded = (json.dumps(data, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()
    if not path.exists():
        with path.open("xb") as f:
            f.write(encoded)
    assert path.read_bytes()==encoded, "prior output changed"
    return sha(path)

def seal(mode):
    assert sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.dont_write_bytecode and sys.flags.isolated and __debug__
    assert sha(HERE/"Plan.md")==PLAN
    for fn,digest in FIXED.items():
        assert sha(LAB/fn)==digest,fn
    late = read(LAB/"pump_trial/Design.json")
    early = read(LAB/"opening_trial/Design-2.json")
    path = read(LAB/"pilot_rules/Design-2.json")
    assert early["original"]==sha(LAB/"opening_trial/Design.json")
    raw = read(LAB/"opening_trial/Design.json")
    assert raw["source"]==sha(LAB/"opening_trial/Input.json")
    for folder,group in (("pump_sample",late["frozen_inputs"]),("pump_trial",late["sources"]),
                         ("opening_trial",early["correction"]),("opening_trial",raw["method"]),
                         ("pilot_rules",path["implementation"])):
        for name,fingerprint in group.items():
            assert sha(LAB/folder/name)==fingerprint
    assert raw["prior"]==FIXED["pump_trial/Design.json"]
    assert late["usd"]==sha(LAB/"pump_trial/Marks.json")
    assert sha(LAB.parents[1]/"tmp/pip63-sample/SOLUSDC-1m-2026-10-15.zip")==raw["price_source"]
    for report,design in [("pump_trial/Replay.json","pump_trial/Design.json"),
                          ("opening_trial/Replay-2.json","opening_trial/Design-2.json"),
                          ("pilot_rules/Paths-2.json","pilot_rules/Design-2.json")]:
        assert read(LAB/report)["seal"]==FIXED[design]
    manifest = dict(files={name:sha(HERE/name) for name in ("Plan.md","study.py","policy.py","test_policy.py")},
                    verified=FIXED, conversion=raw["price_source"], clock="UTC", units="micro-USDC")
    if mode=="freeze" and not (HERE/"Seal.json").exists():
        put("Seal.json",dict(utc=datetime.now(UTC).isoformat(),manifest=manifest))
    assert read(HERE/"Seal.json")["manifest"]==manifest
    return sha(HERE/"Seal.json")

def inputs(sample):
    sys.path[:0]=[str(LAB/"pump_trial"),str(LAB/"opening_trial"),str(LAB/"pilot_rules")]
    import collect
    import track_v2
    counts = Counter()
    if sample=="opening":
        import revised
        old = revised.base
        assert revised.encode(revised.design())==(LAB/"opening_trial/Design-2.json").read_bytes()
        flow = old.join(old.rows("o",counts),old.rows("d",counts),counts)
        source = read(LAB/"opening_trial/Replay-2.json")["results"]
        parse = revised.exception
        start = old.START
        prices = old.bars()
    else:
        assert sample=="late"
        assert collect.enc(collect.design())==(LAB/"pump_trial/Design.json").read_bytes()
        flow = collect.past.feed(counts)
        source = read(LAB/"pump_trial/Replay.json")["results"]
        parse = collect.interpret
        start = collect.past.START
        prices = collect.inputs()[1]
    main = track_v2.bars()
    marks = [main[start+300+60*j] for j in range(16)]
    assert [marks[0],marks[15]]==prices
    return flow,counts,parse,source,start,marks,collect

def leaders(slots, tokens):
    ranked = sorted((s for s in slots if all(slots[s])),
                    key=lambda s:(-min(map(len,slots[s])),-sum(map(len,slots[s])),s))
    selected, seen = [],set()
    for s in ranked:
        if tokens[s] in seen:
            continue
        selected.append(s)
        seen.add(tokens[s])
        if len(selected)==3:
            break
    return selected,len(ranked)

def retrieve(sample):
    stream,counts,parse,old,start,marks,module = inputs(sample)
    end = start+300
    tags,filters = Counter(),Counter()
    slotsets = defaultdict(lambda:[set() for _ in range(5)])
    transactions = defaultdict(set)
    tokens,extension,previous = {},{},{}
    chosen = None
    windows = {}
    for t,d in stream:
        assert start<=t.ts<start+2700
        canonical = module.past.canon(t,d)
        filters[canonical] += 1
        if canonical!="kept":
            continue
        event = parse(t,d)
        tags[event["tag"]] += 1
        pool = t.pool
        if t.ts < end:
            assert tokens.get(pool,t.mint)==t.mint and type(t.token_2022) is bool
            tokens[pool]=t.mint
            extension[pool]=t.token_2022
            slotsets[pool][(t.ts-start)//60].add(t.slot)
            transactions[pool].add((t.slot,t.idx))
            previous[pool]=event
            continue
        if chosen is None:
            chosen,eligible = leaders(slotsets,tokens)
            assert len(chosen)==3
            old_lead = min(slotsets,key=lambda s:(-sum(map(len,slotsets[s])),-len(transactions[s]),s))
            old_meta = dict(slots=sum(map(len,slotsets[old_lead])),transactions=len(transactions[old_lead]),modern=extension[old_lead])
            assert old["summary"]["lead"]==old_meta and old["summary"]["choices"]==len(slotsets)
            windows = {s:{} for s in set(chosen+[old_lead])}
        if pool not in windows:
            continue
        assert tokens[pool]==t.mint
        j=(t.ts-end-5)//60
        if 0<=j<=15 and j not in windows[pool]:
            obs=module.observation(previous[pool],event)
            windows[pool][j]=(t.ts,obs)
        previous[pool]=event
    assert old["summary"]["all_labels"]==dict(tags)
    if sample=="opening":
        assert old["events"]==dict(counts) and old["filters"]==dict(filters)
    else:
        assert sum(filters.values())==counts["attempts"]
    m=module.m
    reference = {**old_meta,"buy":windows[old_lead].get(0,(None,"absent"))[1],
                 "sell":windows[old_lead].get(15,(None,"absent"))[1]}
    for item in old["scenarios"]:
        assert m.session(reference,item["input"],item["case"],item["accounts"],marks[0],marks[15])==item["single"]
    pools = []
    quality = Counter()
    for rank,pool in enumerate(chosen,1):
        seq=[windows[pool].get(j,(None,"absent")) for j in range(16)]
        quality.update("usable" if isinstance(q,m.Snapshot) else q for _,q in seq)
        pools.append(dict(rank=rank,modern=extension[pool],records=seq))
    audit=dict(prior_cases_checked=len(old["scenarios"]),visible=len(slotsets),all_five=eligible,chosen=len(pools),
               old_rank=chosen.index(old_lead)+1 if old_lead in chosen else None,
               quality=dict(quality),eligible_events=sum(tags.values()),prior_event_tallies_matched=True)
    assert sum(quality.values())==48
    return pools,marks,audit,m

def settle(pools,marks,m,setup,cut):
    observations = {}
    prepared = {}
    held = 0
    bridge_needed = setup=="new"
    for pool in sorted(pools,key=lambda q:(q["records"][0][0] or 10**12,q["rank"])):
        rank = pool["rank"]
        first = pool["records"][0][1]
        entry,lot = m.entry(first,p.FACE,marks[0],cut) if isinstance(first,m.Snapshot) else (first,0)
        if entry!="priced":
            prepared[rank]=dict(rank=rank,status="no_entry",reason=entry)
            continue
        costs = p.fill_cost(pool["modern"],marks[0],bridge_needed,setup)
        profile="reuse" if setup=="reuse" else "target_bridge" if bridge_needed else "target"
        assert costs["target"]+costs["bridge"]==m.locked(profile,pool["modern"],marks[0])
        if costs["reserved"]>p.CAP or held+costs["reserved"]>p.CASH:
            prepared[rank]=dict(rank=rank,status="no_entry",reason="capacity")
            continue
        held+=costs["reserved"]
        bridge_needed=False
        prepared[rank]=dict(rank=rank,**costs)
        assert lot>0
        seq=[None]
        for j in range(1,16):
            sec,view=pool["records"][j]
            if isinstance(view,str):
                seq.append(view)
                continue
            check,gross=m.liquidation(view,lot,marks[j],cut)
            if check!="priced":
                seq.append(check)
                continue
            seq.append(p.Exit(sec,view.y*marks[j]*lot,view.x*p.LAMPORTS,gross,p.charge(marks[j])))
        observations[rank]=seq
    validity=Counter("usable" if isinstance(z,p.Exit) else z for seq in observations.values() for z in seq[1:])
    cases=[]
    for cover in ("strict","observed"):
        alternatives={}
        for rule in ("clock","separate"):
            ledger=[]
            for rank,base in sorted(prepared.items()):
                if rank in observations:
                    row={**base, **p.follow(base["paid"],observations[rank],cover,rule)}
                else:
                    row=base.copy()
                ledger.append(row)
            alternatives[rule]=dict(rows=ledger,ledger=p.ledger(ledger,m.passive(p.FACE,marks[0],marks[15])))
        advantage = p.compare(alternatives["clock"],alternatives["separate"])
        cases.append(dict(cover=cover,**alternatives,advantage=advantage))
    return dict(setup=setup,haircut_bps=cut,lot_coverage=dict(validity),cases=cases)

def run(sample,proof):
    pools,marks,context,m = retrieve(sample)
    gate=p.admission(marks[0])
    assert not gate["minimum_fits"] and not gate["ticket_fits"]
    scenarios=[settle(pools,marks,m,setup,cut) for cut in (75,150) for setup in ("new","reuse")]
    result=dict(sample=sample,seal=proof,admission=gate,admitted=0,unchanged_cash=p.CASH,
                context=context,conditional=scenarios,qualified=False)
    assert seal("verify")==proof
    print(sample, put(sample+".json",result))

if __name__=="__main__":
    mode,=sys.argv[1:]
    assert mode in ("freeze","opening","late")
    proof=seal(mode)
    if mode=="freeze":
        print(proof)
    else:
        run(mode,proof)
