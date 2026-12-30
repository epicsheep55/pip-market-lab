"""Validate the frozen finalized snapshots and export a narrow integer-only surface."""
from capture import *
import interior as calc
PIN='914774f5c49283c73116d459ae974582724dd8c08951c976505d4b22af7b09cd'
PROGRAM=old.PROGRAMS['concentrated']
DISC=hashlib.sha256(b'account:AmmConfig').digest()[:8]
KIND=D/'normalized';RESULT=D/'scores'
def config(raw,key,spacing):
    need(len(raw)==117 and raw[:8]==DISC,'fee config')
    num=old.number
    index=num(raw,9,2)
    expected,nonce=old.derive(PROGRAM,b'amm_config',index.to_bytes(2,'big'))
    need(expected==key and nonce==raw[8],'fee identity')
    fee=num(raw,47,4)
    need(num(raw,51,2)==spacing and 1<=spacing<=1000,'tick interval')
    need(0<=fee<=100000 and num(raw,43,4)+num(raw,53,4)<=1000000,'fee range')
    return fee
def bound_pool(label,row,previous,fee_key,bank,at):
    addr=row['public_id']
    old_state=old.account(previous[addr],PROGRAM,1544)
    raw=old.account(bank[addr],PROGRAM,1544)
    need(old.public(old_state,9)==old.public(raw,9)==fee_key,'unexpected config')
    state=old.structure(row,bank[addr])
    meta=old.bind(row,previous,bank,at)
    need(all(meta[k]is True for k in ['swaps','active_indicator','open_time_met','positive_balances']),'inactive')
    need(raw[390]==0 and not any(raw[1096:1176]),'unsupported fee mode')
    need(not any(raw[393:397])and not any(raw[1176:]),'unrecognized extension')
    n=old.number
    spacing,liquidity,sqrt=n(raw,235,2),n(raw,237,16),n(raw,253,16)
    tick=int.from_bytes(raw[269:273],'little',signed=True)
    fee=config(old.account(bank[fee_key],PROGRAM,117),fee_key,spacing)
    lower,upper=calc.band(tick,spacing)

    m=dict(ok=True,fee=fee,tick=tick,spacing=spacing,sqrt=sqrt,liquidity=liquidity,
        lower=lower,upper=upper)
    for j,mint in enumerate(state['mints']):
        ticker=old.NAMES[mint]
        rec=meta['assets'][ticker]
        need(rec['decimals']==calc.SPLD[ticker],'decimals')
        suffix=str(j)
        m['t'+suffix]=ticker
        m['d'+suffix]=rec['decimals']
        m['usable'+suffix]=rec['amount']-n(raw,309+8*j)-n(raw,1064+8*j)
        need(m['usable'+suffix]>0,'insufficient indicated inventory')
    need(set(label.split('-'))=={m['t0'],m['t1']},'market')
    calc.shape(m)
    return m
def normalize(slot):
    need(slot in DUE)
    selected,earlier,expected,q=catalog()
    out=dict(slot=slot,clock=None,bank=None,rent=None,pools={
        k:dict(ok=False,why='no bank')for k in selected})
    if not ticket(slot).exists():
        need(time.time()>=DUE[slot]+90,'still open')
        return out
    record=read(slot,PIN)
    if slot=='1a'and record['jobs'].get('deposit',{}).get('status')=='ok':
        b=safe(RANGE/record['jobs']['deposit']['file'])
        out['rent']=calc.integer(check_public(b,'deposit')['result'],1,5000000)
    v=record['jobs'].get('market',{})
    if v.get('status')!='ok':return out
    current,raw=old.decode(safe(RANGE/v['file']),q)
    at=old.clock(raw,current)
    need(-2<=v['end']-at<=60,'time')
    out.update(clock=at,bank=current)
    for k,row in selected.items():
        try:
            out['pools'][k]=bound_pool(k,row,earlier,expected[k],raw,at)

        except (KeyError,ValueError,AttributeError,TypeError,ArithmeticError) as e:
            whys={'unexpected config','inactive','unsupported fee mode','unrecognized extension',
                'fee identity','fee range','tick interval','fee config','spacing mismatch','decimals',
                'insufficient indicated inventory','start near boundary','tick mismatch',
                'tick boundary disagreement','number out of bounds'}
            out['pools'][k]=dict(ok=False,why=str(e) if str(e) in whys else 'identity or state')
    return out
def imprint():
    verify(PIN)
    names=['capture.py','interior.py','depth_test.py','extract.py','Depth.md','capture-lock.json']
    return {name:dig(D/name)for name in names}
def confirm(imp):
    path=D/'formula-lock.json'
    need(imp==dig(path)and value(imprint())==safe(path),'implementation drift')
def release(key,imp):
    confirm(imp)
    need(KIND.is_dir() and KIND.resolve()==KIND)
    out=normalize(key)
    file=KIND/(key+'.json')
    seal(file,out)
    failed=[(n,v['why'])for n,v in out['pools'].items()if not v['ok']]
    print(key,dig(file),out['bank'],out['clock'],out['rent'],len(failed),failed[:7])
def normalized(key):
    path=KIND/(key+'.json')
    b=normalize(key);need(value(b)==safe(path),'public data')
    return b
def score(j,imp):
    confirm(imp)
    need(type(j)is int and 1<=j<=9)
    keys=[str(j)+letter for letter in ('a','b')]
    views=[normalized(k)for k in keys]
    partial=calc.compare_paths(*views,normalized('1a')['rent'])
    out=dict(index=j,calc=imp,pin=PIN,receipts={k:dig(KIND/(k+'.json'))for k in keys+['1a']},**partial)
    path=RESULT/(str(j)+'.json')
    need(path.parent.resolve()==path.parent)
    seal(path,out)
    print('pair',j,dig(path),out['elapsed'])

    for r in partial['readings']:
        print(r['asset'],r['style'],str(r['buy'].get('atoms',r['buy'].get('reason'))),
            *[str(r[t].get('atoms',r[t].get('reason')))for t in ('immediate','delayed')])
    return out
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:
        need(time.time()<DUE['1a'])
        seal(D/'formula-lock.json',imprint())
        for path in (KIND,RESULT):
            need(path.resolve()==path)
            path.mkdir(exist_ok=True)
        print(dig(D/'formula-lock.json'))
    elif len(sys.argv)==4 and sys.argv[1]=='release':release(*sys.argv[2:])
    elif len(sys.argv)==4 and sys.argv[1]=='score':score(int(sys.argv[2]),sys.argv[3])
    else:raise SystemExit(1)
