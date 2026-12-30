"""Synthetic boundary tests and verification of both replay receipts."""
from score import *
import unittest

class Toy:
    def __init__(self):
        self.feed=[(i,['A']) for i in range(0,306,6)]
        self.limit=306
        self.data={}
    def at(self,s,h,k=0):
        if h>=self.limit: raise IndexError('Out of time')
        return self.data.get((h,k),100.)

class Checks(unittest.TestCase):
    def test_horizon(self):
        self.assertEqual(bounds(OPEN,OPEN+timedelta(hours=10195))['scheduled_capacity'],99)
        self.assertEqual(bounds(OPEN,OPEN+timedelta(hours=10196))['scheduled_capacity'],100)
        self.assertEqual(bounds(OPEN,END)['scheduled_capacity'],171)
        self.assertEqual([x['minimum_early_stops_for_100'] for x in list(cadence()['spans_exclusive_end'].values())[1:]],[61]*4)
    def test_sizing(self):
        for fee in (310,3100,6200):
            for cash in (0,4200000,4262000,4324000,6200000,6260000,CASH,9000000):
                choices=[v for v in range(420000,630000,10000) if v+2*fee<=min(cash//10,820000)]
                self.assertEqual(size(cash,fee),max([0]+choices))
        self.assertEqual(pnl(620000,1,'standard'),-8678)
        self.assertEqual(pnl(620000,.85,'standard'),-101306)
    def test_end_boundary(self):
        t=Toy()
        t.limit=97
        self.assertEqual(simulate(t,False)[0],[])
        t.limit=98
        self.assertEqual([r[3] for r in simulate(t,False)[0]],[BEGIN+97*3600])
    def test_stop_and_gap(self):
        t=Toy()
        t.data[1,2]=85.
        self.assertEqual(exit_mark(t,'A',1),('stop',1,.85))
        t.data={(2,0):69.,(2,2):65.}
        self.assertEqual(exit_mark(t,'A',1),('stop',2,.69))
        t.data={(97,0):82.,(97,2):40.}
        self.assertEqual(exit_mark(t,'A',1),('time',97,.82))
    def test_missing_and_no_repair(self):
        t=Toy()
        t.data[1,0]=0.
        self.assertEqual(exit_mark(t,'A',1)[0],'no_entry')
        t.data={(6,0):0.}
        with self.assertRaises(ValueError): simulate(t,False)
    def test_next_free_grid(self):
        t=Toy()
        rows=simulate(t,False)[0]
        self.assertEqual([(r[0]-BEGIN)//3600 for r in rows],[0,102,204])
        t.data[6,2]=84.
        rows=simulate(t,False)[0]
        self.assertEqual([r[0] for r in rows[:2]],[BEGIN,BEGIN+12*3600])
    def test_drawdown_and_concentration(self):
        rows=[[0,'A',0,BEGIN+3600,'time',0,1,100000,CASH+100000],[0,'B',0,BEGIN+7200,'time',0,1,-80000,CASH+20000]]
        self.assertEqual(dd(rows)['absolute'],80000)
        self.assertAlmostEqual(dd(rows)['fraction'],80000/(CASH+100000))
        a=attribution(rows,lambda r:r[1],['A','B'])
        self.assertEqual(a['share_of_net'],5.)
        self.assertEqual(a['share_of_positive_group_totals'],1.)
    def test_calendar_ends(self):
        end=int(advance(OPEN,6).timestamp())
        rows=[[0,'A',0,BEGIN,'time',0,1,900,CASH+900],[0,'B',0,end,'time',0,1,-500,CASH+400]]
        periods=rolling(rows)
        self.assertEqual(periods[0][2:],(1,900))
        self.assertEqual(periods[1][2:],(1,-500))
        self.assertEqual(advance(OPEN.replace(day=31),6).day,28)
    def test_fingerprints(self):
        self.assertEqual(check(),PIN)
        self.assertEqual(results['seal'],critic['PIP20_seal'])
        self.assertEqual(results['digests'],critic['verified_inputs'])
        for p,h in results['digests'].items():
            self.assertEqual(sha(D/p),h)
        self.assertEqual(sha(D/'critic/receipt.json'),critic['critic_results_hash'])
        self.assertEqual(sha(D/'critic/ledgers.json'),critic['critic_ledger_hash'])
    def test_crosschecks(self):
        self.assertEqual(results['identical_original_engine_accounts'],6)
        self.assertEqual(critic['observed_path_checks'],12)
        self.assertEqual(critic['control_path_checks'],512)
        self.assertEqual(critic['daily_rolling_file_rows'],3300)
        prior=json.loads((D/'critic/receipt.json').read_bytes())
        for k,v in results['reference'].items():
            self.assertEqual(v['SOL_net'],prior['SOL_net'][k])
            self.assertEqual(v['cash_net'],prior['cash'])

results=json.loads((D/'results.json').read_bytes())
critic=json.loads((D/'critic/comparison.json').read_bytes())
if __name__=='__main__':
    tests=unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    ran=unittest.TextTestRunner(verbosity=2).run(tests)
    if not ran.wasSuccessful(): raise SystemExit(1)
    files=['Protocol.md','protocol.json','seal.py','score.py','results.json','ledgers.csv','controls.csv','rolling.csv',
           'critic/receipt.json','critic/ledgers.json','critic/reconstruct.py','critic/compare.py','critic/comparison.json','test_duration.py']
    write_json(D/'receipt.json',{'protocol':PIN,'scored_utc':results['as_of_utc'],'tests_passed':ran.testsRun,
        'round1_accounts_reproduced':results['identical_original_engine_accounts'],'independent_comparison':critic,
        'hashes':{p:sha(D/p) for p in files}})
