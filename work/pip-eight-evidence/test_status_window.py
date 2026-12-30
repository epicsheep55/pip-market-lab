"""Range and completeness tests with invented scanner events only."""
import unittest
import native as n
import report_data
import restart_window as w

def sample():
    t=w.START+10.
    previous=dict(at=t-1,run_id='first',cycle=50,pid=1,guardian_id=2,
                  online=12,voted=12,restarts=0,state='running')
    return dict(
        worker_errors=[dict(at=t,run_id='first',error='ExceptionGroup',causes=['OSError'],
                            io=[dict(errno=22,winerror=1450)])],
        progress=[previous,dict(previous,at=t+2,state='restarting',restarts=1),
                  dict(previous,at=t+20,run_id='second',cycle=51,restarts=1)],
        voter_events=[dict(at=t+5+i/10,event='spawn',agent=i,run_id='second') for i in range(12)],
        execution=[dict(at=t+delay,pending=False,armed=delay==111,message='unused') for delay in (.2,90,111)])

class Timeline(unittest.TestCase):
    def test_elapsed_times_are_separate(self):
        r=w.summarize(sample())
        self.assertEqual((r['spawned'],r['voted'],r['disarmed'],r['reconnected']),(6.1,20.,.2,111.))
        self.assertFalse(set(r)&{'pid','run_id','guardian_id','message','agent'})

    def test_reject_incomplete_or_unrelated_activity(self):
        for file,key,value in [('worker_errors','causes',['OtherError']),('voter_events','agent',3),
                               ('execution','pending',True),('execution','message','Submitted. xx'),
                               ('execution','armed',True),('progress','guardian_id',8)]:
            with self.subTest(key=key):
                x=sample()
                x[file][0][key]=value
                with self.assertRaises(ValueError):
                    w.summarize(x)

    def test_closed_with_gaps(self):
        end=n.stamp('2026-12-26T13:05')
        def snapshot(at=end, keys=(), pool=True, closed=True):
            return report_data.coverage({'closed':closed},range(8),{'last':1} if pool else {},
                                        [dict(key=k) for k in keys],at)
        self.assertEqual(snapshot(at=end-1)['label'],'Interim snapshot')
        self.assertFalse(snapshot(closed=False)['closed'])
        self.assertTrue(snapshot(keys=['pool1'])['complete'])
        self.assertFalse(snapshot(keys=['pair2','pool1'])['complete'])
        self.assertEqual(snapshot(keys=['pool1','sol1','slip3'])['exact_missed'],2)
        self.assertEqual(snapshot(pool=False)['label'],'Closed with gaps')
