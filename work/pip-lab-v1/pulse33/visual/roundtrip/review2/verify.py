"""Check the pinned second report and independent inspection proof, no new browser."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
EXPECTED='6982ecd62e4821b1db129004b6381bede07b5f3dbc5e85e4c9b90eb5130f0d44'
RUNS={
  'history':'20261230-174535-control-history-6982ecd6-_ol_6qoc',
  'navigation':'20261230-174550-operator-dqj1jrlv',
  'models':'20261230-174603-active-controls-6982ecd6-k_ltkhyo',
  'details':'20261230-174802-disclosures-6982ecd6-cc8ar1qz',
  'combined':'20261230-174923-mixed-6982ecd6-srm8fz36',
}

def digest(raw):return sha256(raw).hexdigest()

def check():
    assert __debug__
    page=(HERE/'Pulse.html').read_bytes()
    assert digest(page)==EXPECTED
    critic=run_path(str(HERE.parent/'critic/review2/verify.py'))['run'](page)
    precision=run_path(str(HERE.parent/'precision/review2/verify.py'))['run']()
    receipts={}
    screenshots=0
    for name,folder in RUNS.items():
        path=HERE.parent/'runs'/folder
        raw=(path/'Receipt.json').read_bytes()
        r=json.loads(raw)
        assert r['hashes']['Pulse.html']==EXPECTED and r['status']=='passed'
        assert [t['width']for t in r['tests']]==[390,1366]
        receipts[name]={'folder':folder,'receipt_sha256':digest(raw)}
        for t in r['tests']:
            assert not t.get('failures') and t['external_requests']==t['console_errors']==0
            for label,value in t['captures'].items():
                assert digest((path/label).read_bytes())==value
                screenshots+=1
            if name=='history':
                assert len(t['cases'])==6
                for row in t['cases'].values():
                    assert set(row)=={'before','back','second-back','reload'}
                    assert all(v['controls_match_display']for v in row.values())
                pair=t['cases']['pair']
                assert pair['before']==pair['back']==pair['second-back'] and pair['back']['last']=='$10.05'
                large=t['cases']['large']
                assert large['before']['size']=='40000' and large['before']['month']==86
                assert large['back']['size']=='8' and large['back']['month']==large['back']['max']==78
            elif name=='navigation':
                views=json.loads((path/f"Visible-{t['width']}.json").read_bytes())
                assert len(r['widths'])==14 and t['back']==t['forward']==4 and t['returned']
                assert len(views)==5 and set(views)==set(t['routes'])
                for k,v in views.items():
                    assert digest(v.encode())==t['routes'][k]['visible_text_sha256']
                    assert t['routes'][k]['current']
                assert '9 matched' in views['overview'] and '9 / 9 matched' in views['teams']
                assert '53.27 milliseconds' in views['teams']
                assert all(term in views['prices'] for term in ('17:38 UTC','17:34 UTC','17:40 UTC',
                  '$340.06','$340.41','$341.43','Later price pending','second closing session is pending'))
                assert '8 records · Fiscal.ai' in views['news'] and 'PAST 7 DAYS' in views['news']
                assert 'Rounding in the source balances' in views['simulations']
            elif name=='models':
                assert len(t['models'])==30 and t['months']==2052
                assert sum(v['pages']for p in ('tw','nw')for v in t[p].values())==310
                assert len(t['simulations'])==2 and all(len(s)==6 for s in t['simulations'])
            elif name=='details':
                assert len(t['tables'])==8 and len(t['movers'])==10
                scrollable=[x for x in t['tables'] if x['content']>x['width']]
                assert len(scrollable)==(6 if t['width']==390 else 0)
                assert all(x['tabbable'] and x['keyboard_scroll']for x in scrollable)
                assert 'Open Government Data License v1.0' in t['details']['credit']
                assert '11549' in t['details']['credit'] and 'https://data.gov.tw/en/license' in t['details']['credit']
                assert 'View all 21 quotes' in t['details']['quotes']
            else:
                assert len(t['visits'])==14
                assert t['fallback']['visible']=='8 matched' and t['fallback']['packet']==9
    assert screenshots==28
    return dict(sha256=EXPECTED,offline=True,orders=0,tests=receipts,images=screenshots,precision=precision,
        critic=critic,summary='Five routes and Back correction passed. Static fallback shows 8 instead of 9. See Review.md for wording and citation notes.')

if __name__=='__main__':
    print(json.dumps(check(),indent=2))
