"""Offline synthetic blind vector and exact counterexamples. Run with -I -B."""
from pathlib import Path
import json
import sys
from unittest import TestCase, main

sys.path.insert(0,str(Path(__file__).resolve().parent))
from omission import F, TEAMS, Leader, Start, controls, report, score, summary, TOL
sys.path.pop(0)


def row(chars='',returns=()):
    packet=dict.fromkeys(TEAMS,None)
    for i,ch in enumerate(chars):
        if ch=='.':
            continue
        g=returns[i] if i<len(returns) else '0'
        packet[TEAMS[i]]=Leader(ch,'USDT',str(g) if g is not None else None)
    return packet


def blind():
    h={7:row('AB'),8:row('AB'),9:row('ABC',(-1,0,1)),10:row('AB',(None,1)),
       11:row('A'),12:row(),13:row('BC'),14:row('CB'),15:None,
       16:row('AB'),17:row('AB'),18:row('ADE',(1,-2,'.5'))}
    h[7][TEAMS[0]]=Leader('A','USDC','0')
    return h


def synthetic(i,values,m):
    return Start(i,tuple(str(k) for k in range(len(values))),
                 tuple(F(x) for x in values),tuple(k<m for k in range(len(values))))


class TestControls(TestCase):
    def test_support(self):
        ready,rows=score(blind(),18)
        self.assertEqual([(s.index,s.k,s.m) for s in ready],[(9,3,2),(11,1,1),(13,2,0),(14,2,0),(18,3,1)])
        self.assertEqual([r['status'] for r in rows],
                         ['priced','unpriced','priced','checked_empty','priced','priced',
                          'invalid_current','invalid_history','invalid_history','priced'])
        self.assertEqual(rows[0]['quote_change_any'],['A'])
        self.assertEqual(rows[0]['quote_change_latest'],[])
        self.assertEqual(rows[1]['skipped'],['A','B'])
        self.assertEqual(rows[-1]['skipped'],['A'])

    def test_hand_reconciliation(self):
        s=OUT['stats']
        self.assertEqual(s['original'],F(-3499,15000))
        self.assertEqual(s['cash_skip'],F(-2299,15000))
        self.assertEqual(s['effect'],F('0.08'))
        self.assertEqual(s['uniform_expected_effect'], F(4099,45000))
        self.assertEqual(s['effect_less_expected'],F(-499,45000))
        self.assertEqual(s['fresh_minus_repeat'],F('-.12475'))
        self.assertEqual(s['neutralize_base'],{'A':F(1,75),'B':F(1,15)})
        self.assertEqual(s['remove_one_best'],F('-.0165'))
        self.assertEqual(s['best_start_ids'],[9])
        self.assertEqual((s['avoided_losses'],s['missed_gains'],s['tie_starts']),(3,1,2))
        self.assertIsNone(OUT['halves'][1]['effect'])
        e=OUT['control']['exact']
        self.assertEqual((e['schedules'],e['tied'],e['better'],e['tail']),(9,1,4,F(5,9)))
        self.assertEqual(OUT['control']['calls'],50000)

    def test_fixed_halves(self):
        h={s:row() for s in range(7,61)}
        for s in (33,34,35):
            h[s]=row('A')
        ans=report(h,60)
        self.assertEqual([v['starts'] for v in ans['halves']],[2,1])
        self.assertEqual([v['effect'] for v in ans['halves']],[F('.1'),F('.2')])
        self.assertEqual(ans['counts']['checked_empty'],49)

    def test_duplicate_cross_category_and_missing_slot(self):
        h=blind()
        h[8]=row('AA')
        h[13].pop('memes')
        x=score(h,18)[1]
        self.assertEqual([x[i]['status'] for i in (0,1,2,4)],
                         ['invalid_history','invalid_history','priced','invalid_current'])

    def test_quote_integrity(self):
        h=blind()
        h[9]['majors']=Leader('A','USDT','-1','USDC')
        r=score(h,18)[1]
        self.assertEqual(r[0]['status'],'unpriced')
        self.assertEqual(r[2]['skipped'],['A'])

    def test_input_permutations(self):
        h=blind()
        mixed={s:dict(reversed(list(v.items()))) if v else None for s,v in reversed(list(h.items()))}
        a=score(mixed,18)[0]
        self.assertEqual(a,score(h,18)[0])
        self.assertEqual(controls(reversed(a)),OUT['control'])

    def test_ties_and_multiplicity(self):
        a=synthetic(9,[0,6*TOL,12*TOL],1)
        b=synthetic(10,[0,0],1)
        t=controls([a,b])['exact']
        self.assertEqual((t['schedules'],t['tied'],t['tail']),(6,4,F(2,3)))
        self.assertEqual(controls([synthetic(9,[0,0,3],1),synthetic(10,[0,2],1)])['exact']['tail'],F(1,3))
        self.assertEqual(summary([synthetic(9,[-TOL],1)])['positive_starts'],1)
        self.assertEqual(summary([synthetic(9,[TOL],1)])['negative_starts'],1)

    def test_unscaled_denominator(self):
        a=synthetic(9,[12,0,0,0],1)
        b=synthetic(10,[-5,-5,6],2)
        self.assertEqual(summary([a,b])['effect'],F(1,6))
        self.assertEqual(controls([a,b])['exact']['tail'],F(1,3))

    def test_random_variance(self):
        a=synthetic(9,[-2,0,2,4],2)
        b=synthetic(10,[0,2],1)
        self.assertEqual(controls([a,b])['variance'],F(1,6))

    def test_empty_and_all(self):
        self.assertEqual(controls([])['draws'],0)
        self.assertIsNone(summary([])['effect'])
        a=synthetic(9,[2,4],2)
        self.assertEqual(a.change,-3)
        self.assertEqual(controls([a])['tied'],10000)
        self.assertIsNone(summary([a])['remove_one_best'])
        self.assertIsNone(summary([a])['fresh_minus_repeat'])

    def test_identical_returns_preserve_multiplicity(self):
        a=synthetic(9,[2,2,2,2],2)
        b=synthetic(10,[1,1,1],1)
        t=controls([a,b])['exact']
        self.assertEqual((t['schedules'],t['distinct_sums'],t['tied']),(18,1,18))

    def test_support_limit_fallback(self):
        c=controls([synthetic(9,[1,2],1)],max_states=1)
        self.assertIsNone(c['exact'])
        self.assertEqual(c['expectation'],F(-3,4))


if __name__=='__main__':
    OUT=report(blind(),18)
    print(json.dumps(OUT,default=str,separators=(',',':')),flush=True)
    main()
