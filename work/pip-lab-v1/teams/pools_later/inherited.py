"""Byte-matched PIP-177 functions. Only read-only loader, picker and settlement."""
from pathlib import Path
from collections import Counter
import sys, json
LAB=Path(__file__).resolve().parents[2]
def read(path):
    return json.loads(path.read_bytes())
sys.path.insert(0,str(LAB/"teams/creative_pools"))
import policy as p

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

