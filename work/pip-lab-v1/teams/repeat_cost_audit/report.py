"""Post-seal crosswalk to every published field. All decisions come from oracle.py."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from fixtures import LAB,sha,pins,encode,keep,serial,samples
import oracle as o

OP=LAB/'repeat_cost'
HOUR=LAB/'direct_hour'
SEAL='e7097d80f1be8cb8ed6dae8f0d69502e8131071a6b01c70467ba0f8232ec0186'
DESIGN='cbd7073a938f1fbd3b1cabfca1d362ff78fd97c1d89c9d279ad34aa4babf5bb6'
MODEL='4bec33fd94bbbb765cce8966945fbb7e9a96be677d45b2f67cdd862b509e20df'
PRICES='f4e53d7391478a585b492f7207e815f9dd0534d10fc8286a7272c7b89c4eaf53'
PARENT='768bc73582a6b9cd4a50e75e47f4c549fda359f83b7eb7dd2805ae33c123efab'
AUDIT='ce645be4dc5af666b2a1778ed1b71ffd52a18ead2bb3de54edcb74ea7d88e479'
VALIDATOR='a88530744ca73d75595655366cc98772e60bf95ca0ee0b8b2728ae4783bacf1d'
START_MS=1798429980000
START_TICKS=800000000000
PRINCIPAL=62000000000
FEE={'reference':306450000,'high':612900000,'stress':612900000,'low':30645000}
HELD=4624177275


def source_pins():
    o.ensure(sha(HERE/'Seal.json')==SEAL,'independent seal')
    o.equal(pins(),json.loads((HERE/'Seal.json').read_bytes())['inputs'])
    o.ensure(sha(OP/'Design.json')==DESIGN and sha(OP/'ledger.py')==MODEL,'ledger pin')
    specification=json.loads((OP/'Design.json').read_bytes())
    plan=specification['design']
    o.ensure(specification['at']<START_MS and (plan['parent'],plan['validator'],plan['independent'])==
             (PARENT,VALIDATOR,AUDIT),'operator seal')
    for name,expected in plan['files'].items():
        o.ensure(sha(OP/name)==expected,'operator method')
    o.ensure(sha(HOUR/'Design.json')==PARENT and sha(HOUR/'prices.py')==PRICES and
             sha(HOUR/'verify.py')==VALIDATOR and sha(HERE.parent/'direct_hour_audit/audit.py')==AUDIT,
             'parent method')
    return dict(oracle=SEAL,operator=DESIGN,parent=PARENT,ledger=MODEL,prices=PRICES,
                validator=VALIDATOR,independent=AUDIT,crosswalk=sha(HERE/'report.py'))


def screen(row,asset,cash,seen,policy,case):
    """Rebuild the operator's check priority using integer arithmetic on opening evidence."""
    buy,probe=row['buy'],row['immediate']
    if not (buy and probe and buy.get('status')==probe.get('status')=='ok' and
            buy['path']==probe['path'] and buy['in_qty']==620000 and probe['in_qty']==buy['minimum'] and
            0<=probe['got']-buy['got']<=20000):
        return 'missing_pair',None
    if buy['path']!='direct':
        return 'other_route',None
    fee=FEE[case]
    deposit=HELD*int(policy=='always' or (policy=='once' and asset not in seen))
    debit=PRINCIPAL+fee+deposit
    price=probe['minimum']*(99500 if case=='stress' else 100000)
    if debit>80_000_000_000 or cash<10*debit:
        return 'size',None
    if price<58_900_000_000+2*fee:
        return 'floor',None
    if 20*(min(60_140_000_000,price)-fee)<=17*debit:
        return 'opening',None
    return 'ready',dict(debit=debit,fee=fee,deposit=deposit,initial=price-fee-debit,units=buy['minimum'])


def stopped(result,blocks,group,case,policy):
    """Freeze at the first impossible opening. Expose subsequent arithmetic separately."""
    if not result['failed_forced']:
        return result,None,None
    original=result['core']
    i=result['failed_forced'][0]['block']
    timeline=original['selected'][:i]+[None]*(len(blocks)-i)
    prefix=o.play(blocks,group,case,policy,timeline)
    o.ensure(not prefix['failed_forced'],'unaffordable prefix')
    summary=prefix['core']
    outside={k:original[k]-summary[k] for k in ('principal','fees','deposits','sales','bought','sold')}
    invalid=dict(first_failure=i,first_asset=original['selected'][i],
                 hypothetical_failing_blocks=[x['block'] for x in result['failed_forced']],
                 first_rejected_and_later_outside_account=outside,
                 hypothetical_totals_including_rejected={k:original[k] for k in ('principal','fees','deposits','sales')},
                 hypothetical_change_only=original['net'])
    summary.update(closing=None,net=None,without_best=None,frozen=len(blocks)-1-i)
    for half in range(i//5,len(blocks)//5):
        summary['halves'][half]=None
    prefix['completed_before_setup']=None
    return prefix,i,invalid


def detail(blocks,group,case,policy,simulation,fixed=False):
    sim,stop,invalid=stopped(simulation,blocks,group,case,policy)
    core=sim['core']
    paths=[]
    checks=Counter()
    free=START_TICKS
    seen=set()
    frozen=False
    incompatible=None
    unresolved=False
    for i,(block,pick) in enumerate(zip(blocks,core['selected'],strict=True)):
        if frozen:
            o.ensure(pick is None,'post-freeze purchase')
            paths.append(dict(block=i,outcome='frozen'))
            continue
        status={}
        entries={}
        for asset in o.ASSETS if group=='three' else (group,):
            state,opened=screen(block[asset],asset,free,seen,policy,case)
            status[asset]=state
            if opened is not None:
                entries[asset]=opened
        checks.update(status.values())
        if not fixed:
            best=min(entries,key=lambda a:(-entries[a]['initial'],o.ASSETS.index(a)),default=None)
            o.ensure(best==pick,'opening rank')
        if stop==i:
            failed=invalid['first_asset']
            o.ensure(status[failed]=='size','paired mismatch')
            incompatible=dict(block=i,asset=failed,reason=status[failed])
            paths.append(dict(block=i,outcome='invalid_replay',checks=status))
            frozen=True
        elif pick is None:
            paths.append(dict(block=i,outcome='no_purchase',checks=status))
        else:
            entry=entries[pick]
            free-=entry['debit']
            seen.add(pick)
            row=block[pick]
            exit_row=row['later']
            valid=(exit_row and exit_row.get('status')=='ok' and exit_row['path']=='direct' and
                   exit_row['in_qty']==entry['units'] and 3510000<=exit_row['got']-row['buy']['got']<=3690000)
            value=exit_row['minimum']*(99500 if case=='stress' else 100000) if valid else None
            if value is None:
                unresolved=frozen=True
            else:
                free+=value-entry['fee']
            paths.append(dict(block=i,outcome='unresolved' if unresolved else 'priced',checks=status,asset=pick,
                              opening=entry,gross=value,free=free))
    o.ensure(free==core['cash'] and sum(x['outcome']=='frozen' for x in paths)==core['frozen'],'cutoff')
    return dict(**core,unresolved=unresolved,checks=dict(checks),paths=paths,incompatible=incompatible,
                skips=sum(x['outcome']=='no_purchase' for x in paths),
                largest_gross_gain=sim['largest_gross_edge'],before_deposits=sim['completed_before_setup']),invalid


def reconstruct(blocks):
    plans={}
    excluded={}
    for group in o.GROUPS:
        for case in o.CASES:
            name=group+'_'+case
            competing={}
            same={}
            fixed=o.paired(blocks,group,case)
            for policy in o.POLICIES:
                running=o.play(blocks,group,case,policy)
                competing[policy]=detail(blocks,group,case,policy,running)[0]
                same[policy],reason=detail(blocks,group,case,policy,fixed[policy],True)
                if reason:
                    excluded[name+'_'+policy]=reason
            o.equal(competing['once'],same['once'])
            plans[name]=dict(competing=competing,same_choices=same)
    return dict(plans=plans,blocks=len(blocks),starting=START_TICKS,scale=o.SCALE,eligible_trades=0),excluded
