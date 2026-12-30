"""Offline PIP-206 independent lock, release-only scoring and comparison."""
from pathlib import Path
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from history import HERE, PINNED, SCHEMA, LEAD_PLAN, FEES, check, runtime, read, write, digest, render
from exercise import dry_run
from ledger import run
from reconcile import audit, primary

CODE=('Plan.md','history.py','exercise.py','reconcile.py','ledger.py','replica.py','FirstCheck.json')
INITIAL_FAILURE='862c8f712cc61d1a5edef6050ec121b58fe03e5b412063aff65d14d4047be342'


def binding():
    files={}
    read(HERE/'FirstCheck.json',INITIAL_FAILURE)
    for filename in CODE:
        f=HERE/filename
        check(f.resolve()==f and not f.is_symlink(),'code file')
        files[filename]=digest(f.read_bytes())
    return dict(sources=files,earlier=PINNED,lead_plan=LEAD_PLAN,contract=SCHEMA)


def frozen(key):
    original=json.loads(read(HERE/'Freeze.json',key))
    check(original['method']==binding(),'method changed')
    read(HERE/'Preflight.json',original['preflight'])
    read(HERE/'Calendar.json',original['calendar'])
    read(HERE.parent/'Plan.md',LEAD_PLAN)
    return original


def freeze():
    first=binding()
    pre,calendar=dry_run()
    check(first==binding(),'edited while rehearsing')
    history=write('Preflight.json',pre)
    dated=write('Calendar.json',calendar)
    check(dated==pre['clock'],'schedule identity')
    lock=write('Freeze.json',dict(method=first,preflight=history,calendar=dated))
    frozen(lock)
    print('Earlier balances',pre['old']['counts'])
    print('Timing',pre['scores'],pre['source_sales'],sum(v['grid'] for v in pre['periods'].values()))
    print('Historical preflight',history)
    print('Calendar',dated)
    print('Freeze',lock)


def score(lock,lead_freeze):
    pinned=frozen(lock)
    read(HERE.parent/'Freeze.json',lead_freeze)
    old,schedule=dry_run()
    check(digest(render(old))==pinned['preflight'] and digest(render(schedule))==pinned['calendar'],
          'changed prior outcomes')
    linked=write('Release.json',dict(freeze=lock,lead=lead_freeze))
    starting,fixed=40_000_000_000,3_100_000_000
    paths,extra=run(schedule,starting,fixed)
    traces=audit(schedule,paths,extra,starting,fixed)
    check(frozen(lock)==pinned,'code moved')
    result=dict(freeze=lock,release=linked,lead=lead_freeze,
                paths=write('Paths.json',paths),details=write('Details.json',extra),
                checks=write('Funding.json',traces),initial=starting,flat=fixed,rates=FEES)
    printed=write('Independent.json',result)
    print('Independent',printed)
    print('Paths',result['paths'])
    for key,path in paths.items():
        print(key,[(field,path[field]['n'],path[field]['end'],path[field]['no_best_net'],
                    path[field]['four'],path[field]['ten']) for field in ('year','full')])


def compare(lock,result,computed):
    original=frozen(lock)
    data=json.loads(read(HERE/'Independent.json',result))
    check(data['freeze']==lock,'independent freeze')
    receipt=json.loads(read(HERE/'Release.json',data['release']))
    check(receipt==dict(freeze=lock,lead=data['lead']),'release link')
    read(HERE.parent/'Freeze.json',receipt['lead'])
    paths=json.loads(read(HERE/'Paths.json',data['paths']))
    details=json.loads(read(HERE/'Details.json',data['details']))
    source=json.loads(read(HERE/'Calendar.json',original['calendar']))
    checks=json.loads(read(HERE/'Funding.json',data['checks']))
    check(checks==audit(source,paths,details,data['initial'],data['flat']),'re-opened funding evidence')
    matched,files=primary(paths,computed)
    signed=write('Match.json',dict(freeze=lock,independent=result,lead=computed,files=files,matched=matched,
                                   calendar=original['calendar'],funding=data['checks']))
    print('Matched',matched)
    print('Receipt',signed)


def main():
    runtime()
    args=sys.argv[1:]
    if args==['freeze']:
        freeze()
        return
    command=args[0] if args else None
    try:
        if command=='score' and len(args)==3:
            score(*args[1:])
        elif command=='compare' and len(args)==4:
            compare(*args[1:])
        else:
            raise ValueError('Expected freeze / score READER_LOCK PRIMARY_LOCK / compare READER_LOCK RESULT PRIMARY_OUTPUT')
    except Exception as err:
        if command in ('score','compare'):
            write('Failure.json' if command=='score' else 'Mismatch.json',
                  dict(action=command,error=type(err).__name__,message=str(err),status='inconclusive'))
        raise


if __name__=='__main__':
    main()
