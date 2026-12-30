import json,unittest
import service_notes as s


class Service(unittest.TestCase):
    def test_only_fixed_descriptions(self):
        name='Market provider refused this request'
        b=b''.join((json.dumps(dict(message=x,at=2))+'\n').encode()for x in
                   (name,name+'.',{},False,'Market strategy enabled. Monitoring positions and 12 votes.',name+' 429'))
        self.assertEqual(s.select(b+b'{',1,3),[[2,'service']])
        self.assertEqual(s.select(b,0,2),[])

    def test_disjoint(self):
        catalog=s.catalog()
        self.assertTrue(set(catalog.values())<=set(s.LABELS))
        self.assertFalse(set(catalog)&set(s.pool.STATUS))
        self.assertFalse(set(catalog)&set(s.timing.CODES))
        self.assertFalse(any(s.initial.status_type(x)for x in catalog))

    def test_conflicts(self):
        for pts,known,events in (([10,11],[],[[12,'data']]),([10],[[11,'buy']],[[12,'data']]),
                                 ([10],[],[[11,'pool'],[12,'data']])):
            case=dict(status='No matching notice')
            s.associate(case,10,pts,known,events)
            self.assertEqual(case,dict(status='Multiple possible matches'))

    def test_single_match(self):
        x=dict(status='No matching notice')
        s.associate(x,5,[5],[],[[35,'service']])
        self.assertEqual(x,dict(status='Market provider refused a request',delay=30,service_note='service'))

    def test_keep_other_tags(self):
        x=dict(status='Different pool or older price',pool_note='pool_or_age')
        s.associate(x,5,[5],[],[[6,'pool_or_age'],[36,'data']])
        self.assertEqual(x['pool_note'],'pool_or_age')
