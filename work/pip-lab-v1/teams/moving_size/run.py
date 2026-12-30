"""Freeze, fixed-history repricing, deterministic replay and typed comparison for PIP-205."""
import csv
import io
import json
from pathlib import Path
import sys
from datetime import datetime,UTC
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sources import HERE, META, check, digest, read, write, certify, flat_reference, encode, ENDPOINTS, MONTHS
from ledger import RATES, TRADE_COLUMNS, MONTH_COLUMNS, SUMMARY_COLUMNS, experiment, account, START
from examples import examples

FIXED={
    'Plan.md':'c6df4c76322712613dbe18a221c9b9a7cdec2860064f9b5265da724112937d1d',
    'Schema.md':'f015218a97f1b1bcad93be0af1129c146b7dfcaab8823a70d812da4bcdb1eb9f',
    'SourceCheck.json':'f46ed9d61bb889f1736f3d85ca474648768b4dd56ce6b6a648dbc7dac123e88a',
    'replay/Frozen.json':'5db307e4321bcd21d671d510f34219a4074b1c5c3a03d0c8cc1e2fc70ca798ad',
    'critic/Proof.json':'6ac62782786353ba2d53caa31577c4dd2c98b62659c93bc8f159cdeafdac0246',
    'critic/Critique.md':'110f0ed1caf379ad60142402ab2c2ec31e92c05b9f201117ecb23140f51d3010'}


def preflight():
    names=dict(FIXED)
    for p in ('Source-1.log','Synthetic-1.log','Synthetic-2.log','examples.py','sources.py','ledger.py','run.py',
              'critic/Links-Failure.txt','critic/Adverse.md','replay/Design.md'):
        names[p]=digest(read(HERE/p))
    for p,pin in names.items():
        read(HERE/p,pin)
    events,verification=certify()
    check(encode(verification)==read(HERE/'SourceCheck.json'))
    tests=examples()
    check(tests['checks']==39)
    return dict(files=names,source=META,synthetic=tests,python='3.12 -I -S -B'),events,verification


def table(cols,rows):
    out=io.StringIO(newline='')
    writer=csv.DictWriter(out,fieldnames=cols,lineterminator='\n')
    writer.writeheader()
    for r in rows:
        check(set(r)==set(cols),'nonuniform column set')
        writer.writerow(r)
    return out.getvalue().encode('ascii')


def reports(outcomes):
    monthly=[]
    statements=[]
    trades=[]
    for key,results in outcomes.items():
        case,rate=key.split('|')
        ident=dict(case=case,rate=rate)
        for row in results['monthly']:
            monthly.append({**ident,**row})
        for horizon in ENDPOINTS:
            statements.append(dict(**ident,horizon=horizon,**results[horizon]))
        for row in results['trades']:
            trades.append({**ident,**dict(zip(TRADE_COLUMNS,row,strict=True))})
    return {'Monthly.csv':table(['case','rate',*MONTH_COLUMNS],monthly),
            'Accounts.csv':table(['case','rate','horizon',*SUMMARY_COLUMNS],statements),
            'Sales.csv':table(['case','rate',*TRADE_COLUMNS],trades)}


def recipe(seal,repeat):
    doc=json.loads(read(HERE/'Seal.json',seal))
    contract,events,sources=preflight()
    check(doc['design']==contract,'changed method')
    outputs,diagnostics=experiment(events,sources['sol'])
    count=0
    for rate in RATES:
        vals=flat_reference(rate)
        trades=outputs['flat|'+rate]['trades']
        check([t[11] for t in trades]==vals[:len(trades)],'flat repricing '+rate)
        count+=len(trades)
    for key,path in outputs.items():
        case,rate=key.split('|')
        first=[e for e in events if e[0]<ENDPOINTS['year']]
        # Independent prefix rerun prevents a later return affecting any earlier choice or omission.
        prefix,_=account(first,case,rate,sources['sol'])
        check(path['year']==prefix['year'] and path['monthly'][:12]==prefix['monthly'][:12],'prefix')
        check(path['trades'][:len(prefix['trades'])]==prefix['trades'],'event prefix')
        check(all(r[6]==(START if j==0 else path['trades'][j-1][12]) for j,r in enumerate(path['trades'])))
        for horizon in ENDPOINTS:
            record=path[horizon]
            check(record['credits']-record['debits']==record['gross']-record['fixed']-record['proportional'])
    results={'Paths.json':write('Paths.json',outputs,repeat),
             'Details.json':write('Details.json',diagnostics,repeat)}
    for name,body in reports(outputs).items():
        results[name]=write(name,body,repeat)
    proof=dict(seal=seal,rule_replay='fixed published calendars',sales=len(events),suffix_checks=6,
               funded_sales=sum(len(p['trades']) for p in outputs.values()),
               month_rows=sum(len(p['monthly']) for p in outputs.values()),flat_matched=count,files=results)
    print('Receipt.json',write('Receipt.json',proof,repeat))
    print(json.dumps(results,sort_keys=True))


def typed(a,b):
    check(type(a) is type(b),'value type')
    if type(a) is list:
        check(len(a)==len(b),'list shape')
        return sum(typed(v,w) for v,w in zip(a,b,strict=True))
    if type(a) is dict:
        check(set(a)==set(b),'object fields')
        return sum(typed(a[k],b[k]) for k in a)
    check(a==b,'scalar disagreement')
    return 1


def compare(lead,peer):
    reference=read(HERE/'Paths.json',lead)
    independent=read(HERE/'replay/Paths.json',peer)
    n=typed(json.loads(reference),json.loads(independent))
    agreed=dict(lead=lead,peer=peer,scalars=n,identical=reference==independent)
    print('Match.json',write('Match.json',agreed),n)


if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
          sys.dont_write_bytecode and not sys.flags.optimize)
    if sys.argv[1:]==['seal']:
        binding,_,_=preflight()
        print('Seal.json',write('Seal.json',dict(utc=datetime.now(UTC).isoformat(),design=binding)))
    elif len(sys.argv)==4 and sys.argv[1]=='compare':
        compare(*sys.argv[2:])
    else:
        check(len(sys.argv)==3 and sys.argv[1] in ('score','repeat'),'arguments')
        recipe(sys.argv[2],sys.argv[1]=='repeat')
