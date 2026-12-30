"""Validate both saved browser runs and independently computed results for the stock lab."""
from argparse import ArgumentParser
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
ui=run_path(str(HERE/'browsercheck.py'))
collect=run_path(str(HERE/'collect.py'))['collect']
model=run_path(str(HERE/'amounts.py'))
read,digest,OP,PIN,NAMES,state,intraday=(model[k]for k in 'read digest OP PIN NAMES state intraday'.split())
SAVED=HERE/'runs/20261230-212359-b2d3dbae-uc1c3k35'
RECEIPT='a0da31240874bd94cbc0f831f5eafa7faf27d68cc4e97aa89f73930e67335475'

def verify(folder,source,sha):
    assert __debug__ and digest(source.read_bytes())==sha
    raw=(folder/'Receipt.json').read_bytes()
    if folder==SAVED:assert digest(raw)==RECEIPT
    d=json.loads(raw)
    assert d['sha256']==sha and d['test']=='collect' and d['status']=='passed'
    assert d['links']==ui['validate'](source.read_bytes())
    assert [t['width']for t in d['tests']]==[390,1366]
    cash=read('costs/later/Independent.json')
    accounts=cash['accounts'];targets=read('dataset/later/Targets.json')
    obs=read('routing/later/Observed.json')
    assert cash['orders']==cash['accepted_sales']==0 and cash['research_only'] and not cash['missing']
    assert set(NAMES)==set(accounts)==set(targets)
    assert cash['scored_sessions']==84 and cash['scored_accounts']==16
    for file,pin in cash['input_sha256'].items():assert digest((OP/file).read_bytes())==pin
    case_keys={(k,fee)for k in NAMES for fee in ('5','20')}
    images=0
    for t in d['tests']:
        assert len(t['states'])==16 and {(s['id'],s['cost'])for s in t['states']}==case_keys
        assert not t['issues'] and t['external_requests']==t['console_errors']==0
        assert all(x[1:]==['solid',True]for x in t['events'])
        a=t['a11y']
        assert a['label'] and a['radios']==['$1 + 0.05%','$1 + 0.20%'] and a['radioName']
        assert a['alt']=='img' and a['live']=='status' and a['rows']==list(NAMES.values())
        assert len(a['links'])==15 and all(a['links'])
        assert all(word in t['details'] for word in ('4,284','357 sessions','84 test sessions','Nothing was withdrawn'))
        intraday(t['intraday'],obs,read('operator/later/SkillOutput.txt'))
        for s in t['states']:state(s,accounts,targets)
        for name,pin in t['images'].items():
            assert digest((folder/name).read_bytes())==pin
            images+=1
    return dict(status='passed',html=sha,receipt=folder.relative_to(HERE).as_posix()+'/Receipt.json',receipt_sha256=digest(raw),
                reference_files=PIN,images=images,devices=[390,1366],states_each=16,months_each=64,
                spy_comparisons_each=16,drawn_series_each=32,summary_rows_each=128,simulation_counts=obs['simulated_10000'])

if __name__=='__main__':
    cli=ArgumentParser()
    cli.add_argument('--source',type=Path,default=OP/'first/StockLab.html')
    cli.add_argument('--expected',default=ui['FIRST'])
    cli.add_argument('--rerun',action='store_true',help='Exercise the supplied local candidate again before checking the numbers.')
    args=cli.parse_args()
    source=args.source.resolve()
    if source.is_dir():source=source/'StockLab.html'
    folder=ui['run'](source,args.expected,collect) if args.rerun else SAVED
    result=verify(folder,source,args.expected)
    if args.rerun:(folder/'Verified.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result,indent=2,default=float))
