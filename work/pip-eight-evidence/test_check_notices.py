import unittest
import check_notices as q
class Cases(unittest.TestCase):
    def test_no_other_log(self):
        first=q.a.count([10,45],[(11,'buy')],90)
        z=q.link([10,45],[(11,'buy')],[],90)
        self.assertEqual({k:z[k]for k in first},first)
    def test_unfinished(self):
        z=q.link([10,45,93],[(17,'sale')],[(48,'incomplete')],100)
        self.assertEqual([z[k]for k in ('sale','incomplete','waiting')],[1,1,1])
    def test_new_exit_and_preparation_messages(self):
        self.assertEqual(q.status_type('Buy blocked. Exit quote failed. Estimated impact above 1%.'),'sale')
        self.assertEqual(q.status_type('Buy blocked. Exit quote outside the 3% limit for the market quote.'),'market')
        self.assertEqual(q.status_type('Buy skipped. The unsigned trial swap failed.'),'skipped')
        self.assertEqual(q.status_type('Buy skipped. The SOL balance changed.'),'skipped')
        for msg in (None,42,{},'Buy skipped.','Buy skipped. '+('x'*200)+'.','Buy skipped. Hi\\n.'):
            self.assertIsNone(q.status_type(msg))
    def test_overlap(self):
        self.assertEqual(q.link([10,12],[],[(14,'incomplete')],100)['unclear'],2)
        self.assertEqual(q.link([10],[(12,'market')],[(14,'incomplete')],100)['unclear'],1)

