"""Freeze on prior data. Score only after explicit lead release of a manifest digest."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixed import (HERE, BASE, HOUR, LEFT, RIGHT, MONTHS, SYMBOLS, digest, dump, save, read,
                   released_tape, require, CALENDARS)
from regenerate import indicators, native, normalized
from simulate import extension
from compare import present, new_match
from preflight import earlier

FILES=('Plan.md','fixed.py','regenerate.py','simulate.py','preflight.py','compare.py','replica.py')


def fingerprints():
    require(all((HERE/f).resolve()==HERE/f for f in FILES),'code location')
    return {f:digest((HERE/f).read_bytes()) for f in FILES}


def freeze():
    methods=fingerprints()
    facts=earlier()[0]
    require(methods==fingerprints(),'preflight logic changed')
    pre=save('Preflight.json',facts)
    sealed=save('Freeze.json',dict(sources=methods, historical=pre,
                                    benchmark=facts['initial_choice'],lead_plan=facts['lead_plan']))
    print('Prior matches',facts['matched_prior'])
    print('Earlier four-month rehearsal',facts['old_four_month_clock'])
    print('July bars',sum(q['hours'] for q in facts['july'].values()))
    print('August selection',facts['initial_choice']['2026-08']['monthly'])
    print('Preflight',pre)
    print('Independent freeze',sealed)


def locked(seal):
    proof=json.loads(read(HERE/'Freeze.json',seal))
    require(proof['sources']==fingerprints(),'changed frozen code')
    old=read(HERE/'Preflight.json',proof['historical'])
    require(json.loads(old)['initial_choice']==proof['benchmark'],'changed July score')
    return proof


def extend(seal, manifest):
    proof=locked(seal)
    facts,protocol,july_roles,old,mood=earlier()
    require(digest(dump(facts))==proof['historical'],'prior reproduction disagreement')
    permit=dict(freeze=seal,manifest=manifest)
    link=save('Release.json',permit)
    later=released_tape(manifest)
    t0=LEFT-168*HOUR
    market={s:{t:old[s][t] for t in range(t0,LEFT,HOUR)} for s in SYMBOLS}
    for ticker, prices in later.items():
        require(not (prices.keys() & market[ticker].keys()),'duplicate new hour')
        market[ticker].update(prices)
    labels, feature_hash=indicators(market,mood,LEFT,RIGHT,t0)
    require(len(labels)==488,'unexpected number of six-hour strategy choices')
    records, stats=native(market,labels,protocol,LEFT,RIGHT)
    current=normalized(records,stats,protocol,LEFT,RIGHT)
    past=json.loads(read(BASE.parent/'Calendars.json',CALENDARS))['calendars']
    calendars={k:v for k,v in past.items() if k.startswith('majors/later/')}
    calendars.update({f'majors/extension/{r:02d}':row for r,row in current.items()})
    require(len(calendars)==24,'calendar count')
    book=extension(protocol,market,july_roles,records)
    require(dump({MONTHS[0]:book['choices'][MONTHS[0]]})==dump(facts['initial_choice']),'July cutoff changed')
    start=market['SOLUSDT'][LEFT+HOUR][0]
    end=market['SOLUSDT'][RIGHT-HOUR][0]
    published=present(book,'extension',start,end)
    target=save('Reconstruction.json',book)
    grid=save('RoleCalendars.json',calendars)
    approvals={p:r['passed'] for p,r in published['Tests'].items() if not r['sensitivity_only']}
    result=dict(freeze=seal, release=link, manifest=manifest, reconstruction=target, calendars=grid,
                mapped=digest(dump(published)), role_signal_sha256=digest(dump(labels)),
                features_sha256=feature_hash,original_opportunities=sum(len(v) for v in records.values()),
                first_sol=start, last_sol=end,fields={name:len(y) for name,y in published.items()},
                four_choices=published['Choices']['majors/extension'],decision=all(approvals.values()))
    signed=save('Independent.json',result)
    print('Independent result',signed)
    print('Roles',result['four_choices'])
    for k in ('standard','stress','lower'):
        output=book[k]['scenarios']['Monthly']['Growth']['summary']
        print(k,output['sales'],output['final'],output['without_best'],output['without_asset'])


def compare(seal, result_sha, lead_sha, lead_calendar):
    locked(seal)
    evidence=json.loads(read(HERE/'Independent.json',result_sha))
    require(evidence['freeze']==seal,'missing pre-release freeze')
    release=json.loads(read(HERE/'Release.json',evidence['release']))
    require(release==dict(freeze=seal,manifest=evidence['manifest']),'wrong source release')
    book=json.loads(read(HERE/'Reconstruction.json',evidence['reconstruction']))
    source=json.loads(read(HERE/'RoleCalendars.json',evidence['calendars']))
    fields=present(book,'extension',evidence['first_sol'],evidence['last_sol'])
    require(digest(dump(fields))==evidence['mapped'],'reader fields changed')
    checked, primary=new_match(fields,lead_calendar,lead_sha)
    require(source==primary, ('primary calendar mismatch', [k for k in source if source[k]!=primary.get(k)]))
    record=dict(freeze=seal,independent=result_sha,lead=lead_sha,lead_calendar=lead_calendar,
                manifest=release['manifest'],matched=checked,calendars=len(source),
                qualified=evidence['decision'])
    print('Matched',checked)
    print('Approval for research',record['qualified'])
    print('Receipt',save('Match.json',record))


def cli():
    args=sys.argv[1:]
    if args==['freeze']:
        freeze()
        return
    if len(args)==3 and args[0]=='score':
        try:
            extend(*args[1:])
        except Exception as error:
            save('Failure.json',dict(freeze=args[1],manifest=args[2],kind=type(error).__name__,
                                     issue=str(error),decision='inconclusive'))
            raise
        return
    if len(args)==5 and args[0]=='compare':
        try:
            compare(*args[1:])
        except Exception as error:
            save('Mismatch.json',dict(independent=args[2],lead=args[3],kind=type(error).__name__,
                                      issue=str(error),decision='unverified'))
            raise
        return
    raise ValueError('Expected freeze, score LOCK MANIFEST or compare LOCK RESULT PRIMARY CALENDAR')


if __name__=='__main__':
    cli()
