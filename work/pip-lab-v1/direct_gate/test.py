"""Synthetic cohorts without public or private event reads."""
from pathlib import Path
import sys,unittest,copy
sys.path.insert(0,str(Path(__file__).resolve().parent))
import split as op
r=op.day.reader
def make(dex,den,y,n=0):
    return dict(yes=set(y),denomination=den,pool=('example',n,den,dex,'kind'),approved=len(y)>=10 and r.MINIMUM<=set(y),
                clean=True,quote_kind='bound'if dex=='pumpswap'and den in op.CAT[:2]else'unavailable')
class Check(unittest.TestCase):
    def test_wrong_venue(self):
        self.assertEqual(op.select(make('raydium','direct',r.NAMES)),'other_venue')
        self.assertEqual(op.select(make('pumpswap','other',r.NAMES)),'other_pump')
        for kind in ('direct','wrapped'):
            self.assertEqual(op.select(make('pumpswap',kind,{})),kind)
    def test_split(self):
        rows=[make('pumpswap','direct',r.NAMES),make('pumpswap','direct',set(r.NAMES)-{'RUG_GUARD'}),
              make('pumpswap','wrapped',r.MINIMUM),make('raydium','direct',()),make('pumpswap','other',())]
        groups={key:op.count(r,[v for v in rows if op.select(v)==key])for key in op.CAT}
        self.assertEqual((groups['direct']['ten'],groups['direct']['approvals'],groups['direct']['pools']),(2,1,1))
        self.assertEqual(groups['wrapped']['ten'],0)
        top=dict(rows=5,pools=4,history_consistent=5,stored_approvals=1,both_veto_yes=2,smart_and_volume=2,
                 best=12,histogram=[2]+[0]*7+[1,0,0,1,1],
                 negative={k:sum(k not in row['yes'] for row in rows)for k in r.NAMES})
        op.reconcile(top,groups)
        for name in ('reviews','pools','clean','approvals','ten','both_risk','both_flow','best'):
            mutant=copy.deepcopy(groups)
            mutant['direct'][name]+=1
            with self.assertRaises(ValueError):op.reconcile(top,mutant)
    def test_empty(self):
        d=op.count(r,[])
        self.assertEqual((d['reviews'],d['best'],sum(d['yes'].values())),(0,0,0))
if __name__=='__main__':unittest.main()
