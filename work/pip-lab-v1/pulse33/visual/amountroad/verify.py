"""Compare the signed browser record with the original amount and monthly evidence."""
from argparse import ArgumentParser
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path
import json,re

HERE=Path(__file__).resolve().parent
lab=HERE.parents[2]
qa=run_path(str(HERE/'check.py'))
stock=run_path(str(HERE.parent/'stocklab/amounts.py'))
digest=qa['digest']
SAVED=HERE/'runs/20261230-212724-456f887d-454yronv'
RECEIPT='891b908ca80c2b7074cab3c4bc6b62fa3269837935e6e1b5ccceb79467ecd62d'
EVIDENCE={
 'progress50/execution/round31/Review.md':'ec78471946876d6d975d6bb2ac722b5656f4db2b6b6af0cc2e107ff5fa640849',
 'progress50/evidence/round59/Review.md':'43374ca59eb46b31a8c56d58e9bbcf05fb6ebc55fc6a1b9015b765095d8518e1',
 'pulse33/operator/later/Sizes.json':'b2c2a40eb44fff189baa19e949d28d94810978aca2c00d30da71228504d2875d',
 'pulse33/operator/later/Agreement.json':'4390768da9b0ae1941ce54eb00e546b6e5fe8ba7b66d910c063faac02bdbf03e',
 'pulse33/operator/later/MarketStep.md':'f007019bee5a6ca5cd4d7347a39405548ce946bba25f0bc03f5c44584e5b3bc3'}

def inputs():
    for name,pin in EVIDENCE.items():
        data=(lab/name).read_bytes()
        assert digest(data)==pin,name
        yield json.loads(data) if name.endswith('.json')else data.decode('utf8')

def verify(folder,source,digest_expected):
    assert __debug__
    raw=(folder/'Receipt.json').read_bytes()
    if folder==SAVED:assert digest(raw)==RECEIPT
    s=json.loads(raw)
    assert s['candidate']['sha256']==digest_expected==digest(source.read_bytes())
    assert s['status']=='passed'and s['widths']==qa['WIDTHS']
    assert [v['width']for v in s['tests']]==[390,1366]
    assert s['siblings']==qa['FROZEN']
    for file,h in s['siblings'].items():assert digest((qa['PUBLIC']/file).read_bytes())==h
    assert len(s['candidate']['links'])==61
    prior,criteria,sizing,agreement,note=inputs()
    assert '| Balance, $8 initial | $8 | 40 | 60 | 80 |' in prior
    assert '| Reference, fixed limits | $10 | 50 | 75 | 100 |'in prior
    assert 'Three automatic declines' in prior
    assert '0–90 seconds' in criteria and '50¢ buy' in criteria and '62¢ entry cap'in criteria and '47.5¢ before rent'in criteria
    assert '90 seconds' in note and '74 basis points' in note
    tiers=[(t['native_cents'],t['reference_cents'])for t in sizing['tiers']]
    assert tiers==[(8*rate//10,rate)for rate in (50,75,100)]
    assert sizing['controls']==45 and sizing['orders']==sizing['paper_sales']==sizing['gate_change']==0
    assert len(sizing['attempts'])==5 and all(not t['votes']['MACRO_CHIEF']and t['event']=='entry_refused' for t in sizing['attempts'])
    targets=stock['read']('dataset/later/Targets.json')
    records=stock['read']('costs/later/Independent.json')['accounts']
    assert set(records)==set(targets)and len(targets)==8
    assert all(set(a)=={'2026-08','2026-09','2026-10','2026-11'}for a in targets.values())
    choices=sum(map(len,targets.values()))
    checks=sum(len(c['months'])for p in records.values()for c in p.values())
    assert choices==agreement['verified_monthly_targets']==32 and checks==agreement['month_results']==64
    assert agreement['orders']==agreement['qualifying_paper_trades']==0
    standard,stress=[records['defensive'][fee]for fee in ('5','20')]
    for fee in ('5','20'):
        assert max(records,key=lambda k:D(records[k][fee]['gain']))=='defensive'
    vals=[D(m['gain'])for m in standard['months']]
    goal=sum(change>=4000 for change in vals)
    assert goal==0 and len(vals)==4 and vals.index(max(vals))==2
    change=sum(vals)
    higher=sum(D(m['gain'])for m in stress['months'])
    omitted=sum(v for i,v in enumerate(vals)if i!=2)
    assert omitted<0 and change>higher>0
    assert [tuple(z[1:])for z in qa['COUNTS'][4:7]]==[(choices,choices),(checks,checks),(goal,len(vals))]
    money=stock['money']
    images=0
    for t in s['tests']:
        assert len(t['navigation'])==6 and len(set(t['navigation']))==6
        assert t['links']==['StockLab.html','StockLab.html#intraday','MarketClose.html']
        assert t['external_requests']==t['console_errors']==0
        assert not t['readout']['bad']and len(t['readout']['tracks'])==15
        for track,(title,n,d)in zip(t['readout']['tracks'],qa['COUNTS'],strict=True):
            assert track[:7]==[title,f'{n} of {d}',0,n,d,title,f'{n} / {d}']
        a=' '.join(t['amounts'].split())
        for phrase in ('Next point · 2 of 4','first fresh PumpSwap pool','Migration, Rug Guard and Macro Chief',
                       '40¢, 60¢ or 80¢','50¢ quote comes from a separate $10 reference','Three voters automatically decline',
                       'Then 3 of 4','50¢ buy','exact minimum amount','For 4 of 4','62¢ spending limit','47.5¢ after fees before rent'):
            assert phrase in a,phrase
        l=' '.join(t['later'].split())
        for phrase in ('Best average +'+money(change/4)+' per month','32 / 32','64 / 64','0 / 4',
              'gained '+money(change)+' after costs and '+money(higher)+' under higher costs',
              'Without October, the other three changes added up to a '+money(abs(omitted))+' loss',
              'No withdrawals or orders occurred'):
            assert phrase in l,phrase
        for filename,h in t['images'].items():
            assert digest((folder/filename).read_bytes())==h
            images+=1
    return dict(status='passed',sha256=digest_expected,receipt=folder.relative_to(HERE).as_posix()+'/Receipt.json',
     receipt_sha256=digest(raw),bars=15,steps=6,links=61,widths=len(s['widths']),images=images,
     choices=choices,monthly_results=checks,months_at_target=goal,standard=money(change),higher=money(higher),
     monthly_average=money(change/4),excluding_october=stock['net'](omitted),tier_pairs_cents=tiers,orders=0)

if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('--source',type=Path,default=qa['ORIGIN'])
    parser.add_argument('--expected',default=qa['PIN'])
    parser.add_argument('--rerun',action='store_true')
    args=parser.parse_args()
    path=args.source.resolve(strict=True)
    if path.is_dir():path=path/'Roadmap.html'
    folder=qa['run'](path,args.expected)if args.rerun else SAVED
    result=verify(folder,path,args.expected)
    if args.rerun:(folder/'Verified.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result,indent=2))
