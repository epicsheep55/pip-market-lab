"""Synthetic fault injection, primary arithmetic and independent exhaustive checks."""
from fractions import Fraction as Q
from itertools import combinations, product
from pathlib import Path
import json
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import attention as a


def wire(obj):
    return json.dumps(obj, separators=(",", ":")).encode("ascii")


def board(start, columns=(), *, price=100):
    teams = {name: {"state": "empty"} for name in a.TEAMS}
    sales = []
    for name,item in zip(a.TEAMS,columns):
        if not item:
            continue
        base,gross,*currency = item
        quote = (currency or ["USDT"])[0]
        teams[name] = {"state":"leader","base":base,"quote":quote,"ask":price}
        if gross is not None and start > 8:
            bid = price + gross if price == 100 else gross
            sales.append(a.Sale(start,name,wire({"start":start,"team":name,
                "base":base,"quote":quote,"bid":bid})))
    return a.Decision(start,wire({"start":start,"teams":teams})),sales


def build(spec):
    frames,marks=[],[]
    for i,columns in spec.items():
        d,s=board(i,columns)
        frames.append(d)
        marks.extend(s)
    return frames,marks


def blind():
    frames,marks=build({
        7: [("A",0,"USDC"),("B",0)],
        8: [("A",0),("B",0)],
        9: [("A",-1),("B",0),("C",1)],
        10:[("A",None),("B",1)],
        11:[("A",0)],
        12:[],
        13:[("B",0),("C",0)],
        14:[("C",0),("B",0)],
        15:[],
        16:[("A",0),("B",0)],
        17:[("A",0),("B",0)],
        18:[("A",1),("D",-2),("E",0.5)]})
    frames[8]=a.Decision(15,b'{"start":15,"teams":{}}')
    return frames,marks


def dense(end=60):
    return build({i:[("A",0)] for i in range(7,end+1)})


def change(frame,*path,value):
    old=json.loads(frame.payload)
    sub=old
    for k in path[:-1]:
        sub=sub[k]
    sub[path[-1]]=value
    if isinstance(frame,a.Decision):
        return a.Decision(frame.slot,wire(old))
    return a.Sale(frame.slot,frame.team,wire(old))


def statuses(audit):
    return {s.slot:s.state for s in audit.scores}


class Blind(unittest.TestCase):
    def setUp(self):
        self.frames,self.marks=blind()
        self.audit=a.run(self.frames,self.marks,through=18)
        self.summary=a.summarize(self.audit)

    def test_masks(self):
        self.assertEqual(statuses(self.audit),{9:"complete",10:"unresolved",11:"complete",
            12:"empty",13:"complete",14:"complete",15:"masked",16:"masked",17:"masked",18:"complete"})
        self.assertEqual(self.summary["future"],42)
        self.assertEqual(self.summary["eligible_history"]["leaders"],13)
        self.assertEqual(self.summary["eligible_history"]["repeats"],6)
        self.assertEqual(self.summary["complete"],{"leaders":11,"repeats":4,"quote_switches":1,
            "bases":list("ABCDE"),"repeated_bases":list("AB")})
        self.assertEqual(self.audit.scores[0].picks[0].matches,((7,"USDC"),(8,"USDT")))
        self.assertEqual(self.audit.scores[2].picks[0].matches,((9,"USDT"),(10,"USDT")))
        self.assertEqual(self.audit.scores[-1].picks[0].matches,((16,"USDT"),(17,"USDT")))
        self.assertEqual([x.picks[0].repeat for x in self.audit.scores[4:6]],[False,False])

    def test_primary(self):
        summary=self.summary
        self.assertEqual([s.effect for s in a.results(self.audit)],list(map(Q,(".466",".2","0","0","-.266"))))
        self.assertEqual(summary["overall"]["effect"],Q(2,25))
        self.assertEqual(summary["overall"]["original"],Q(-3499,15000))
        self.assertEqual(summary["overall"]["skip"],Q(-2299,15000))
        self.assertEqual(summary["expected"],Q(4099,45000))
        self.assertEqual(summary["over_expected"],Q(-499,45000))
        self.assertEqual(summary["mixed_starts"],2)
        self.assertEqual(summary["fresh_less_repeat"],Q("-.12475"))
        self.assertEqual(summary["zero_base"],{"A":Q(1,75),"B":Q(1,15)})
        self.assertEqual(summary["best_slots"],[9])
        self.assertEqual(summary["drop_one_best"],Q("-.0165"))
        self.assertEqual(summary["overall"]["effect_signs"],dict(positive=2,negative=1,zero=2))
        self.assertEqual((summary["avoided_losses"],summary["missed_gains"]),(3,1))
        self.assertEqual(summary["first_half"]["starts"],5)
        self.assertIsNone(summary["second_half"]["effect"])

    def test_exhaustive(self):
        rows=list(a.results(self.audit))
        cards=[list(combinations((p.net for p in s.picks),s.omitted)) for s in rows]
        effects=[a.avg(-sum(subset,Q())/len(s.picks) for s,subset in zip(rows,draw))
                 for draw in product(*cards)]
        self.assertEqual(len(effects),9)
        self.assertEqual(a.avg(effects),self.summary["expected"])
        self.assertEqual(a.sign_counts(x-Q(".08") for x in effects),dict(positive=4,negative=4,zero=1))

    def test_simulation(self):
        actual=a.simulate(self.audit)
        # Independent integer payoff formula for the fixed five-start fixture.
        rng=random.Random(17281)
        strict=ties=0
        for _ in range(10000):
            s9=rng.sample(range(3),2)
            rng.sample(range(1),1)
            rng.sample(range(2),0)
            rng.sample(range(2),0)
            s18=rng.sample(range(3),1)
            total=600-sum((-1198,-200,798)[i] for i in s9)-(798,-2196,299)[s18[0]]
            strict+=total>1200
            ties+=total==1200
        self.assertEqual((actual["strict"],actual["ties"]),(strict,ties))
        self.assertEqual(actual["at_least"],Q(strict+ties,10000))
        print("Blind simulation",actual)

    def test_sale_repair(self):
        extra=board(10,[("A",-3)])[1]
        audit=a.run(self.frames,self.marks+extra,through=18)
        self.assertEqual(a.summarize(audit)["overall"]["effect"],Q(799,3000))
        self.assertEqual(self.audit.scores[2:],audit.scores[2:])
        self.assertEqual(self.audit.observations,audit.observations)

    def test_invalid_to_valid_empty(self):
        self.frames[8]=board(15)[0]
        audit=a.run(self.frames,self.marks,through=18)
        self.assertEqual(audit.scores[:6],self.audit.scores[:6])
        self.assertEqual(audit.scores[-1],self.audit.scores[-1])
        self.assertEqual(a.summarize(audit)["overall"]["effect"],Q(".1"))
        self.assertEqual([x.effect for x in list(a.results(audit))[-3:]],list(map(Q,(".1",".2","-.266"))))

    def test_order_and_closed_prefix(self):
        self.assertEqual(a.run(reversed(self.frames),reversed(self.marks),through=18),self.audit)
        for n in range(7,19):
            prefix=a.run([x for x in self.frames if x.slot<=n],[x for x in self.marks if x.slot<=n],through=n)
            self.assertEqual(prefix.scores,self.audit.scores[:max(0,n-8)])
            self.assertEqual(prefix.observations,self.audit.observations[:n-6])


class Boundaries(unittest.TestCase):
    def test_absences_and_duplicates(self):
        d,s=dense()
        for i in range(7,61):
            for mutated in (d[:i-7]+d[i-6:],d+[d[i-7]]):
                r=a.run(mutated,s,through=60)
                self.assertEqual([j for j,z in statuses(r).items() if z=="masked"],
                                 list(range(max(9,i),min(60,i+2)+1)))
        omit={7,8,9,34,35,59,60}
        r=a.run([x for x in d if x.slot not in omit],s,through=60)
        self.assertEqual([j for j,z in statuses(r).items() if z=="masked"],
                         [9,10,11,34,35,36,37,59,60])

    def test_fixed_halves(self):
        d,s=dense()
        for n,expected in ((34,(25,0)),(35,(25,0)),(36,(25,0)),(37,(25,1)),(60,(25,24))):
            r=a.run([x for x in d if x.slot<=n and x.slot!=34],[x for x in s if x.slot<=n],through=n)
            out=a.summarize(r)
            self.assertEqual((out["first_half"]["starts"],out["second_half"]["starts"]),expected)
        self.assertEqual([a.scheduled_ms(i) for i in (7,9,10,34,35,60)],
            [1798326000000,1798328400000,1798329600000,1798358400000,1798359600000,1798389600000])

    def test_envelope(self):
        for i in (False,True,7.0,6,61,"9",None):
            with self.assertRaises(a.Invalid):
                a.run([],[],through=i)
            with self.assertRaises(a.Invalid):
                a.run([a.Decision(i,b'{}')],[],through=60)
        with self.assertRaises(a.Invalid):
            a.run([a.Decision(11,b'{}')],[],through=10)
        with self.assertRaises(a.Invalid):
            a.run([],[a.Sale(9,"wrong",b'{}')],through=9)

    def test_missing_and_empty(self):
        audit=a.run([],[],through=9)
        self.assertEqual(audit.scores[0].state,"masked")
        d,s=build({7:[],8:[],9:[]})
        audit=a.run(d,s,through=9)
        result=a.summarize(audit)
        self.assertEqual(result["states"]["empty"],1)
        self.assertIsNone(result["overall"]["effect"])
        self.assertIsNone(result["drop_one_best"])
        self.assertIsNone(result["fresh_less_repeat"])
        self.assertIsNone(a.simulate(audit)["at_least"])

    def test_quote_matrix(self):
        items={"none":None,"same":("A",0),"different":("A",0,"USDC")}
        for left,right in product(items,repeat=2):
            d,s=build({7:[items[left]],8:[items[right]],9:[("A",0)]})
            r=a.run(d,s,through=9)
            p=r.scores[0].picks[0]
            self.assertEqual(p.repeat,(left,right)!=("none","none"))
            self.assertEqual(p.switched,"different" in (left,right))
            self.assertEqual(a.summarize(r)["complete"]["quote_switches"],int(p.switched))

    def test_cross_team_and_history_expiry(self):
        d,s=build({7:[("A",0,"USDC")],8:[],9:[None,("A",0)],10:[("A",0)]})
        r=a.run(d,s,through=10)
        self.assertFalse(any(x.repeat for t in r.scores for x in t.picks))
        self.assertEqual(a.summarize(r)["best_slots"],[9,10])
        self.assertEqual(a.summarize(r)["drop_one_best"],0)

    def test_no_quote_donation(self):
        d,s=dense(11)
        for name,value in (("start",8),("start",9.0),("team","ai"),("quote","USDC"),
                           ("base","AA"),("bid",None),("bid",False),("bid",0),("bid","100")):
            t=change(s[0],name,value=value)
            scores=a.run(d,[t]+s[1:],through=11).scores
            self.assertEqual([x.state for x in scores],["unresolved","complete","complete"])
            self.assertTrue(scores[1].picks[0].repeat)
        for extra in (s[0],change(s[0],"bid",value=120)):
            self.assertEqual(a.run(d,s+[extra],through=11).scores[0].state,"unresolved")

    def test_observation_shape(self):
        d,s=dense(11)
        normal=d[2]
        raw=normal.payload
        variants=[
            b'{',b'\xff',b'['*2000+b']'*2000,
            raw.replace(b'"start":9',br'"start":9,"st\u0061rt":9'),
            raw.replace(b'"majors":',br'"m\u0061jors":{},"majors":'),
            raw.replace(b'"ask":100',br'"ask":100,"\u0061sk":100'),
            raw.replace(b'"ask":100',b'"ask":NaN'),
            raw.replace(b'"ask":100',b'"ask":1e9999999999999999999999'),
            raw.replace(b'"ask":100',b'"ask":'+b'1'*129+b'.0'),
            raw.replace(b'"ask":100',b'"ask":1e-1001'),
            raw.replace(b'"A"',br'"\ud800"'),
            raw.replace(b'"A"',br'"\u0410"'),
            raw.replace(b'"state":"leader"',b'"state":"incomplete"'),
            raw.replace(b'"memes":{"state":"empty"}',b'"memes":{"state":"error"}'),
            raw.replace(b',"memes":{"state":"empty"}',b""),
            raw.replace(b'"memes":',b'"new":'),
            raw.replace(b'"memes":{"state":"empty"}',
                        br'"memes":{"state":"leader","base":"\u0041","quote":"USDC","ask":1}'),
        ]
        variants.extend(change(normal,"start",value=x).payload for x in (True,9.0,10,"9"))
        variants.extend(change(normal,"teams","majors",key,value=value).payload
            for key,value in (("quote","USD"),("quote",1),("state","error"),("base","a"),
                              ("base","A "),("base",1),("ask",True),("ask",0),("ask","100")))
        for v in variants:
            with self.subTest(prefix=v[:80]):
                d[2]=a.Decision(9,v)
                r=a.run(d,s,through=11)
                self.assertIsNotNone(r.observations[2].issue)
                self.assertFalse(r.observations[2].leaders)
                self.assertEqual([t.state for t in r.scores],["masked"]*3)
        for alt in (raw.replace(b'"A"',br'"\u0041"'),raw+b'\n ',
                    wire({"teams":dict(reversed(list(json.loads(raw)["teams"].items()))),"start":9})):
            d[2]=a.Decision(9,alt)
            self.assertEqual(a.run(d,s,through=11).scores[0].state,"complete")

    def test_exact_amounts(self):
        d,s=dense(9)
        def case(ask,bid):
            frame=a.Decision(9,d[2].payload.replace(b'"ask":100',b'"ask":'+ask))
            sale=a.Sale(9,"majors",s[0].payload.replace(b'"bid":100',b'"bid":'+bid))
            r=a.run(d[:2]+[frame],[sale],through=9)
            return r.scores[0].picks[0].net
        self.assertEqual(case(b"499",b"500"),0)
        self.assertEqual(case(b"499",b"500.000000000001"),Q(2,10**13))
        self.assertEqual(case(b"499",b"499.999999999999"),-Q(2,10**13))
        self.assertEqual(case(b"9.98e-399",b"1e-398"),0)
        self.assertGreater(case(b"1e1000",b"1e-1000"),-100)

    def test_tied_best_and_leave_one(self):
        d,s=build({7:[("A",0)],8:[],9:[("A",0),("C",1)],
                   10:[],11:[("B",None)],12:[("B",0),("A",1)]})
        r=a.summarize(a.run(d,s,through=12))
        self.assertEqual(r["best_slots"],[9,12])
        self.assertEqual(r["drop_one_best"],Q(".1"))
        self.assertEqual(r["zero_base"],{"A":Q(".05"),"B":Q(".05")})
        r=a.summarize(a.run(*dense(9),through=9))
        self.assertIsNone(r["drop_one_best"])
        self.assertEqual(r["zero_base"],{"A":0})


if __name__=="__main__":
    unittest.main(verbosity=2)
