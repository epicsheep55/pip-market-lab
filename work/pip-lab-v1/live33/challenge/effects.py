"""PIP-470. Exact, signed contrasts. Signal source is the first index."""
from fractions import Fraction as Q
from decimal import Decimal as D, localcontext

def effects(kk,kb,bk,bb):
    if any(type(x) not in (Q,D,str,int) for x in (kk,kb,bk,bb)):
        raise ValueError('Withhold if inputs are incomplete or inexact')
    a,b,c,d=map(Q,(kk,kb,bk,bb))
    signal_k,signal_b=a-c,b-d
    execution_k,execution_b=a-b,c-d
    signal=(signal_k+signal_b)/2
    execution=(execution_k+execution_b)/2
    interaction=signal_k-signal_b
    assert signal+execution==a-d
    assert signal_k+execution_b==execution_k+signal_b==a-d
    assert interaction==execution_k-execution_b
    return dict(signal_k=signal_k,signal_b=signal_b,execution_k=execution_k,execution_b=execution_b,
                signal_average=signal,execution_average=execution,interaction=interaction,diagonal=a-d)

def direction(v):
    return 'positive' if v>0 else 'negative' if v<0 else 'tie'

def exact(q):
    q=Q(q)
    with localcontext() as c:
        c.prec=64
        x=D(q.numerator)/D(q.denominator)
        if Q(x)!=q:
            raise ValueError('non-terminating decimal')
        return format(x,'f')
