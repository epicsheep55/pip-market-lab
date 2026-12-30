"""Pure synthetic daily test. Fixed XUSDT requires primacy. Rotation selects
among passing primaries. Each day resets one hypothetical 820000 micro ticket.
Only source fields and precomputed synthetic ballots enter at 00 UTC.
Independent pricing uses exact 01 and 07 UTC opens with no alternate fallback.
"""
from dataclasses import dataclass,replace
H=3600
NAMES=('risk','liquidity','turnover','activity','direction','position',
       'vwap','extension','bid','ask','five','fifteen')


@dataclass(frozen=True)
class Row:
    base:str='X'
    quote:str='USDT'
    volume:int=40000000
    age:int=20
    receipt:int=0
    votes:tuple=tuple(zip(NAMES,'YYYYYYYYYYYY'))
    ages:tuple=(150,299,390,540,690,840,899,990,1140)

    @property
    def pair(self):
        return self.base+self.quote


def panel(r,btc):
    v=dict(r.votes)
    if len(r.votes)!=12 or set(v)!=set(NAMES) or not set(v.values())<=set('YNW'):
        return 'unknown',0
    if r.quote not in btc or not 0<=btc[r.quote]<=120:
        v['risk']='W'
    valid,prev=[],0
    for a in r.ages[:43]:
        if a-prev>150:
            break
        if a<=prev:
            return 'unknown',0
        valid.append(a)
        prev=a
    for key,age in [('five',300),('fifteen',900)]:
        if not any(age<=a<=age+90 for a in valid):
            v[key]='W'
    n=list(v.values()).count('Y')
    return ('wait' if 'W' in v.values() else 'veto' if v['risk']!=v['liquidity'] or
            v['risk']=='N' else 'below' if n<10 else 'flag'),n


def freeze(x,y,btc):
    # Empty means confirmed absent, None means unknown roster.
    fixed,flags,unknown='absent',[],False
    for base,group in [('X',x),('Y',y)]:
        if group is None or len({r.pair for r in group})!=len(group) or any(
                r.base!=base or r.quote not in ('USDT','USDC') or r.volume<=0 for r in group):
            unknown=True
            if base=='X':
                fixed='unknown'
            continue
        valid=[r for r in group if 0<=r.age<=120 and -r.age<=r.receipt<=0]
        if not valid:
            if base=='X' and group:
                fixed='unavailable'
            continue
        r=max(valid,key=lambda r:(r.volume,r.quote=='USDC'))
        s,n=panel(r,btc)
        unknown |= s=='unknown'
        if s=='flag':
            flags.append((-n,-r.volume,r.pair))
        if base=='X':
            if r.quote=='USDT':
                fixed=r.pair if s=='flag' else s
            elif any(k.quote=='USDT' for k in valid):
                fixed='nonprimary'
    return fixed, ('unknown' if unknown else min(flags)[2] if flags else 'no_flag')


def mark(pair,bars,cut):
    prices=[]
    for h in range(1,8):
        due=(h+1)*H+120
        rows={r for r in bars if r[0]==pair and r[1]==h*H and r[2]>0 and r[4]>0
              and (h+1)*H<=r[3]<=min(cut,due)}
        if not rows:
            return 'pending' if cut<due else 'missing'
        if len(rows)>1:
            return 'conflict'
        prices.append(rows.pop()[2])
    return 820000*499*prices[-1]//(501*prices[0])-820000


if __name__=='__main__':
    x=Row()
    y,c=replace(x,base='Y'),replace(x,quote='USDC')
    btc={'USDT':0,'USDC':120}
    for n in range(9,13):
        v=dict(x.votes)
        for k in ('activity','bid','ask')[:12-n]:
            v[k]='N'
        assert panel(replace(x,votes=tuple(v.items())),btc)==('flag' if n>=10 else 'below',n)
    w=replace(c,ages=tuple(a+1 if a in (390,990) else a for a in c.ages))
    veto=replace(x,votes=(('risk','Y'),('liquidity','N'))+x.votes[2:])
    assert panel(w,btc)==('wait',10) and panel(veto,btc)==('veto',11)
    cases=[
        ([x],[],('XUSDT','XUSDT')),([c],[],('absent','XUSDC')),
        ([x,c],[],('nonprimary','XUSDC')),([x,w],[],('nonprimary','no_flag')),
        ([veto,replace(c,volume=c.volume-1)],[],('veto','no_flag')),
        ([replace(x,age=121)],[],('unavailable','no_flag')),
        ([replace(x,age=120)],[],('XUSDT','XUSDT')),
        ([replace(x,receipt=1)],[],('unavailable','no_flag')),
        ([x],None,('XUSDT','unknown')),(None,[y],('unknown','unknown')),
        ([x,x],[],('unknown','unknown')),([x],[y],('XUSDT','XUSDT')),
        ([x],[replace(y,volume=y.volume+1)],('XUSDT','YUSDT')),
        ([replace(x,votes=x.votes[:-1])],[],('unknown','unknown'))]
    for a,b,expected in cases:
        assert freeze(a,b,btc)==expected
    assert freeze([x],[y],{'USDT':121})==('wait','no_flag')
    bars=[('XUSDT',h*H,101 if h==7 else 100,(h+1)*H+120,1) for h in range(1,8)]
    end=8*H+120
    assert mark('XUSDT',bars,end)==4893
    assert mark('XUSDT',bars,end-1)=='pending'
    assert mark('XUSDT',bars[:-1]+[('XUSDC',7*H,99,end,1)],end)=='missing'
    assert mark('XUSDT',bars+[('XUSDT',7*H,99,end,1)],end)=='conflict'
    assert mark('XUSDT',bars[:-1]+[('XUSDT',7*H,101,end+1,1)],end+1)=='missing'
    print('Passed 14 roster cases, 9 to 12 scores, veto, WAIT, shared BTC and 5 mark tests.')
