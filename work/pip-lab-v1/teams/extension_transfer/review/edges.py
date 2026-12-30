"""Independent edge fixtures. No input files. Generated paths only."""
from io import StringIO
import unittest
from reconstruct import account, at, CAPITAL, grade, history, hold, tape, ticket, value

def sample(stop=720):
    return {k:([100.]*stop,[99.]*stop,[100.]*stop) for k in ('E','D','C','B','A')}

def scores(n=720):
    return {i:{'B':.03,'A':.03,'C':.02,'D':0.,'E':0.} for i in range(168,n,6)}

def go(s=None, f=None, end=402, rate='standard', renew=True, omit=''):
    return account(s or sample(), f or scores(), 168, end, rate, renew, omit)

class Boundaries(unittest.TestCase):
    def test_score_timing(self):
        s = sample()
        c = s['A'][2]
        c[0],c[1],c[94],c[95],c[96],c[167],c[168] = 90.,20.,19.,80.,170.,180.,1.
        rank = history(s,168,174)[168]
        self.assertEqual(rank['A'],1.625)
        c[168] = 300.
        self.assertEqual(history(s,168,174)[168],rank)
        c[95] = 200.
        self.assertEqual(history(s,168,174)[168]['A'],0)
        c[95],c[0] = 1.,181.
        self.assertEqual(history(s,168,174)[168]['A'],0)

    def test_window_discontinuity(self):
        s = sample()
        s['A'][2][0] = 0.
        f = history(s,168,180)
        self.assertNotIn('A',f[168])
        self.assertIn('A',f[174])
        s['B'][2][167] = 0.
        self.assertNotIn('B',history(s,168,174)[168])
        s['C'][2][168] = 0.
        self.assertIn('C',history(s,168,174)[168])

    def test_omit_before_ranking(self):
        r = scores()[168]
        self.assertEqual(grade(r,''),(5,'A'))
        self.assertEqual(grade(r,'A'),(4,'B'))
        del r['E']
        self.assertEqual(grade(r,'D'),(3,''))
        self.assertEqual(grade(r,'E'),(4,'A'))
        self.assertEqual(grade({k:0. for k in r},''),(4,''))

    def test_input_rejects_invalid_rows(self):
        title = 'symbol,utc,open,high,low,close\n'
        line = 'ADAUSDT,'+str(at(0))+',1,2,.5,1\n'
        sample_tape = tape(StringIO(title+line),'upper')
        self.assertEqual(sample_tape['ADAUSDT'][0][:2].tolist(),[1.,0.])
        for case in (line*2,line.replace('ADA','FOO'),line.replace('.5','1.1'),
                     line.replace('2,.5','inf,.5'),line.replace(str(at(0)),str(at(0)+1))):
            with self.assertRaises(ValueError):
                tape(StringIO(title+case),'upper')

    def test_minimum_size_and_fees(self):
        self.assertEqual([ticket(x,'standard') for x in
            (4261999,4262000,4361999,4362000,10_000_000)],[0,420000,420000,430000,620000])
        self.assertEqual(ticket(4300000,'stress'),0)
        for k,ret,fee,cut in (('standard',998,3100,10000),('lower',999,310,10000),
                               ('stress',995,6200,10000),('sale15',998,3100,9985)):
            v = value(620000,1.,k)
            expected = 620000*ret*ret*cut//10**10-620000-2*fee
            self.assertEqual((v['net'],v['friction'],v['raw']),(expected,-expected,0))

    def test_sale_before_low(self):
        s = sample()
        s['A'][1][265] = 2.
        r,rows,_,_ = go(s,renew=False)
        self.assertEqual((rows[0]['reason'],rows[0]['ratio'],rows[0]['duration']),('time',1.,96))
        self.assertEqual((rows[1]['entry'],r['stops']),(at(271),0))

    def test_renew_before_low(self):
        s = sample()
        s['A'][1][265] = 85.
        _,rows,log,_ = go(s)
        self.assertEqual((rows[0]['ratio'],rows[0]['reason'],log[0]['disposition'],log[0]['effective']),
                          (.85,'stop','stop_at_due',1))

    def test_approval_does_not_prevent_stop(self):
        s = sample()
        s['A'][1][264] = 80.
        _,rows,log,_ = go(s)
        self.assertEqual((rows[0]['exit'],rows[1]['decision'],log[0]['approved'],log[0]['effective']),
                         (at(264),at(270),1,0))

    def test_missing_at_each_boundary(self):
        for gap,decisions,approvals,rolls in ((170,0,0,0),(264,1,1,0),(265,1,1,0),(266,1,1,1),
                                              (360,2,1,1),(361,2,1,1)):
            s = sample()
            s['A'][0][gap] = 0.
            r,rows,_,_ = go(s)
            self.assertEqual((r['net'],r['unpriced_at'],r['cash'],r['closed_net'],len(rows)),
                             (None,at(gap),CAPITAL-623100,0,0))
            self.assertEqual((r['renewal_reviews'],r['approvals'],r['open_extensions']),
                             (decisions,approvals,rolls))
            self.assertEqual(r['reviews'],(gap-168)//6+1)
            self.assertIsNone(r['without_asset'])
            self.assertIsNone(r['extension_delta'])

    def test_missing_after_closed_loss(self):
        s = sample()
        s['A'][0][272] = 0.
        r,rows,_,_ = go(s,renew=False)
        self.assertEqual((r['sales'],r['entries'],r['closed_net'],r['cash']),(1,2,-8678,7368222))
        self.assertEqual(r['cash'],rows[0]['cash']-623100)
        self.assertIsNone(r['net'])

    def test_stop_at_entry_and_gap_stop(self):
        s = sample()
        s['A'][1][169]=85.
        s['A'][0][177]=74.
        s['A'][1][177]=40.
        r,rows,_,_ = go(s)
        self.assertEqual((rows[0]['duration'],rows[0]['ratio'],rows[1]['ratio'],r['worse_gaps']),
                         (0,.85,.74,1))

    def test_no_substitute_entry(self):
        s = sample()
        s['A'][0][169]=0.
        r,rows,_,first = go(s)
        self.assertEqual((r['missed_entry'],rows[0]['entry'],first),(1,at(175),('A',175,620000)))

    def test_boundaries(self):
        self.assertEqual(go(end=264)[0]['sales'],0)
        self.assertEqual(go(end=270)[0]['sales'],1)
        self.assertEqual(go(end=360)[0]['extensions'],0)
        self.assertEqual(go(end=366)[0]['extensions'],1)
        self.assertEqual(go(end=366)[2][0]['latest_bar'],at(263))

    def test_multiple_extensions(self):
        s = sample()
        s['A'][0][265] = 200.
        s['A'][0][361] = 300.
        s['A'][0][457] = 150.
        r,rows,log,_ = go(s,end=474)
        self.assertEqual((r['extensions'],r['sales'],r['paid'],r['closed_hours']),(2,1,623100,288))
        self.assertEqual({v['cash'] for v in log},{CAPITAL-623100})
        self.assertEqual((rows[0]['ratio'],rows[0]['original_net']),
                         (1.5,value(620000,2.,'standard')['net']))
        self.assertEqual(r['extension_delta'],r['net']-rows[0]['original_net'])
        self.assertEqual(r['without_asset'],0)

    def test_no_stop_reset(self):
        s = sample()
        s['A'][0][265] = 190.
        s['A'][1][266] = 86.
        s['A'][1][267] = 85.
        self.assertEqual(go(s)[1][0]['exit'],at(267))

    def test_renewal_rejections(self):
        for ranking,why in (({'A':1},'quorum'),(dict.fromkeys('ABCDE',0.),'none'),
                            ({'A':1,'B':2,'C':0,'D':0},'changed')):
            f=scores()
            f[264]=ranking
            _,rows,log,_=go(f=f)
            self.assertEqual((log[0]['reason'],rows[0]['exit']),(why,at(265)))

    def test_passive_requires_all_hours(self):
        for gap in (169,200,401):
            s=sample()
            s['A'][0][gap] = 0.
            ref = hold(s,('A',169,620000),401,'standard')
            self.assertEqual((ref['net'],ref['first_gap'],ref['missing_hours']),(None,at(gap),1))
        self.assertEqual(hold(sample(),('A',169,620000),401,'standard')['net'],-8678)
        self.assertIsNone(hold(sample(),None,401,'standard')['net'])

    def test_100th_elapsed_and_continuation(self):
        r,_,_,_=go(sample(11000),scores(11000),10800,renew=False)
        self.assertEqual((r['close_100']-at(168))//3600,10195)
        self.assertEqual(r['renewals_to_100'],0)

if __name__=='__main__':
    unittest.main(verbosity=2)

