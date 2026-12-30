"""Exercise the not-yet-observed aggregate layouts with invented counts in memory."""
from copy import deepcopy
import unittest
import check


def sample_group(empty):
    group={'starts':0 if empty else 4}
    for key in ('primary','secondary'):
        group[key]=dict(priced=0 if empty else 3,missing=0 if empty else 1)
        for name,cleared in [('standard',2),('stress',1)]:
            group[key][name]=dict(cleared=0,low=None,high=None) if empty else dict(
                cleared=cleared,low=cleared/4,high=(cleared+1)/4)
    return group


class Synthetic:
    """Imitate the source and displayed counts separately. No record files are accessed."""
    def __init__(self,n=2):
        self.timing=(5,n)
        self.checked={}
        self.report={}
        self.files={}
        self.data={'windows':[],'future':[]}
        periods=[[1798413000,1798414200]]+[[1798414200+5400*i,1798414200+5400*(i+1)] for i in range(4)]
        self.files['visits/Design.json']={'plan':{'intervals':periods}}
        times=[1798416000+7200*i for i in range(10)]
        self.files['edge/Design.json']={'design':{'starts':times}}
        for i,(a,b) in enumerate(periods):
            zero=dict(rows=0,negative={k:0 for k in check.ROLES},histogram=[0]*13,best=None,both_veto_yes=0,
                      actual_pattern=0,stored_approvals=0,history_consistent=0,cycles=0,pools=0,new_ceiling=0,
                      timing_ceiling=0,paired_intervals=0,three_prices=0,waiting_all=0,waiting={})
            summary=dict(start=a,end=b,all=zero,seven=zero,mandatory_except_holder=zero)
            name=f'visits/window-{i}.json'
            self.files[name]=dict(pin=check.DESIGN['visits/Design.json'],summary=deepcopy(summary))
            self.checked[check.PREFIX+name]='test-'+str(i)
            if i:
                summary['follow']=dict(starts=0,strict_chain=0,all_history=0,approval=0)
                self.files[f'return_path/block-{i}.json']=dict(period=i,pin=check.DESIGN['return_path/Code.json'],
                     source='test-'+str(i),out={'focus':deepcopy(summary['follow'])})
            self.data['windows'].append(summary)
        for i,t in enumerate(times[:n]):
            empty=i%2==1
            a=dict(start=t,end=t+7200,strong=sample_group(empty),other=sample_group(empty),
                   paired=dict(starts=0 if empty else 3))
            b={'paired':{}}
            for k in ('primary','secondary'):
                a['paired'][k]=dict(priced=0 if empty else 2)
                b['paired'][k]=dict(complete=0 if empty else 2,aligned=0 if empty else 1,won=0 if empty else 1)
            name=f'edge/block-{i}.json'
            self.files[name]=dict(pin=check.DESIGN['edge/Design.json'],block=i,summary=deepcopy(a))
            self.checked[check.PREFIX+name]='test-'+str(i)
            self.files[f'aligned/block-{i}.json']=dict(key=i,parent='test-'+str(i),
                    pin=check.DESIGN['aligned/Design.json'],counts=deepcopy(b))
            self.data['future'].append(dict(a=a,b=b,label=check.utc(t)+' – '+check.utc(t+7200,'%H:%M')))
        self.data['label']='Observations through '+check.utc(max(periods[-1][1],times[n-1]+7200))+' UTC'

    def obj(self,name,*args):
        return deepcopy(self.files[name])


class Future(unittest.TestCase):
    def test_partial_and_all(self):
        for n in (2,10):
            model=Synthetic(n)
            check.observations(model)
            self.assertEqual(len(model.report['price_blocks']),n)

    def test_empty_means_unknown(self):
        model=Synthetic()
        for v in (model.data['future'][1]['a'],model.files['edge/block-1.json']['summary']):
            v['other']['primary']['stress']['low']=0
        self.assertRaises(ValueError,check.observations,model)

    def test_misaligned_pair(self):
        model=Synthetic()
        for v in (model.data['future'][0]['b'],model.files['aligned/block-0.json']['counts']):
            v['paired']['secondary']['won']=2
        self.assertRaises(ValueError,check.observations,model)

    def test_missing_count(self):
        model=Synthetic()
        for v in (model.data['future'][0]['a'],model.files['edge/block-0.json']['summary']):
            v['strong']['primary']['missing']=0
        self.assertRaises(ValueError,check.observations,model)

    def test_wrong_measured_time(self):
        model=Synthetic(10)
        model.data['label']='Observations through 2026-12-28 05:30 UTC'
        self.assertRaises(ValueError,check.observations,model)

    def test_foreign_aggregation(self):
        model=Synthetic()
        model.files['aligned/block-0.json']['parent']='test-1'
        self.assertRaises(ValueError,check.observations,model)

    def test_return_chain(self):
        model=Synthetic()
        model.files['return_path/block-4.json']['out']['focus']['strict_chain']=1
        self.assertRaises(ValueError,check.observations,model)

    def test_absent_block(self):
        model=Synthetic()
        model.data['future'].pop()
        self.assertRaises(ValueError,check.observations,model)

if __name__=='__main__':
    unittest.main()

