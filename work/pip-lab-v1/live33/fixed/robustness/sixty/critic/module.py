"""In-memory, integer nanosecond stress cases for the 60-cent study only."""
from hashlib import sha256
from pathlib import Path


S, MS, GAP = 10**9, 10**6, 2_125_000_000
INPUT, GUARANTEED = 600_000, 456_789
FACE = (INPUT,) * 3
TTL = {"mint":30, "rate":60, "market":90, "migration":90}


def advance(clock, delta):
    if type(delta) is int:
        delta = (delta, delta)
    assert min(delta) >= 0
    return tuple(t+d for t,d in zip(clock,delta,strict=True))


def elapsed(start, now):
    diff = [t-s for t,s in zip(now,start,strict=True)]
    assert min(diff) >= 0
    return max(diff)


def scenario(*, labels=(1,2,3), amounts=FACE, position=30*S, phase=4*S,
             proof_ages=None, service=100*MS, delays=None, work=None, events=None,
             review=0, missing_proof=(), previous=()):
    # Time zero is the registration boundary. Identity and eligibility are known
    # before all assignments. Other timing examples use equal positive clocks.
    base = (position,position)
    batch = now = advance(base,phase)
    prior_send = advance(base,S)  # earlier shared Jupiter price observation
    reserved = set(previous)
    rows = []
    for label, amount in zip(labels, amounts, strict=True):
        reason = "repeat" if label in reserved else "assigned" if amount == INPUT else "size"
        reserved.add(label)
        rows.append(reason)
    assigned = tuple(i for i,x in enumerate(rows) if x == "assigned")
    calls = []

    def limit(pair=None):
        if max(now) >= 900*S:
            return "global"
        age = elapsed(base,now)
        if age >= 30*S:
            return "position"
        if elapsed(batch,now) >= 20*S:
            return "batch"
        for key, ttl in TTL.items():
            if age + (proof_ages or {}).get(key,0) > ttl*S:
                return key
        if pair is not None and elapsed(pair,now) > 12*S:
            return "pair"

    def end(stop=None):
        # Local completions are retained when common proof is unavailable.
        for i in assigned:
            if rows[i] == "assigned":
                rows[i] = "unsent"
            elif rows[i] == "local_pair" and not stop:
                rows[i] = "unproved" if i+1 in missing_proof else "verified"
        return dict(stop=stop, assigned=len(assigned), positive=rows.count("verified"),
                    starts=len(calls), slots=[s for s,_,_,_ in calls], rows=rows)

    for i in assigned:
        entry = None
        for leg, raw in (("entry",INPUT), ("reverse",GUARANTEED)):
            event = (events or {}).get((i+1,leg))
            if event == "stop":
                rows[i] = "stop"
                return end("stop")
            wait = max(0, *(GAP-(a-b) for a,b in zip(now,prior_send,strict=True)))
            now = advance(now,wait)
            now = advance(now,(work or {}).get((i+1,leg),0))
            hold = limit(entry)
            if hold:
                rows[i] = "before_"+hold
                return end(hold)
            assert all(a-b >= GAP for a,b in zip(now,prior_send,strict=True))
            if leg == "entry":
                entry = now
            calls.append((i+1,leg,raw,now))
            prior_send = now
            now = advance(now,(delays or {}).get((i+1,leg),service))
            if event in ("429","403","interrupt"):
                rows[i] = event
                return end(event)
            if event in ("price","route"):
                rows[i] = event
                break
            hold = limit(entry)
            if hold:
                rows[i] = "after_"+hold
                return end(hold)
            if leg == "reverse":
                rows[i] = "local_pair"
    now = advance(now,review)
    return end(limit())


def run():
    plan = Path(__file__).resolve().parents[3] / "operator/sixty/Plan.md"
    assert sha256(plan.read_bytes()).hexdigest()=="700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860"
    one = dict(labels=(1,),amounts=(INPUT,))
    prior = scenario(labels=(11,), amounts=(INPUT,),position=0)
    assert prior["positive"] == prior["assigned"] == 1
    controls = scenario()
    assert controls["positive"] == controls["assigned"] == 3 and controls["starts"] == 6
    terminal = {}
    for event in ("429","403","interrupt","stop"):
        current = scenario(events={(2,"entry"):event},previous=(11,))
        assert current["stop"] == event and current["assigned"] == 3
        assert current["rows"] == ["local_pair",event,"unsent"]
        assert current["slots"] == ([1,1] if event == "stop" else [1,1,2])
        terminal[event] = [prior[k]+current[k] for k in ("positive","assigned")]
        assert terminal[event] == [1,4]
    for event in ("price","route"):
        refusal = scenario(events={(2,"entry"):event})
        assert refusal["slots"] == [1,1,2,3,3] and refusal["positive"] == 2
        assert refusal["rows"] == ["verified",event,"verified"]
    mixed = scenario(events={(1,"entry"):"route",(2,"reverse"):"403"})
    assert mixed["rows"] == ["route","403","unsent"] and mixed["slots"] == [1,2,2]
    assert scenario(missing_proof=(2,))["rows"] == ["verified","unproved","verified"]
    repeated = scenario(labels=(9,9,10), amounts=(400000,INPUT,800000))
    assert repeated["rows"] == ["size","repeat","size"] and repeated["assigned"] == 0
    assert scenario(labels=(11,9,10),previous=(11,9,10))["starts"] == 0

    # Exact strict and inclusive boundaries. Compare against one ns of headroom.
    for key, parameters in (("global",dict(position=900*S-14_725*MS)),
                            ("position",dict(phase=19_275*MS)),
                            ("batch",dict(service=3_333_333_333,delays={(3,"reverse"):3_333_333_335}))):
        trial = scenario(**parameters)
        assert trial["starts"] == 6 and trial["stop"] == key and trial["rows"][-1] == "after_"+key
        if key == "batch":
            parameters["delays"][(3,"reverse")] -= 1
        else:
            parameters[next(iter(parameters))] -= 1
        assert scenario(**parameters)["positive"] == 3
        assert scenario(**parameters,review=1)["positive"] == 0
    assert scenario(**one,work={(1,"reverse"):9775*MS})["positive"] == 1
    assert scenario(**one,work={(1,"reverse"):9775*MS+1})["stop"] == "pair"
    for key, ttl in TTL.items():
        age = ttl*S - 14_725*MS
        assert scenario(proof_ages={key:age})["positive"] == 3
        assert scenario(proof_ages={key:age+1})["stop"] == key
    before = scenario(phase=19_375*MS)
    assert before["starts"] == 5 and before["rows"][-1] == "before_position"
    assert scenario(phase=19_200*MS)["positive"] == 3
    for drift in ((0,100*MS),(100*MS,0)):
        delayed = scenario(phase=19_200*MS,delays={(1,"entry"):drift})
        assert delayed["stop"] == "position" and delayed["starts"] == 6
    return dict(terminal=terminal, isolated=[refusal["positive"],refusal["assigned"]],
                pre_send=before, two_clocks=delayed, unsupported=repeated["assigned"],
                strict=["global","position","batch"], inclusive=["pair",*TTL])
