"""Regression coverage for the read-only research appendix."""
from copy import deepcopy
from pathlib import Path
import json
import unittest
import sys

from friction import measure,table
from workflow import creator_stage,direct_samples, ROUTE, SOCIAL, opportunities, pairs, flow_breakdown, tag, matched_audit

AT=1798038322.
FX=dict(sol_usd=59,usdc_usd=1,rates_at=AT-1)


class CostStudy(unittest.TestCase):
    def test_same_setup_deposit_has_larger_effect_on_small_positions(self):
        small=measure(.42,FX,AT,754475)
        larger=measure(.62,FX,AT,754475)
        self.assertAlmostEqual(small['overhead_pct'],100*(.000754475+.0001)*59/.42)
        self.assertGreater(small['overhead_pct'],larger['overhead_pct'])
        self.assertTrue(small['within'])
        self.assertTrue(larger['within'])

    def test_double_deposit_can_fail_on_ideal_quote(self):
        self.assertFalse(measure(.42,FX,AT,1508950)['within'])
        self.assertFalse(measure(.62,FX,AT,1508950)['within'])
        self.assertIsNone(measure(.62,FX,AT,1508950)['headroom'])
        r=measure(.82,FX,AT,1508950)
        self.assertLess(r['principal'],.82)
        self.assertLessEqual(r['cost'],.82)
        self.assertTrue(r['within'])
        self.assertLess(r['headroom'],5)

    def test_costs_can_use_a_newer_synchronized_market_snapshot(self):
        d=dict(rates=dict(FX,rates_at=AT-33),rents={'165':754475,'170':767350},cutoff=AT+10,
               last=AT,rent_observed=AT-40,wallet=dict(connected=True,as_of=AT-2,sol_price=57,usdc_price=1))
        self.assertAlmostEqual(table(d)[0]['locked'],.000754475*57)
        d['wallet']['connected']=False
        self.assertFalse(table(d))
        d['wallet'].update(connected=True,as_of=AT+1)
        self.assertFalse(table(d))

    def test_missing_or_untrusted_values_return_no_projection(self):
        self.assertIsNone(measure(.82,{**FX,'sol_usd':0},AT,754475))
        self.assertIsNone(measure(.82,FX,AT+31,754475))
        self.assertIsNone(measure(.82,FX,AT,-5))
        self.assertIsNone(measure(.82,FX,AT,True))
        self.assertIsNone(measure(.82,FX,AT,5000001))
        self.assertIsNone(measure(.42,{**FX,'sol_usd':150},AT,754475))
        d=dict(rates=FX,rents={'165':754475,'170':767350},cutoff=AT+10,last=AT,rent_observed=AT-10)
        self.assertEqual(len(table(d)),12)
        self.assertFalse(table(dict(d,rent_observed=AT-4000)))


class Workflows(unittest.TestCase):
    def test_hypotheses_preserve_veto_and_sizing(self):
        votes=ROUTE|SOCIAL|{'DEV_WATCHER','VOLUME_ANALYST','MIGRATION','WHALE_TRACKER'}
        self.assertFalse(any(opportunities(votes|{'POSITION_SIZER'},True,0,0).values()))
        self.assertFalse(any(opportunities(votes|{'RUG_GUARD'},True,0,0).values()))

    def test_route_bound_is_not_an_approval(self):
        signals={'VOLUME_ANALYST','WHALE_TRACKER','POSITION_SIZER','MIGRATION','RUG_GUARD'}
        p=opportunities(signals,True,0,0)
        self.assertTrue(p['plus_x'])
        self.assertTrue(p['plus_dev'])
        self.assertFalse(p['quote_only'])
        self.assertFalse(p['social_only'])
        self.assertFalse(opportunities(signals,False,0,0)['plus_x'])
        self.assertFalse(opportunities(signals,True,1,0)['plus_dev'])

    def test_perfect_social_coverage_still_needs_risk_clearance(self):
        signals={'VOLUME_ANALYST','WHALE_TRACKER','POSITION_SIZER','MIGRATION','RUG_GUARD','DEV_WATCHER'}
        self.assertFalse(opportunities(signals|{'LIQUIDITY_WARDEN','SNIPER_EXEC','EXIT_MANAGER'},True,0,0)['social_only'])
        self.assertTrue(opportunities(signals|ROUTE,True,0,0)['social_only'])

    def test_match_review_ids_and_exact_coverage(self):
        rows=[dict(cycle=12,at=AT,token='one',reference=False,faults=[])]
        audit=dict(id=tag(rows),window=dict(total=1))
        self.assertIsNotNone(matched_audit(rows,audit))
        self.assertIsNone(matched_audit([dict(rows[0],cycle=13)],audit))
        self.assertIsNone(matched_audit([dict(rows[0],reference=True)],audit))

    def test_partial_data_are_not_negative_flow_observations(self):
        row=dict(reference=False,faults=[],votes=['VOLUME_ANALYST'],values={'whale_wallets':None,'whale_net_usd':None})
        b=flow_breakdown([row])
        self.assertEqual((b['few'],b['net'],b['unverified']),(0,0,1))
        row['values'].update(whale_wallets=2,whale_net_usd=320)
        b=flow_breakdown([row])
        self.assertEqual((b['few'],b['net'],b['unverified']),(1,1,0))

    def test_fifo_counterfactuals_keep_pairs_together(self):
        data=dict(start=AT,cycles=7,full=7,pairs=[dict(kind='explore',old=dict(token='x'),new=dict(token='y'),at=AT,
             marks={'300':dict(received=AT+322,old=4,new=5),'900':dict(received=AT+970,old=-4,new=-5)})])
        out=pairs(data,AT+370)['groups']['explore']
        self.assertEqual(out['five']['higher'],1)
        self.assertEqual(out['five']['median_diff'],1)
        self.assertEqual(out['five']['positive_outperformance'],1)
        losses=deepcopy(data)
        losses['pairs'][0]['marks']['300'].update(old=-4,new=-1)
        better=pairs(losses,AT+370)['groups']['explore']['five']
        self.assertEqual(better['higher'],1)
        self.assertEqual((better['original_up'],better['alternative_up'],better['positive_outperformance']),(0,0,0))
        self.assertEqual(better['median_new'],-1)
        self.assertEqual(out['fifteen']['pending'],1)
        out=pairs(data,AT+980)['groups']['explore']
        self.assertEqual(out['fifteen']['missing'],1)
        self.assertIsNone(out['fifteen']['median_diff'])
        data['pairs'][0]['marks']['300']['new']=None
        self.assertEqual(pairs(data,AT+980)['groups']['explore']['five']['missing'],1)
        data['pairs'].append(deepcopy(data['pairs'][0]))
        self.assertNotIn('explore',pairs(data,AT+980)['groups'])


    def test_prior_report_count_is_not_pending_wallet_history(self):
        self.assertEqual(creator_stage("2/2 prior RugCheck reports, prior liquidity flagged high risk"),'concern')
        self.assertEqual(creator_stage("Creator transactions verified 2/70"),'working')
        self.assertEqual(creator_stage("Review limit reached at 999 signatures"),'limit')
        self.assertEqual(creator_stage("Creator transactions verified 70/70", True),'complete')

    def test_wider_search_counts_repeated_presence_separately(self):
        a=dict(at=AT,primary=dict(matched=3,active=['a'],directional=['a']),extra=dict(matched=1,active=['b'],directional=[]))
        out=direct_samples([a,dict(a,at=AT-90),dict(a,at=AT+20)],AT-10,AT+50)
        self.assertEqual((out['n'],out['extra']['active'],out['extra']['unique']),(2,2,1))
        self.assertEqual(out['extra']['directional'],0)


    def test_joint_yes_gives_each_review_one_main_reason_without_relabeling_a_veto(self):
        row=dict(token='asset',reference=False,faults=[],approved=False,values={'impact_pct':1.89},
            votes=['VOLUME_ANALYST','WHALE_TRACKER'],coverage=dict(quote=True),quote='verified',
            vetoes=['MACRO_CHIEF'])
        a=flow_breakdown([row,dict(row,vetoes=['MACRO_CHIEF','RUG_GUARD']),
            dict(row,values={},quote='other',coverage=dict(quote=False)),
            dict(row,vetoes=[],token='other'),dict(row,vetoes=[],approved=True)])
        self.assertEqual(a['joint'],5)
        self.assertEqual(a['joint_tokens'],2)
        self.assertEqual([a['joint_'+key] for key in ('rug','impact','unpriced','votes','approved')],[1]*5)


    def test_temporary_wallet_state_is_separate_from_scanner_uptime(self):
        from appendix import readiness,connection
        on=dict(connected=True,armed=True)
        off=dict(connected=True,armed=False)
        rows=[dict(cycle=2,reference=True,faults=0,amount=.5,paper_amount=.42)]*3
        d=dict(wallet_timeline=[on,off,off,on,dict(connected=False,armed=False),on],
               reviews=rows+[dict(cycle=1,reference=False,faults=0,amount=.42,paper_amount=.42)])
        value=readiness(d)
        self.assertEqual([value[k] for k in ('periods','reference','unready_scans','eligible','different')],[2,3,1,1,3])
        self.assertIn('available again',connection(dict(readiness=value)))
        d['wallet_timeline'].append(off)
        self.assertNotIn('available again',connection(dict(readiness=readiness(d))))


    def test_holdout_cannot_move_earlier_or_include_a_split_scan_or_changed_source(self):
        import hashlib
        from tempfile import TemporaryDirectory
        from workflow import heldout
        rows=[dict(cycle=c,at=AT+sec) for c,sec in [(1,32),(2,29),(2,31),(3,65)]]
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            hashes={}
            for path in ['core/pipeline.py','data/feeds.py','data/direct_pools.py','data/review_memory.py']:
                f=root/path
                f.parent.mkdir(exist_ok=True)
                f.write_bytes(b'original')
                hashes[path]=hashlib.sha256(f.read_bytes()).hexdigest()
            lock=dict(frozen=AT,start=AT+30,cycle=2,sha=hashes)
            self.assertEqual(heldout(rows,lock,root),[rows[-1]])
            self.assertIsNone(heldout(rows,dict(lock,start=AT+29),root))
            self.assertIsNone(heldout(rows,dict(lock,sha={}),root))
            (root/'core/pipeline.py').write_bytes(b'changed')
            self.assertIsNone(heldout(rows,lock,root))
