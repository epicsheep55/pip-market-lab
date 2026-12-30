import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import morning as m

AT=m.START+15.


def point(**values):
    return dict(dict(t=AT,cycle=1,id='abc',stage='market',yes=10,approved=True,
                     symbol='EX',holder='',required=[],veto=False),**values)


class Morning(unittest.TestCase):
    def test_required_no_blocks_even_when_other_votes_pass(self):
        r=point(approved=False,required=['Holder stability'])
        s=m.summary([r],[],AT+40)
        self.assertEqual((s['wallet'],s['peak'],s['ten'],s['approved'],s['veto'],s['required']),(1,10,1,0,0,1))
        self.assertIn('Required NO',s['cases'][0]['status'])

    def test_account_size_and_watch_rows_separated(self):
        s=m.summary([point(stage='watch'),point(id='b',stage='fault'),point(id='c')],[],AT+40)
        self.assertEqual((s['total'],s['watch'],s['failed'],s['ten'],s['submitted']),(3,1,1,1,0))
        self.assertEqual(s['cases'][0]['status'],'No matching notice')
        self.assertEqual(s['start'],'03:31:35')

    def test_counts_and_attribution_are_separate(self):
        end=AT+50
        events=[[AT+2,'submission'],[AT+4,'confirmation']]
        result=m.summary([point(),point(id='b')],events,end)
        self.assertEqual((result['submitted'],result['confirmed']),(1,1))
        self.assertTrue(all(r['status']=='Multiple possible matches' for r in result['cases']))
        self.assertEqual(m.summary([point()],events,end)['cases'][0]['status'],'Order submitted')
        self.assertEqual(m.status(point(),[AT],[],AT+29),'Awaiting notice')
        self.assertEqual(m.status(point(),[AT],[[AT+31,'sale']],AT+40),'No matching notice')
        self.assertEqual(m.status(point(),[AT],[[AT+8,'sale']],AT+40),'Resale impact above 1%')

    def test_no_vote_duplication_or_out_of_range_events(self):
        for data,events in (([point(),point()],[]),([point(t=AT+45)],[]),([],[ [AT-120.,'closed'] ])):
            with self.assertRaises(ValueError):m.summary(data,events,AT+35.)

    def test_unknown_text_cannot_be_stored(self):
        with TemporaryDirectory() as directory:
            dest=Path(directory).resolve()
            events=[dict(at=AT,message=message) for message in (
                'private','Finalized swap recorded. Refreshing balances.','Session closed. private',
                'Buy blocked. Exit quote failed. Estimated impact above 1%.','session signature',
                'Submitted. New orders paused until final confirmation.')]
            text=''.join(json.dumps(x)+'\n' for x in events)
            (dest/'execution.jsonl').write_text(text+'{"message":"private',encoding='utf8')
            self.assertEqual(m.notices(dest,m.START,AT+25),[[AT,'confirmation'],[AT,'closed'],[AT,'sale'],[AT,'submission']])
            self.assertEqual(m.notices(dest,AT+1,AT+25),[])

    def test_allowlisted_concentration(self):
        x='14 checks. Top ten +0.66 points, largest +0.00. Maximum increases 0.50 and 0.25 points.'
        self.assertEqual(m.holder_note(x),'Top ten +0.66 points, limit +0.50')
        self.assertEqual(m.holder_note(x+' private'),'')
        self.assertIn('Largest',m.holder_note(x.replace('+0.66','+0.50').replace('+0.00','+0.27')))
        self.assertEqual(m.holder_note(None),'')

    def test_reset_and_unsupported_keys(self):
        self.assertEqual(m.summary([],[],AT)['peak'],None)
        for j in (0,13,True,-1):
            with self.assertRaises(ValueError):m.name(j)
