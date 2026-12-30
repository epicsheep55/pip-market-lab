"""Only unit fixtures. No complete width scoring."""
import sys,unittest,math,itertools,random,pathlib,collections
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import economics as e
class Checks(unittest.TestCase):
    def test_repeats(self):
        self.assertEqual(e.unique_count(10000,10),1000)
        self.assertEqual(e.unique_count(1,10),1)
        self.assertEqual(e.unique_count(81,10),9)
        for pair in ((0,1),(10,0),(True,1),(1.5,2)):
            with self.assertRaises(ValueError):e.unique_count(*pair)
    def test_charts(self):
        a=[('A',False,65,30),('B',True,65,78),('C',False,35,54)]
        ar=e.literal(a,(50,50),40)
        self.assertEqual(ar,(3,'A','B',20,-120,72))
        self.assertEqual(ar,e.literal([r for r in a for _ in range(10)],(50,50),40))
        self.assertEqual(e.literal(a[::-1],(50,50),40)[1],'B')
        with self.assertRaises(ValueError):e.literal(a+[('A',True,65,30)],(50,50),40)
    def test_no_trade(self):
        self.assertIsNone(e.literal([('A',False,65,30)],(50,50),100)[2])
    def test_values(self):
        self.assertEqual(e.payoff(60,50,40),0)
        self.assertEqual(e.payoff(75,50,100),0)
        self.assertEqual(e.payoff(60,51,40),1)
        self.assertEqual(e.payoff(75,49,100),-1)
        self.assertAlmostEqual(e.mean_win(.70,40),40)
        self.assertAlmostEqual(e.mean_win(.70,100),-20)
        self.assertAlmostEqual(e.sign_gate(60,40),(1-e.FAIR[50])/2)
    def test_visible_cut(self):
        for n in (1,4,37,571,10000):
            k=e.visible_cutoff(n)
            bits=[math.comb(100,t)for t in range(101)]
            self.assertLessEqual(20*n*sum(bits[k:]),2**100)
            self.assertGreater(20*n*sum(bits[k-1:]),2**100)
    def test_exact_max(self):
        # Toy tags and integer win counts, 4 outcomes with a tie for the
        # middle score. Exhaust every array and test first-in-list ties.
        states=((False,30,30),(False,60,40),(True,60,70),(True,90,75))
        hist=collections.Counter()
        tags=collections.Counter()
        for pick in itertools.product(states,repeat=4):
            rows=[(i,*obs)for i,obs in enumerate(pick)]
            n,ix,tag,seen,kept,leaked=e.literal(rows,(50,50),40)
            self.assertEqual(n,4)
            i=max(range(4),key=lambda j:pick[j][1])
            self.assertEqual(i,ix)
            self.assertEqual(kept,e.payoff(pick[i][2],50,40))
            self.assertLessEqual(kept,leaked)
            hist[pick[i][1]]+=1
            if pick[ix][0]:tags[pick[i][1]]+=1
        for k,v in zip((30,60,90),e.maximum((.25,.5,.25),4)):
            self.assertAlmostEqual(hist[k]/256,v)
        self.assertEqual(tags[60]*2,hist[60])
        self.assertEqual(tags[90],hist[90])
        self.assertEqual(tags[30],0)
    def test_sampler_ties(self):
        rng=random.Random(112)
        self.assertEqual(e.choose_count(9,0,0,rng),9)
        self.assertEqual(e.choose_count(1,1,67,rng),1)
        for k in (50,75):
            n=5
            p=e.FAIR[k]/e.CDFS[0][k]
            ref=n*p/-math.expm1(n*math.log1p(-p))
            sims=[e.choose_count(n,0,k,rng)for i in range(10000)]
            self.assertTrue(all(1<=x<=n for x in sims))
            self.assertAlmostEqual(ref,sum(sims)/len(sims),delta=.04)
        self.assertFalse(e.sample_winner(10,0,1,rng)[1])
        self.assertTrue(e.sample_winner(10,10,1,rng)[1])
        self.assertAlmostEqual(sum(e.sample_winner(8,4,0,rng)[1]for _ in range(10000))/10000,.5,delta=.02)
if __name__=='__main__':unittest.main()
