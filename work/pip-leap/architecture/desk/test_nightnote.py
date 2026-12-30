"""Offline layout fixtures and regression checks. Never release these examples."""
import json,unittest,sys,io,zipfile,copy,tempfile
from night_sources import *
from night import *
from unittest.mock import patch
BASE=HOME.parents[3]/'outputs/Pip-Leap/Desk'
def data(p,n):return payload(value(AR/p),n)
def pair(name):
    return extract('night',b'',value(AR/'overnight_pairs'/('fixture-'+name)/'Pairs.zip'))
def fixture(n):
    r=data('meter/fixture6/Reader.html','data')
    a=json.loads(value(AR/'shared'/['fixture1','fixture3','fixture4'][n%3]/'Summary.json'))
    cp={'index':n%3+1,'blocks':[{'index':0,'records':1556,'cleared':664,'full':True}]+[dict(index=i,records=1200+i,cleared=i,full=n%2==0)for i in range(1,n%3+2)]}
    if n==2:cp['blocks']=[None,None,None,None]
    t={'reader':r,'shared':a}
    if n!=0:t['night']=pair(['eligible-n158','solo-n158','empty-n158','ordinary-b'][n%4])
    if n>=2:t['price']=data('field/'+['mixed','blank','complete'][n%3]+'/Field.html','observations')
    return t,cp
def example(n):return materials(*fixture(n),1798463700,n!=2)
def sample(n):
    html=value(BASE/'Today.html').decode()
    need('id="nightHeading"'not in html)
    html=html.replace('</style>','__STYLE__</style>')
    out=embed(html,example(n)).replace('__STYLE__','')
    out=out.replace('Overnight review ·','Synthetic layout check ·')
    places=HOME/'night-checks';places.mkdir(exist_ok=True)
    need(places.resolve()==places)
    p=places/f'layout-{n}.html'
    need(p.resolve()==p and not p.is_symlink())
    p.write_bytes(out.encode())
    print(n,len(out),sha256(out.encode()).hexdigest()[:10])
class NightCard(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(materials({}, {},0,True),'')
        self.assertEqual(embed('empty',''),'empty')
        self.assertEqual(show(None,{},0),'')
        self.assertEqual(show(None,{'checkpoints':{'index':0}},0),'')
        self.assertEqual(show(None,{'checkpoints':{'index':1},'links':{}},0),'')
    def test_counts(self):
        self.assertIn('1 of 1,201',example(0))
        self.assertIn('3 of 2,403',example(1))
        self.assertIn('No verified reviews',example(2))
        self.assertIn('Session status unconfirmed',example(2))
        self.assertIn('Swaps off at this check',example(3))
        self.assertNotIn('6 of 4',example(3))
    def test_sums(self):
        self.assertIn('−10.75¢',example(3))
        self.assertIn('9 of 12 later',example(3))
        self.assertIn('0 of 12 later',example(4))
        self.assertIn('No later sale prices',example(4))
        self.assertIn('−26.99¢',example(5))
    def test_headings(self):
        doc='<style>__STYLE__</style><main id="desk" class="wrap"><h1>Did the picks beat cash?</h1></main>'
        for k in range(6):
            sample=embed(doc,example(k))
            self.assertEqual(sample.count('<h1'),1)
            self.assertEqual(sample.count('<article data-brief='),3 if k<2 else 4)
            self.assertIn('<h2>Did the picks beat cash?</h2>',sample)
            self.assertTrue(sample.index('nightHeading')<sample.index('Did the picks'))
    def test_none_or_partial(self):
        self.assertIn('Insufficient comparable prices',example(2))
        self.assertNotIn(' vs peers',example(1))
        self.assertIn(' vs peers',example(3))
        self.assertNotIn('Compare holding periods',example(0))
    def test_rejects_previews(self):
        self.assertRaises(ValueError,extract,'reader',value(AR/'meter/fixture6/Reader.html'),b'')
        self.assertRaises(ValueError,extract,'price',value(AR/'field/mixed/Field.html'),b'')
    def test_integrity(self):
        stamp=datetime(2026,12,28,13,tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory()as td:
            z=Path(td).resolve()
            s=z/'Desk';s.mkdir()
            (z/'Reader').mkdir();(z/'meter/stage6').mkdir(parents=True)
            h=b'<script type="application/json" id="data">{"accepted":true}</script>'
            for p in (z/'Reader',z/'meter/stage6'):
                (p/'Reader.html').write_bytes(h);(p/'Evidence.zip').write_bytes(b'example')
            with patch('night_sources.AR',z):
                check={DOC['reader']:sha256(h).hexdigest()}
                self.assertTrue(evidence(s,'reader',check,stamp)['accepted'])
                self.assertRaises(ValueError,evidence,s,'reader',check,0)
                self.assertRaises(ValueError,evidence,s,'reader',{DOC['reader']:'0'*64},stamp)
                (z/'Reader/Evidence.zip').write_bytes(b'edited')
                self.assertRaises(ValueError,evidence,s,'reader',check,stamp)
    def test_counts_are_valid(self):
        t,c=fixture(3)
        c['blocks'][1]['cleared']=2001
        self.assertRaises(ValueError,for_wallet,c)
        t['reader']['rows'][-1]['extra']['whole']['table']['fresh'][6]=123456
        self.assertRaises(ValueError,for_reader,t['reader'])
        t['price']['charges']['later']['normal']['positive']=-2
        self.assertRaises(ValueError,for_quotes,t['price'])
        t['shared']['initial']=10
        self.assertRaises(ValueError,for_shared,t['shared'])
    def test_invalid_and_tiny(self):
        self.assertRaises(ValueError,n,True)
        self.assertRaises(ValueError,ratio,2,1)
        self.assertEqual(signed(Decimal('0.00011')),'+0.00011¢')
        self.assertEqual(signed(Decimal('0.00000')),'0¢')
        self.assertEqual(signed(Decimal('-0.000001')),'Under 0.00001¢ loss')
        self.assertRaises(ValueError,signed,Decimal('NaN'))
        self.assertRaises(ValueError,payload,b'<script type="application/json" id="data">{}</script>'*2,'data')
if __name__=='__main__':
    if sys.argv[1:]==['layout']:
        for k in (0,1,2,3,4,5):sample(k)
    else:unittest.main()
