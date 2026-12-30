"""Read-only verification of the third candidate's saved results."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
SOURCES={'routes':'20261230-175045-operator-304r2_56','sensitivity':'20261230-175224-friction-8b9da8da-v41mhs55',
         'column':'20261230-175309-result-column-8b9da8da-fu1ni_un'}

def digest(blob):return sha256(blob).hexdigest()

def run():
    assert __debug__
    page=(HERE/'Pulse.html').read_bytes()
    dynamic=run_path(str(HERE/'friction2.py'))
    assert digest(page)==dynamic['ORIGINAL']
    prices=dynamic['references']()
    critic=run_path(str(HERE.parent/'critic/review3/verify.py'))
    precise=run_path(str(HERE.parent/'precision/review3/verify.py'))
    proof={'sha256':digest(page),'historical_rows':len(prices),'source':dynamic['SOURCE_HASH'],
       'offline':True,'orders':0,'static':critic['run'](page),'adverse':critic['challenge'](page),
       'arithmetic':precise['run'](),'receipts':{}}
    expect=[precise['expected'](i)for i in range(201)]
    screenshots=0
    for tag,folder in SOURCES.items():
        p=HERE.parent/'runs'/folder
        raw=(p/'Receipt.json').read_bytes()
        r=json.loads(raw)
        assert r['status']=='passed' and r['hashes']['Pulse.html']==proof['sha256']
        proof['receipts'][tag]={'folder':folder,'receipt_sha256':digest(raw)}
        assert [t['width'] for t in r['tests']]==[390,1366]
        for t in r['tests']:
            assert not t.get('failures') and t['external_requests']==t['console_errors']==0
            for image,sha in t['captures'].items():
                assert digest((p/image).read_bytes())==sha
                screenshots+=1
            if tag=='routes':
                visible=json.loads((p/f"Visible-{t['width']}.json").read_bytes())
                assert len(visible)==5 and all(t['routes'][k]['current']for k in visible)
                for k,v in visible.items():assert digest(v.encode())==t['routes'][k]['visible_text_sha256']
                assert '9 / 9 matched' in visible['teams'] and '9 matched' in visible['overview']
                assert 'IEX snapshot' in visible['prices'] and 'Earlier public tests' in visible['prices']
                assert 'entry check' in visible['news']
                assert len(r['widths'])==14 and t['back']==t['forward']==4
            elif tag=='sensitivity':
                assert len(t['cases'])==201 and len(t['keyboard'])==4
                for tick,(seen,x)in enumerate(zip(t['cases'],expect,strict=True)):
                    assert seen['best_day']=='2026-12-16'
                    assert seen['label']==x['fee'] and seen['positive']==x['positive']
                    assert seen['sum']==x['combined'] and seen['cut']==x['cut']
                assert len(t['tiny'])==6 and t['fallback'][0]=='9 matched'
                assert len(t['history'])==5
                for case in t['history']:
                    assert case['before']==case['back']==case['again']
                    assert case['reload']==t['cases'][50]
            else:
                assert len(t['viewports'])==3
                for item in t['viewports']:
                    assert item['width']==item['documentWidth']
                    assert item['tableContent']==item['tableWidth'] or item['right_arrow']
    proof['screenshots']=screenshots
    assert screenshots==22
    return proof

if __name__=='__main__':
    print(json.dumps(run(),indent=2,ensure_ascii=False))
