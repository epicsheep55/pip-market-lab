"""Verify the fixed preview by default or exercise another local Review.html supplied explicitly."""
from argparse import ArgumentParser
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
ui=run_path(str(HERE/'check2.py'))
digest=ui['digest']
RECEIPT=HERE/'runs/20261230-181739-fa5cfac9-v_yg6aaz/Receipt.json'
HASH='50acd0dd96e86e23fcb938d028ee07d595bce0e46014280a15b25f05834e882a'

def fixed():
    assert __debug__
    raw=(HERE/'Preview.html').read_bytes()
    assert digest(raw)==ui['PREVIEW']
    assert digest(RECEIPT.read_bytes())==HASH
    report=json.loads(RECEIPT.read_bytes())
    assert report['status']=='passed' and report['preview']and report['sha256']==digest(raw)
    assert report['links']==ui['Guard']().check(raw)
    assert report['widths']==list(ui['WIDTHS'])
    hist=ui['old_results']()
    paper=ui['PAPER']
    records=[json.loads((paper/name).read_bytes())for name in ('Entry.json','Exit.json')]
    a,b=[F(str(observation['quote_page']['quotes']['AAPL'][side]))for observation,side in zip(records,['ap','bp'])]
    assert a==F('340.06')and b==F('338.76')
    cents=(1+F(5,10000)-(b/a)*(1-F(5,10000)))*100
    assert round(cents*10000)==4821
    text=raw.decode('utf8')
    for word in ('$340.06','$338.76','0.4821¢','1.3152¢','0.6854¢','80¢','$1 fractional minimum'):assert word in text
    origin=json.loads((paper/'history/Result.json').read_bytes())
    assert [round(F(v['full_net'])*1000000)for v in origin['comparisons'][:2]]==[13152,-6854]
    images=0
    for result in report['tests']:
        assert not result['issues']and result['console_errors']==result['network_requests']==0
        assert result['disclosures']==2 and result['navigation']==['overview','prices','simulations']
        for file,sha in result['screens'].items():
            assert digest((RECEIPT.parent/file).read_bytes())==sha
            images+=1
        assert set(result['radios'])==set(ui['LABELS'])
        for key,state in result['radios'].items():
            assert state['caption']==ui['LABELS'][key]and state['head']==ui['HEADS'][key]
            assert state['outline']=='solid'and state['focused']
            assert all(r[1:]==['No data']*3 for r in state['rows'])
            assert 'unknown' in state['summary']
        assert result['opening']['metrics']==['25 / 90','5','0 / 10','0 / 3']
        assert sum(item[0]=='✓'for r in result['opening']['rows']for item in r[1:])==hist['tickers']['passed_records']==25
    assert [t['width']for t in report['tests']]==[390,1366] and images==9
    return dict(status='preview checks passed',preview_sha256=digest(raw),receipt_sha256=HASH,
                browser_views=[390,1366],layout_widths=len(ui['WIDTHS']),images=images,prior_passes=25,
                prior_checks=90,planned_readings=6,new_readings=0,realized_results=None)

if __name__=='__main__':
    args=ArgumentParser()
    args.add_argument('--source',type=Path,help='Run an offline browser check on a local Review.html or its folder.')
    args.add_argument('--expected',help='Optional hash prefix for another candidate.')
    opts=args.parse_args()
    if opts.source is None:print(json.dumps(fixed(),indent=2))
    else:raise SystemExit(int(ui['run'](opts.source,opts.expected)['status']!='passed'))
