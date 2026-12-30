"""PIP-451. Read-only comparison of the single fixed exit window on the switched ledgers."""
from datetime import datetime,timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys

if (sys.version_info[:2]!=(3,12) or not sys.flags.no_site or not sys.flags.isolated
        or not sys.dont_write_bytecode or not __debug__):
    raise SystemExit("Use Python 3.12 -B -I -S")
HOME=Path(__file__).resolve().parent
ROOT=HOME.parents[1]/'relay128'
sys.path.insert(0,str(HOME))
from peer_drop.module import analyze
from critic.module import verify as challenge

PIN={
    'operator/Joint.json':'2961cd1fca884128144a2434abb4c7eb532913a259c21239496cb34567290e5a',
    'ideas/Agreement.json':'695ea17e93b18e7a034bd4ea28aa9576a4865d387b4545e98c291e35a98f4bd0',
    'ideas/Result.json':'9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974'}
SCOPE='688d96dcb213aeb2e7530193c42aa08d68ac65f93cc575a4f077c8b2d6fb6d49'
OWNERS=[
    dict(id='robustness',task='Reconcile fixed dates, exact receipts and cash verdicts',file='verify.py'),
    dict(id='peer_drop',task='Subtract the net of fixed-week exits from PIP-440 closing cash',file='peer_drop/module.py'),
    dict(id='critic',task='Rebuild retained balances from independent credit and debit records',file='critic/module.py')]


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def encode(value):
    return (json.dumps(value,indent=2,ensure_ascii=True,sort_keys=True)+'\n').encode('ascii')


def rebuild():
    assert sha(HOME/'Scope.md')==SCOPE
    for name,pin in PIN.items():
        assert sha(ROOT/name)==pin,name
    joint,source,original=[json.loads((ROOT/name).read_bytes()) for name in PIN]
    assert original['agreement']==PIN['ideas/Agreement.json']
    assert original['id']==source['study']=='PIP-440' and not source['accepted_for_live_use']
    assert not source['missing'] and not source['unresolved']
    assert original['verified']==source['verified']=={'Accounts':8,'Reviews':9744,'Sales':564}
    for name in ('Sales.csv','Accounts.csv'):
        assert sha(ROOT/'ideas'/name)==source['files'][name]==original['files'][name]
    assert joint['study']=='PIP-447'
    start=datetime.fromisoformat(joint['shared_start_utc'])
    end=start+timedelta(days=7)
    assert (start.isoformat(),end.isoformat())==('2026-08-19T02:00:00+00:00','2026-08-26T02:00:00+00:00')
    rows=analyze()
    other,edges=challenge()
    windows=('full','restart')
    keys={'|'.join(k) for k in product(windows,('kucoin','binance'),('0','200'))}
    assert rows.keys()==other.keys()==edges.keys()==keys
    for k,row in rows.items():
        assert row['count']==len(row['members'])==other[k]['count']
        for field in ('cash','net','remaining'):
            assert D(row[field])==D(other[k][field]),(k,field)
        members=row['members']
        assert all(start<=datetime.fromisoformat(r['exit'])<end for r in members)
        assert len({r['exit'] for r in members})==len(members)
        assert sum(D(r['net']) for r in members)==D(row['net'])==D(row['cash'])-D(row['remaining'])
        row['above_before']=D(row['cash'])>8
        row['above_after']=D(row['remaining'])>8
        row['erased']=row['above_before'] and not row['above_after']
        row['entry_membership_differences'],row['at_start'],row['at_end']=edges[k]
    # Do not count two appearances of an identical settled episode as new observations.
    for feed,m in product(('kucoin','binance'),('0','200')):
        suffix='|'+feed+'|'+m
        assert rows['full'+suffix]['members']==rows['restart'+suffix]['members']
    totals={w:{f:sum(r[f] for k,r in rows.items() if k.startswith(w+'|'))
               for f in ('count','above_before','above_after','erased','entry_membership_differences',
                         'at_start','at_end')} for w in windows}
    return dict(study='PIP-451',scope=SCOPE,inputs=PIN,start_inclusive=joint['shared_start_utc'],
                end_exclusive=end.strftime('%Y-%m-%dT%H:%M:%SZ'),assigned_by='exit',summary=totals,
                recorded_sales=source['verified']['Sales'],missing=0,unresolved=0,forward_sales=0,
                accepted_for_live_use=False,accounts=rows,
                owner_proofs={r['file']:sha(HOME/r['file']) for r in OWNERS})


def main():
    assert len({r['file'] for r in OWNERS})==len({r['id'] for r in OWNERS})==3
    assert (HOME/'Owners.json').read_bytes()==encode(OWNERS)
    result=rebuild()
    assert (HOME/'Result.json').read_bytes()==encode(result)
    assert [result['summary'][w]['above_after'] for w in ('full','restart')]==[4,0]
    print('PIP-451 passed. Eight balances, 564 recorded sales, 12 in-week rows, no missing sales.')
    print('Result SHA-256',sha(HOME/'Result.json'))


if __name__=='__main__':
    main()
