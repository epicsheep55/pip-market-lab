"""Independent route arithmetic and cash audit using a second integer implementation."""
import hashlib,sys
from fractions import Fraction
from pathlib import Path
HOME=Path(__file__).resolve().parent
REF='c9e7964491bb1c3274153f708d6b939140caca79172023830346febcabf76066'
SRC=HOME/'depth_integer_check.py'
if not SRC.exists():SRC=HOME.parents[1]/'engineering'/'depth_integer_check.py'
def ok(cond,msg='independent check'):
    if not cond:raise ValueError(msg)
ok(SRC==SRC.resolve()and hashlib.sha256(SRC.read_bytes()).hexdigest()==REF,'independent code')
sys.path.insert(0,str(SRC.parent))
import depth_integer_check as check
ok(Path(check.__file__).resolve()==SRC)
TRIALS=(820000,420000,620000)
POLICIES=('fresh','wrapped','existing')
STYLES=('direct','bridge')
HOLD=754475

def rate(frame):
    failures=check.check_frame(frame['slot'],frame)
    if frame['bank']is None or frame['clock']is None or 'WSOL-USDC'in failures:return None
    p=frame['pools']['WSOL-USDC']
    if not p['ok']:return None
    x=p['sqrt']**2;y=1<<128
    if p['t0']=='USDC':x,y=y,x
    ok(p['t0']in('USDC','WSOL'))
    # micro-USDC per lamport
    return Fraction(x,y)

def size(maximum,r):
    if r is None or 5050000*r>400000:return None
    left=820000-(2*HOLD+50000)*r
    return min(maximum,left.numerator//left.denominator)

def tokens(frame,legs,initial,stats):
    r=check.legset(frame,legs,initial)
    stats['prices']+=1
    if r['output']is None:
        stats['missing']+=1
        return None,None,None
    amount=initial;mul=div=1
    for step in r['legs']:
        src=frame['pools'][step['pool']]
        x,y=src['sqrt']**2,1<<128
        if src['t0']!=step['in']:x,y=y,x
        ok(step['gross']==amount)
        mul*=x;div*=y
        amount=step['output'];stats['hops']+=1
    ok(amount==r['output'])
    gross=initial*mul
    return amount,Fraction(10000*(gross-div*amount),gross),Fraction(mul,div)

def verify_leg(a,r,ticker,which,principal,model,record,stats):
    via=which=='bridge'
    legs=check.path(ticker,via)
    q,drag,px=tokens(a,legs,principal,stats)
    if q is None:
        ok(record['ok']is False and record['stage']=='purchase','missed first side')
        return None
    red=q*397//400
    if red==0:
        ok(record['ok']is False and record['stage']=='purchase minimum','minimum')
        return None
    rx=check.reverse(legs)
    now,d1,_=tokens(a,rx,q,stats)
    if now is None:
        ok(record['ok']is False and record['stage']=='immediate sale','immediate')
        return None
    smaller,d2,_=tokens(a,rx,red,stats)
    if smaller is None:
        ok(record['ok']is False and record['stage']=='reduced sale','reduced')
        return None
    sale=smaller*397//400
    ok(record['ok'] and (q,red,now,smaller,sale)==tuple(record[k]for k in
         ('quantity','reduced','immediate','reduced_sale','minimum')),'integer quantities')
    ok(Fraction(record['spot'])*px==1 and list(map(Fraction,record['drag']))==[drag,d1,d2],'impact')
    reserve=(0 if model=='existing'else HOLD+(HOLD if model=='fresh'and via else 0))
    one=r*50000
    thousands=one/100
    charge=(thousands.numerator+thousands.denominator-1)//thousands.denominator*100
    total=principal+one+reserve*r
    exitValue=min(Fraction(red,1)/px,principal*Fraction(97,100),sale)-one
    net=sale-total-one
    conditions={'impact':all(d<=100 for d in (drag,d1,d2)),
        'budget':total<=820000,'reserve':reserve+50000+1150000<=10000000,
        'rounded':(sale-2*charge)*100>=95*principal,'exact':(sale-2*one)*100>=95*principal,
        'stop':exitValue*100>85*total}
    ok(record['tests']==conditions and record['passed']==all(conditions.values()),'checks')
    ok(record['hold']==reserve and Fraction(record['deposit'])==reserve*r,'deposit')
    ok(Fraction(record['opening'])==total and Fraction(record['best_exit'])==exitValue,'debit')
    ok(Fraction(record['fee'])==one and record['rounded']==charge and Fraction(record['net_now'])==net,'current sale')
    stats['valid']+=1
    return q,net,all(conditions.values()),total,reserve*r

def compare(a,opened,stats,last=None,results=None):
    r=rate(a)
    ok(opened['storage']==HOLD and opened['mark']==(None if r is None else str(1000*r)),'solar')
    ok(all(opened[k]==a[k] for k in ('slot','clock','bank'))and len(opened['rows'])==27,'reading')
    if last is not None:
        ex=rate(last)
        ok(results['mark']==(None if ex is None else str(1000*ex)),'closing price')
        ok(all(last[k]==results[k] for k in ('slot','clock','bank'))and len(results['results'])==27,'closing')
    ids=set()
    for i,row in enumerate(opened['rows']):
        t,asset,setup=key=tuple(row[k] for k in ('plan','asset','accounts'))
        ok(t in TRIALS and asset in ('JUP','PYTH','RAY')and setup in POLICIES and key not in ids)
        ids.add(key)
        p=size(t,r)
        ok(row['principal']==p,'sizing')
        record=None if last is None else results['results'][i]
        if record is not None:
            ok(all(record[k]==row[k]for k in ('plan','asset','accounts','principal')),'setup')
        if p is None:
            ok(not row['paths']and row['selected']is None)
            if record:ok(record['status']=='missing entry')
            continue
        ok(set(row['paths'])==set(STYLES))
        paths={s:verify_leg(a,r,asset,s,p,setup,row['paths'][s],stats)for s in STYLES}
        if None in paths.values():
            ok(row['selected']is None)
            if record:ok(record['status']=='missing entry')
            continue
        ranking={key:max(STYLES,key=lambda k:paths[k][i])for i,key in enumerate(('tokens','cash'))}
        ok(row['selected']==ranking,'route comparison')
        stats['decisions']+=1
        if record is None:continue
        ok(record['status']=='compared'and set(record['sales'])==set(ranking.values()),'comparison')
        changes={}
        for s in set(ranking.values()):
            q,_,_,debit,hold=paths[s]
            out=None
            if ex is not None and check.timing(a,last)is None:
                sell=check.reverse(check.path(asset,s=='bridge'))
                out,_,_=tokens(last,sell,q,stats)
            z=record['sales'][s]
            if out is None:
                ok(z['status']!='priced'and 'net'not in z,'unknown')
                changes[s]=None
            else:
                net=out-debit-50000*ex
                ok(z['status']=='priced'and z['proceeds']==out)
                ok(Fraction(z['net'])==net and Fraction(z['before_storage'])==net+hold,'proceeds')
                ok(Fraction(z['fees'])==50000*(r+ex),'both fees')
                changes[s]=str(net)
        for method in ('price_only','screen'):
            chosen=record[method]
            actual={k:s if method=='price_only'or paths[s][2]else 'hold'for k,s in ranking.items()}
            nets={k:('0'if s=='hold'else changes[s])for k,s in actual.items()}
            diff=None if None in nets.values()else str(Fraction(nets['cash'])-Fraction(nets['tokens']))
            ok(chosen==dict(choice=actual,net=nets,difference=diff),'after fees')
