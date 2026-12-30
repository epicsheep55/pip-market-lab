"""PIP-81 second control. Simultaneous simulated reports must agree on each overlapping address."""
from pathlib import Path
import sys,hashlib,copy,json
from collections import Counter
HOME=Path(__file__).resolve().parent
sys.path.insert(0,str(HOME))
import probe as v3
check=v3.check
V3='5abdee05cb6178e29b84c4012d3f71c0e070ab893398dbc2dce5b56c4b6baf0b'

def positions(q):
    static=list(q['static'])
    dynamic=[[],[]]
    for role in [1,2]:
        for lookup in q['lookups']:
            dynamic[role-1].extend(q['tables'][lookup[0]][n] for n in lookup[role])
    names=static+dynamic[0]+dynamic[1]
    check(len(names)==len(set(names)))
    writable=set(static[:q['static_writable']]+dynamic[0])
    return {k:i for i,k in enumerate(names)},writable

def quality(q):
    """Independent consistency flags, before any potential explanation."""
    flags=set()
    index,write=positions(q)
    sim=q['sim']
    before,after=sim['preBalances'],sim['postBalances']
    check(len(before)==len(after)==len(index))
    for key,j in index.items():
        if key not in write and before[j]!=after[j]:flags.add('readonly')
    check(len(q['addresses'])==len(sim['accounts'])==4)
    for index_in_reply,(name,row) in enumerate(zip(q['addresses'],sim['accounts'])):
        if name not in index:
            if index_in_reply!=3:flags.add('missing address')
            continue
        amount=row.get('lamports') if type(row) is dict else None
        if type(amount) is not int or not 1<=amount<2**64 or amount!=after[index[name]]:flags.add('post mismatch')
    return flags

def enrich(q):
    result=copy.deepcopy(q)
    sim=result['sim']
    index,_=positions(result)
    before,after=sim['preBalances'],sim['postBalances']
    # Ensure setup starts empty and exact synthetic token balances are distinct.
    for label,value in [('setup',0),('other',317),('aux',497)]:
        j=index[label]
        after[j]+=value-before[j]
        before[j]=value
    mapped=result['quote']=='wrapped'
    result['addresses']=[v3.OWNER,'other','setup','aux' if mapped else 'unused']
    sim['accounts']=[dict(lamports=after[index[k]]) if k in index else None for k in result['addresses']]
    check(sum(before)-sum(after)==result['fee'])
    return result

def revised_samples():
    """Valid numeric cases plus isolated contradictory controls, keeping v3 unchanged."""
    inputs,answers=v3.cases()
    seen=Counter()
    for name,v in inputs.items():
        if answers[name] not in ('tracker increase','tracker unchanged'):continue
        q=enrich(v)
        seen['numeric']+=1
        if name=='interleaved-read decoy':
            check(quality(q)=={'readonly'})
            yield 'known readonly decoy',q,answers[name],'more'
            continue
        check(not quality(q))
        yield 'consistent',q,answers[name],answers[name]
        if q['quote']=='USD':
            extra=copy.deepcopy(q)
            extra['sim']['accounts'][3]={'lamports':99}
            check(not quality(extra))
            yield 'outside compiled set',extra,answers[name],answers[name]
        for i in range(1,4 if q['quote']=='wrapped' else 3):
            for label,adjustment in [('one-unit conflict',1),('no comparable record',None),('non-integer amount',True)]:
                test=copy.deepcopy(q)
                branch=test['sim']['accounts']
                if label=='one-unit conflict':branch[i]['lamports']+=adjustment
                elif adjustment is None:branch[i]=None
                else:branch[i]['lamports']=adjustment
                check(quality(test)=={'post mismatch'})
                yield label,test,answers[name],'more'
        payer=copy.deepcopy(q)
        payer['sim']['accounts'][0]['lamports']-=1
        payer['end']=payer['sim']['accounts'][0]['lamports']
        check(quality(payer)=={'post mismatch'})
        yield 'payer disagreement',payer,'low end','low end'
        # Unchanged totals conceal contradictory read-only movements.
        if q['lookups']:
            change=copy.deepcopy(q)
            change['sim']['postBalances'][-1]+=1
            change['sim']['postBalances'][-2]-=1
            check(quality(change)=={'readonly'})
            yield 'lookup readonly pair',change,answers[name],'more'
        else:
            change=copy.deepcopy(q)
            change['static']+=['passive-a','passive-b']
            change['sim']['preBalances']+=[100,100]
            change['sim']['postBalances']+=[101,99]
            check(quality(change)=={'readonly'})
            yield 'static readonly pair',change,answers[name],'more'
    check(seen['numeric']==36)

def exercise(classify,proposed=False):
    types=Counter()
    less_detail=Counter()
    for group,q,initial,revised in revised_samples():
        output=classify(q)
        check(output==(revised if proposed else initial),(group,output,initial,revised))
        types[group]+=1
        if initial!=revised:less_detail[group]+=1
    return dict(conditions=dict(types),expect_fallback_in_revision=dict(less_detail))

def run():
    check(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    check(v3.sha(HOME/'V3.json')==V3)
    v3.source_checks()
    env=v3.candidate(True)
    return dict(synthetic_only=True,initial_receipt=V3,additional_control=exercise(lambda q:v3.dispatch(env,q)),
                method=v3.sha(HOME/'views.py'))

if __name__=='__main__':
    check(sys.argv[1:] in (['record'],['verify'],['check']))
    outcome=run()
    packet=(json.dumps(outcome,sort_keys=True,allow_nan=False,indent=2)+'\n').encode()
    path=HOME/'Views.json'
    if sys.argv[1]=='record':
        with path.open('xb') as f:f.write(packet)
    if sys.argv[1]!='check':check(path.read_bytes()==packet)
    print(outcome)
    print(hashlib.sha256(packet).hexdigest())

