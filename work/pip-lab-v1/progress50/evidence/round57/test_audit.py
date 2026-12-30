"""Lead cross-screen tests. All alterations are in memory."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import unittest

D = Path(__file__).resolve().parent
M = runpy.run_path(str(D/'audit.py'))
R,S = [(D/'archive'/(n+'.txt')).read_bytes().decode() for n in ('Roadmap','ScanReview')]

class Binding(unittest.TestCase):
    def test_receipt(self):
        ok=M['proof'](R,S)['result']
        self.assertEqual((ok['unique_targets'],ok['pinned_targets']),(34,32))
        self.assertEqual(ok['steps'][-1],None)
        self.assertEqual(ok['progress_pct'],[25,0,0,0,0,None])

    def test_rewritten_markup_and_link(self):
        for attacked in (R.replace('No rule qualifies yet','Accepted'), R.replace('Growth.html','Other.html')):
            with self.assertRaises(ValueError):
                M['proof'](attacked,S)
        with self.assertRaises(ValueError):
            M['proof'](R,S.replace('Roadmap.html','Other.html'))

    def test_duplicate_destination_key(self):
        with self.assertRaises(ValueError):
            M['js']('const packet={"a":2,"a":1};','packet')

    def test_disallow_extra_credit(self):
        read=lambda k: json.loads(M['read'](M['LAB']+k,M['manifest']()[M['LAB']+k]))
        args=[M['js'](R,'model')[0],M['js'](S,'packet')[0],
              read('steps/Next.json'), read('evidence/round43/Progress.json'),
              read('evidence/round52/Result.json'), read('steps/grouping/Agreement.json'),
              read('ops/Fourteenth.json')]
        M['milestones'](*args)
        for j,path,value in [(0,('steps',0,'gone'),2),(0,('steps',1,'todo',2,0),'done'),
                             (0,('steps',3,'gone'),96),(0,('steps',5,'n'),1),
                             (1,('example','fictional'),False),(1,('observed','fictional'),True),
                             (3,('diagnostic_only',),False),(5,('qualification','first'),0),
                             (5,('qualification','verified_trades'),100),(6,('live_authority',),True),
                             (6,('step_credit',),1)]:
            sample=deepcopy(args)
            node=sample[j]
            for part in path[:-1]:
                node=node[part]
            node[path[-1]]=value
            with self.subTest(j=j,path=path),self.assertRaises((ValueError,KeyError)):
                M['milestones'](*sample)

if __name__=='__main__':
    unittest.main()
