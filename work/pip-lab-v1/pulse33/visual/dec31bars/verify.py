"""Read-only replay of the signed 31 December roadmap QA. Use --rerun for new browser evidence."""
from argparse import ArgumentParser
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
check=run_path(str(HERE/'check.py'))
digest=check['digest']
PULSE=check['PULSE']
PAGE='3bde4e8860b817c6314833cfbd5cdc501e16984ea2e2af3281cf0d0d3da28071'
SAVED=HERE/'runs/20261230-221029-3bde4e88-xk5qzm69'
RECEIPT='2ec43542b8486ba6f27441143c9addb6b3ff4bd25e04cf036598f7b8adb47dff'
TW='32ec8bb41c69870cc82d30590b5dae13d15abe17027e1388f77a31954800ba5b'

def verify(folder,src,pin):
    assert __debug__
    raw=(folder/'Receipt.json').read_bytes()
    if folder==SAVED:assert digest(raw)==RECEIPT
    q=json.loads(raw)
    assert digest(src.read_bytes())==q['sha256']==pin and q['status']=='passed'
    doc,model=check['baseline'](src.read_bytes(),pin)
    assert json.loads(json.dumps(doc))==q['candidate']
    assert len(doc['links'])==64
    assert len(q['widths'])==30 and [t['width']for t in q['tests']]==[390,1366]
    tw=(PULSE/'validation/portfolio/Result.json').read_bytes()
    assert digest(tw)==TW
    taiwan=json.loads(tw)
    assert taiwan['status']=='pending' and taiwan['target_day']=='2026-12-31'
    assert len(taiwan['picks'])==10 and all(x['mark_change_pct']is None for x in taiwan['picks'])
    assert taiwan['orders']==taiwan['verified_pairs']==0
    pre=json.loads((PULSE/'operator/yearend/Preflight.json').read_bytes())
    assert pre['tests']==len(set(pre['checks']))==75 and pre['orders']==pre['market_calls']==0 and pre['fictional_only']
    for file,sha in check['BASE']['FROZEN'].items():
        assert digest((check['BASE']['PUBLIC']/file).read_bytes())==sha
    total=0
    for t in q['tests']:
        assert t['external_requests']==t['console_errors']==0
        assert t['navigation']==[model['steps'][i]['title']for i in (1,2,3,4,5,0)]
        assert t['links']==['StockLab.html','StockLab.html#intraday','MarketClose.html']
        assert len(set(t['legacy']))==11 and set(t['panels'])==set(check['DETAILS'])
        assert 'fictional data' in t['fine']and '25% covers the first checklist only' in t['fine']
        assert 'No trades counted.'in t['head']and '+$288.55'in t['head']
        study=t['panels']['dec31-study']
        assert all(x in study for x in ('10:00','17:00','22:00','Waiting for prices','No order has been placed'))
        assert 'December 30 stock checks' in t['panels']['stock-progress']
        labels=t['readout']['tracks']
        assert len(labels)==20
        for group,items in check['EXPECTED'].items():
            rows=[v for v in labels if v[9]==group]
            assert len(rows)==len(items)
            for name,n,d in items:
                row,=[v for v in rows if v[0]==name]
                assert row[:7]==[name,f'{n} of {d}',0,n,d,name,f'{n} / {d}']
                assert abs((row[7][2]-row[7][0])*n/d-(row[8][2]-row[8][0]))<.5
        for image,sha in t['images'].items():
            assert digest((folder/image).read_bytes())==sha
            total+=1
    assert total==8
    return dict(status='passed',page=pin,receipt=folder.relative_to(HERE).as_posix()+'/Receipt.json',
                receipt_sha256=digest(raw),widths=30,profiles=[390,1366],images=total,bars=20,details=16,
                primary_disclosures=5,steps=6,destinations=64,fictional_checks=75,orders=0,
                tw_selection=TW,us_preflight=check['PREFLIGHT'],us_plan=check['PLAN'])

if __name__=='__main__':
    cli=ArgumentParser()
    cli.add_argument('--source',type=Path,default=check['ORIGIN'])
    cli.add_argument('--expected',default=PAGE)
    cli.add_argument('--rerun',action='store_true')
    args=cli.parse_args()
    src=args.source.resolve(strict=True)
    if src.is_dir():src=src/'Roadmap.html'
    out=check['run'](src,args.expected)if args.rerun else SAVED
    proof=verify(out,src,args.expected)
    if args.rerun:(out/'Verified.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf8')
    print(json.dumps(proof,indent=2))
