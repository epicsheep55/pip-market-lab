"""Synthetic controls and hostile or corrupt public input tests. No network."""
import unittest, io, zipfile, json
from archive import Bar, ts, parse, dig, MONTHS
from replay import *
H=3600
def fixture(n=48):
    return {s:{t:Bar(t,100,102,98,100,1000,1) for t in range(START-224*H,START+n*H,H)} for s in COINS}
def change(x,s,i,c):
    k=START+i*H
    x[s][k]=Bar(k,100,max(c,102),min(c,98),c,500,2)
def convert(x):
    return Tape(x,START-224*H,START,START+(len(x['BTC'])-224)*H)
def archive_test(m='2024-07',member=None,shift=0,high=102,slip=0,misq=0,duplicate=False):
    stamp=ts(*map(int,m.split('-')))
    name='ETHUSDT-1h-'+m+'.zip'
    key=name[:-4]+'.csv'
    stream=io.BytesIO();scale=1000 if m<'2025-01'else 1000000
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED)as z:
        raw=[]
        for h in range(80):
            n=0 if h==1 and duplicate else h
            t=stamp+3600*n
            raw.append(f'{t*scale+shift},100,{high},98,100,12,{(t+3600)*scale-1+slip},{1200+misq},20,10,1000,0\n')
        z.writestr(member or key,''.join(raw))
    blob=stream.getvalue()
    return ('ETH',m,blob,(dig(blob)+'  '+name).encode())
class ArchiveInputs(unittest.TestCase):
    def test_ms(self):self.assertEqual(len(parse(*archive_test())[0]),80)
    def test_micro(self):self.assertEqual(len(parse(*archive_test('2025-01'))[0]),80)
    def test_bad_checksum(self):
        a,b,c,d=archive_test()
        with self.assertRaises(ValueError):parse(a,b,c,b'0'*64+d[64:])
    def test_bad_name(self):
        with self.assertRaises(ValueError):parse(*archive_test(member='../unexpected.csv'))
    def test_bad_timestamp(self):
        with self.assertRaises(ValueError):parse(*archive_test(shift=1))
    def test_bad_end(self):
        with self.assertRaises(ValueError):parse(*archive_test(slip=-1))
    def test_bounds(self):
        with self.assertRaises(ValueError):parse(*archive_test(high=99))
    def test_vwap(self):
        with self.assertRaises(ValueError):parse(*archive_test(misq=200))
    def test_duplicate(self):
        with self.assertRaises(ValueError):parse(*archive_test(duplicate=True))
    def test_coverage(self):
        x=fixture()
        del x['ETH'][START]
        with self.assertRaises(ValueError):convert(x)
    def test_months(self):
        self.assertEqual((len(MONTHS),MONTHS[0],MONTHS[-1]),(25,'2024-07','2026-07'))
class Hypotheses(unittest.TestCase):
    def test_flat(self):
        t=convert(fixture())
        for rule in RULES:self.assertEqual(events(t,rule),[])
    def test_uses_only_history(self):
        x=fixture()
        for s in COINS:change(x,s,-1,104)
        change(x,'ETH',-1,100)
        t=convert(x)
        self.assertEqual(t.signal(-1)[0]['LAGGARD'],'ETH')
        for i in range(0,t.n):change(x,'ZEC',i,300)
        self.assertEqual(t.signal(-1),convert(x).signal(-1))
    def test_boundary_laggard(self):
        x=fixture()
        for s in COINS:change(x,s,-1,103)
        for s in ('BTC','BNB'):change(x,s,-1,100)
        self.assertEqual(convert(x).signal(-1)[0]['LAGGARD'],'BNB')
        change(x,'BTC',-1,100.1);change(x,'BNB',-1,100.1)
        self.assertIsNone(convert(x).signal(-1)[0]['LAGGARD'])
    def test_positive_median(self):
        x=fixture()
        change(x,'XRP',-1,50)
        self.assertIsNone(convert(x).signal(-1)[0]['LAGGARD'])
    def test_lag_midnight_tie(self):
        x=fixture()
        for s in ('SOL','ETH'):
            change(x,s,-1,115)
        t=convert(x)
        self.assertEqual(events(t,'RELATIVE'),[Event('ETH',-1,1,25,None,'timer')])
        self.assertEqual(events(t,'RELATIVE',0)[0].enter,0)
        self.assertIsNone(t.signal(0)[0]['RELATIVE'])
        self.assertEqual(t.signal(-1)[0]['C02'],'ETH')
    def test_horizon(self):
        x=fixture(24);change(x,'BTC',-1,119)
        t=convert(x)
        self.assertEqual(events(t,'RELATIVE'),[])
        self.assertEqual(len(events(t,'RELATIVE',0)),1)
    def test_gap(self):
        x=fixture()
        change(x,'ETH',-1,110);change(x,'ETH',0,45);change(x,'ETH',1,74)
        t=convert(x);e=events(t,'RELATIVE')[0]
        self.assertEqual((e.enter,e.leave,e.reason,exit_price(t,e,e.s)),(1,2,'low',74*P))
        self.assertLess(values(t,'RELATIVE','primary',[e])[1][0]['net_micro'],-200000)
    def test_hurdle(self):
        x=fixture();change(x,'ETH',-1,112.53)
        self.assertIsNone(convert(x).signal(-1)[0]['C02'])
        change(x,'ETH',-1,112.54)
        self.assertEqual(convert(x).signal(-1)[0]['C02'],'ETH')
    def test_btc(self):
        x=fixture();change(x,'BTC',-1,101);change(x,'SOL',-1,108)
        e=events(convert(x),'C04')[0]
        self.assertEqual((e.s,e.enter,e.leave,e.reason,e.trigger),('SOL',1,3,'signal',1))
        change(x,'BTC',-1,100)
        self.assertFalse(events(convert(x),'C04'))
    def test_creative_timer(self):
        x=fixture()
        for i in range(-1,21):change(x,'ETH',i,115)
        t=convert(x);e=events(t,'C02')[0]
        self.assertEqual((e.enter,e.leave,e.reason),(1,13,'timer'))
        self.assertEqual(events(t,'C02')[1].enter,15)
    def test_creative_stop(self):
        x=fixture();change(x,'ETH',-1,115);change(x,'ETH',1,85)
        t=convert(x)
        self.assertEqual(events(t,'C02')[0].reason,'signal')
        self.assertEqual(events(t,'C02',1,True)[0].reason,'low')
    def test_cooldown(self):
        x=fixture(72)
        for i in (-1,23,47):change(x,'ZEC',i,103+5*i/24)
        t=convert(x)
        self.assertEqual([e.enter for e in events(t,'RELATIVE')],[1])
        change(x,'XRP',23,120)
        self.assertEqual([e.enter for e in events(convert(x),'RELATIVE')],[1,25])
    def test_last_bar(self):
        x=fixture(25);change(x,'SOL',-1,106);change(x,'SOL',24,107)
        t=convert(x);e=events(t,'RELATIVE')[0]
        self.assertEqual(exit_price(t,e,e.s),107*P)
    def test_known_cost(self):
        self.assertEqual(sale(820000,100,100,rate('primary')),816726)
        self.assertEqual(sale(723662,100,100,rate('sol_stress')),700528)
    def test_exact_dollars(self):
        x=fixture(72);change(x,'SOL',-1,110)
        t=convert(x);ev=events(t,'RELATIVE')
        v,rows=values(t,'RELATIVE','primary',ev)
        self.assertEqual((v[-1],rows[0]['net_micro'],rows[0]['basket_micro']),(8276726,-3274,-3274))
    def test_block_constant(self):
        self.assertEqual(blocks([100]*730,1984,n=320),(.073,.073))
    def test_ledger(self):
        x=fixture(96);change(x,'SOL',-1,110);change(x,'SOL',2,70)
        t=convert(x);ev=events(t,'RELATIVE')
        for case in CASES:
            values0,rows=values(t,'RELATIVE',case,ev)
            row=snapshot(t,'RELATIVE',case,rows,values0,False)
            self.assertAlmostEqual(row['first']+row['second'],row['net'])
            self.assertGreater(row['max_dd'],0)
            self.assertLessEqual(row['largest_ticket'],.82)
if __name__=='__main__':unittest.main()
