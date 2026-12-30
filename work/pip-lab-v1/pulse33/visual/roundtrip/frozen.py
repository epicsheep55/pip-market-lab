"""Verify the retained first draft's receipts, including the original control disproof."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
ROUTES={'overview','prices','news','simulations','teams'}
SOURCES={'routes':'20261230-172834-operator-uk_1y1rx',
         'history':'20261230-173152-control-history-eec861ee-11do3l1l',
         'active':'20261230-173302-active-controls-eec861ee-s__jv1ws'}
def load(file):return run_path(str(HERE/file))
def digest(raw):return sha256(raw).hexdigest()
def run():
    assert __debug__
    original=(HERE/'eec861ee/Pulse.html').read_bytes()
    expected=digest(original)
    gate=load('critic/observed.py')['run'](original,True)
    source=load('precision/first_check.py')['run']()
    tests={}
    for name,path in SOURCES.items():
        folder=HERE/'runs'/path
        raw=(folder/'Receipt.json').read_bytes()
        receipt=json.loads(raw)
        assert receipt['hashes']['Pulse.html']==expected
        assert receipt['status']==('failed' if name=='history' else 'passed')
        assert [t['width'] for t in receipt['tests']]==[390,1366]
        counts=[]
        for t in receipt['tests']:
            assert t['external_requests']==t['console_errors']==0
            for label,value in t['captures'].items():
                assert digest((folder/label).read_bytes())==value
            if name=='routes':
                assert t['back']==t['forward']==4 and t['returned']
                assert all(t['routes'][tag]['current']for tag in ROUTES)
                views=json.loads((folder/f"Visible-{t['width']}.json").read_bytes())
                assert set(views)==ROUTES
                for k,v in views.items():assert digest(v.encode())==t['routes'][k]['visible_text_sha256']
                assert len(t['captures'])==5
                counts.append({'width':t['width'],'routes':5,'geometry_widths':len(receipt['widths'])})
            elif name=='active':
                assert not t['failures'] and len(t['models'])==30 and t['months']==2052
                pages=sum(v['pages'] for p in ('tw','nw')for v in t[p].values())
                assert pages==310 and all(len(a)==6 for a in t['simulations'])
                assert t['simulations'][1][1]['metrics'][2]=='−$127,856.57'
                counts.append({'width':t['width'],'selectable_models':30,'monthly_labels':2052,'table_pages':310})
            else:
                assert len(t['failures'])==10 and len(t['cases'])==6
                for key,case in t['cases'].items():
                    assert case['before']['controls_match_display'] and case['reload']['controls_match_display']
                    for action in ('back','second-back'):
                        assert case[action]['controls_match_display']==(key=='large')
                chart=t['cases']['pair']
                assert chart['before']['last']=='$10.05' and chart['back']['last']=='$17.08'
                for control in ('size','start','fees','rule','month'):
                    assert chart['before'][control]==chart['back'][control]
                counts.append({'width':t['width'],'back_mismatches':10,'back_checks':12,'reload_mismatches':0})
        tests[name]={'receipt_sha256':digest(raw),'tests':counts,'folder':path}
    return {'verdict':'hold frozen draft','candidate':expected,'ui':tests,'sources':source,'critic':gate}

if __name__=='__main__':
    print(json.dumps(run(),indent=2))
