from test_pot import unittest, alert, data, protocol, TEAMS
from snapshot import project
class Source(unittest.TestCase):
    def setUp(self):
        self.p=protocol()
        self.now=self.p['split']+1180
        self.test=data([alert()])['a']
        self.z=dict(metrics=self.test['health'],teams=[dict(team=k) for k in (*TEAMS,'other','stable')],
                    events=[alert(-1),alert(),alert(10800,'ai'),alert(1200,'majors',11,None,None)])
    def check(self):
        return project(self.p,'a',self.z,self.now,'before')
    def test_subset(self):
        d=self.check()
        self.assertEqual(len(d['events']),2)
        self.assertEqual(d['events'][1]['state'],'missing')
        self.assertEqual(d['retrieved'],self.now)
        self.assertEqual(d['version'],'before')
    def test_refusals(self):
        for k,v in [('saved',False),('as_of',self.p['split']+1035),
                    ('started',self.now+5),('faults',-1),('as_of',self.now+1)]:
            self.z['metrics']=self.test['health']|{k:v}
            with self.assertRaises(ValueError):self.check()
    def test_wrong_team(self):
        self.z['teams'].pop()
        with self.assertRaises(ValueError):self.check()
    def test_later_clock(self):
        self.now+=130
        with self.assertRaises(ValueError):self.check()

if __name__=='__main__':unittest.main()
