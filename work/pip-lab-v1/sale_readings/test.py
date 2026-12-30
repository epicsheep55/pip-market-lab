"""Local synthetic controls. No named asset or operational record."""
import sys,unittest,copy
from pathlib import Path
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parent))
import observe as o
T=1798421400
FULL='22 swaps in 5m sample, 18 signers, 4 repeat swaps, 2 tracked signers'
PART='4 swaps in 5m sample, 3 signers, 1 repeat swaps, 0 tracked signers'
E=dict(mint=True,pair=True,creator=True,seller_wallets=1,flow_at=T,sale_at=T)
def note(text,backup=None):
    return o.note(['before',o.PREFIX+text+(' / Shrine: '+backup+o.END if backup else''),'after'])
def row(t=0,accepted=False):
    q=dict(entry=620000,buy=D(T+t-2),sale=D(T+t),price=D(1),cost=D(3000),units=7,scale=6,par=False,proceeds=639000)
    return dict(pool=(0,0,0,'pumpswap',0),denomination='wrapped',at=T+t,cycle=T+t,
                lot=q if accepted else None,clean=True,quote_kind='bound' if accepted else 'unavailable',
                quote_state='verified_full'if accepted else'skipped_sale',yes=set(o.day.reader.NAMES),
                approved=accepted,diagnosis=('zero','local_limit','sample'))
def example():
    reader=o.day.reader
    visits={0:[row(0,True),row(910),row(1200),row(2760),row(3222,True)]}
    gaps={'approved':{k:o.gap.count(reader,visits,'approved',T,*times)for k,times in o.gap.DELAYS.items()}}
    return o.assemble(reader,visits,T,gaps)
class Test(unittest.TestCase):
    def test_identity(self):
        for k in ('mint','pair','creator'):self.assertEqual(o.field({**E,k:''},T),'identity')
    def test_counts(self):
        for n,v in [(None,'no_count'),(0,'zero'),(1,'looks_current'),(-1,'invalid_count'),
                    (10**9,'looks_current'),(10**9+1,'invalid_count'),(True,'invalid_count'),
                    (1.,'invalid_count'),(False,'invalid_count')]:
            self.assertEqual(o.field(dict(E,seller_wallets=n),T),v)
    def test_time(self):
        for t,v in [(T-120,'looks_current'),(T-120.001,'stale'),(T+1,'future'),
                    (None,'time_missing'),(True,'time_missing'),(1e23,'time_missing')]:
            self.assertEqual(o.field(dict(E,sale_at=t),T),v)
        self.assertEqual(o.field(dict(E,flow_at=T-1),T),'inconsistent')
        self.assertEqual(o.field(dict(E,flow_at=T-200,sale_at=T-200),T),'stale')
    def test_primary(self):
        for raw,v in [('HTTP 429','429'),('HTTP 429 cooldown','cooldown'),('local request limit','local_limit'),
             ('HTTP 429XXX','unknown'),('timeout','unavailable'),('no fresh swaps','no_fresh'),
             ('HTTP 503','unavailable'),('malformed tape','malformed'),(FULL,'sample'),(PART,'sparse'),
             (FULL+', 8 earlier fills from overlapping samples','unknown'),
             ('308 swaps in 5m sample, 18 signers, 290 repeat swaps, 2 tracked signers, 8 earlier fills from overlapping samples','sample')]:
            self.assertEqual(note(raw),(v,'not_reported'))
    def test_backup(self):
        for t in ('HTTP 429','HTTP 429 cooldown','HTTP 503','local request limit','unavailable'):
            for sample,b in [(FULL,'sample'),(PART,'sparse'),('no fresh swaps','no_fresh')]:
                self.assertEqual(note(t,sample),(note(t)[0],b))
    def test_contradictions(self):
        bad='unknown','not_reported'
        for x in (None,{},[True],[],['not a recognized note'],[o.PREFIX+'HTTP 429']*2,[o.PREFIX+'HTTP 429 / Shrine: '+FULL]):
            self.assertEqual(o.note(x),bad)
        for p in (FULL,'HTTP 200','timeout','HTTP 403','no fresh swaps','malformed tape'):
            self.assertEqual(note(p,FULL),bad)
        self.assertEqual(note('HTTP 429',FULL+' untrusted'),bad)
        self.assertEqual(note(FULL.replace('18 signers','16 signers')),bad)
    def test_more_invalid(self):
        bad='unknown','not_reported'
        self.assertEqual(note('HTTP 200'),bad)
        self.assertEqual(note('HTTP 429','oversized tape'),bad)
        for t in (300,301,900,901,99999):
            a=f'{t} swaps in 5m sample, 1 signers, {t-1} repeat swaps, 0 tracked signers'
            self.assertEqual(note(a)[0],'sample'if t==300 else'unknown')
            b=a+f', {t-300} earlier fills from overlapping samples'
            self.assertEqual(note(b)[0],'sample'if 300<t<=900 else'unknown')
            self.assertEqual(note('local request limit',b),bad)
    def test_unsupported(self):
        sample=[o.PREFIX+'HTTP 429 / Shrine: '+FULL+o.END]
        for venue,denom in [('raydium','wrapped'),('pumpswap','direct'),('pumpswap','other')]:
            self.assertEqual(o.checked_note(sample,venue,denom),('unknown','not_reported'))
        self.assertEqual(o.checked_note(sample,'pumpswap','wrapped'),('429','sample'))
    def test_none(self):
        self.assertEqual(o.count([])['skipped'],0)
        self.assertEqual(o.count([row(0,True)])['fields'],{})
    def test_tallies(self):
        u=example()
        self.assertEqual((u['all']['n'],u['all']['skipped']),(5,3))
        for k,n in [('quarter_first',1),('quarter_all',2),('late_first',1),('late_all',2)]:
            self.assertEqual(u[k]['n'],n)
        self.assertEqual(u['all']['limited_no_sellers'],3)
        self.assertEqual(u['late_all']['limited_backup'],1)
        self.assertEqual(u['wrapped'],u['all'])
        o.validate(o.lib.merge([u,u]))
    def test_disjoint(self):
        hi=row(910);hi['diagnosis']=('no_count','429','sparse')
        mid=row(1200);mid['diagnosis']=('stale','unknown','not_reported')
        forged=row(950);forged['diagnosis']=('stale','429','not_reported')
        cases=example()
        for k in ('all','wrapped','quarter_all'):cases[k]=o.count([hi,mid])
        for k in ('late_first','late_all','other','direct'):cases[k]=o.count([])
        cases['quarter_first']=o.count([hi])
        o.validate(cases)
        cases['quarter_first']=o.count([forged])
        with self.assertRaises(ValueError):o.validate(cases)
    def test_malformed(self):
        ts=example()
        for k,d in [('n',23),('skipped',0),('fields',{'h':1}),('limited',4),
                 ('limited_no_sellers',0),('limited_backup',0),('backup_seen',2)]:
            bad=copy.deepcopy(ts)
            bad['late_first'][k]=d
            with self.assertRaises(ValueError):o.validate(bad)
if __name__=='__main__':unittest.main()
