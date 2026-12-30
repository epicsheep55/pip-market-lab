import unittest
from publish import sample,augment,chainproof
from verify import extended,dump,read,prove
class Test(unittest.TestCase):
    def setUp(self):
        self.d=augment(sample(),True)
        self.data=read(self.d['fields-6.json'])
    def reject(self):
        self.d['fields-6.json']=dump(self.data)
        with self.assertRaises(ValueError):extended(self.d)
    def test_complete_clock(self):
        k=augment({k:v for k,v in sample().items()if k not in ('after-3.json','after-6.json')},True)
        u=read(k['fields-1.json'])
        for n in range(5):
            u['whole']['bins']=[n,50-n,50,50]
            k['fields-1.json']=dump(u)
            with self.assertRaises(ValueError):extended(k)
    def test_prefix(self):
        f=chainproof(self.d,True)
        self.assertEqual([r['matched']for r in prove(f)['rows']],[0,1,2])
        last=read(f['identical-6.json'])
        last['windows']['1']['fingerprint']='0'*64
        f['identical-6.json']=dump(last)
        with self.assertRaises(ValueError):prove(f)
    def test_identity_count(self):
        f=chainproof(self.d,True)
        last=read(f['identical-6.json'])
        last['windows']['6']['n']+=1
        f['identical-6.json']=dump(last)
        with self.assertRaises(ValueError):prove(f)
    def test_observation_changed(self):
        f=chainproof(self.d,True)
        f['fields-6.json']+=b' '
        with self.assertRaises(ValueError):prove(f)
    def test_valid(self):
        r=extended(self.d)['rows']
        self.assertEqual([sum(x['extra']['pool']['bins'])for x in r],[0,3,6])
    def test_unseen(self):
        self.d.pop('fields-3.json')
        self.reject()
    def test_bad_prior(self):
        self.data['prior']={}
        self.reject()
    def test_altered_measurement(self):
        self.d['after-6.json']+=b' '
        self.reject()
    def test_source_changed(self):
        self.d['field_set.py']+=b' '
        self.reject()
    def test_clock_changed(self):
        x=self.data['whole']['table']
        x['fresh'][5]+=1;x['late'][6]-=1
        self.reject()
    def test_impossible_residual(self):
        self.data['whole']['gaps'][4]-=1;self.data['whole']['gaps'][5]+=1
        self.reject()
    def test_excess_field_loss(self):
        self.data['pool']['gaps'][5]+=1
        self.reject()
    def test_field_boolean(self):
        self.data['pool']['gaps'][0]=True
        self.reject()
    def test_bucket_total(self):
        self.data['pool']['bins'][0]+=1
        self.reject()
    def test_bucket_rollover(self):
        self.data['pool']['bins'][0]+=1;self.data['pool']['bins'][4]-=1
        self.reject()
    def test_no_joint_approval(self):
        self.data['pool']['together']=1
        self.reject()
    def test_no_standalone_chart(self):
        self.data['whole']['with_chart']=1
        self.reject()
    def test_no_side_data(self):
        self.data['whole']['token']='extra'
        self.reject()
    def test_empty_bucket_works(self):
        k=augment({k:v for k,v in sample().items()if k not in ('after-3.json','after-6.json')},True)
        self.assertEqual(extended(k)['rows'][0]['state'],'unseen')
if __name__=='__main__':unittest.main()
