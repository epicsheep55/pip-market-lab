"""Fictitious short examples. All timestamps use hours, independent of the market archives."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from day import *
from types import SimpleNamespace as NS
rule=NS(tick=D('.0001'),minimum=D('.01'),maximum=D('100'),step=D('.01'),
        min_funds=D('0.05'),quote_min=D('0.05'),quote_max=D('100'))
H=v.H
def hour(level,low=None,opening=None):
    return NS(o=D(opening or level),c=D(level),l=D(low or level))
def model():
    return {i*H:hour('1.10') for i in range(100)}
first=(v.iso(0),v.iso(DAY),'time',D('.6'),D('1'),D('1.0989'),D('.6006'),D('.65868066'),D('.05808066'),D('.06'))
def run(b,n=95,t=first):
    log=[]
    res=further(b,rule,D(0),t,n*H,log)
    return res,[r['action']for r in log]
def check():
    assert run(model())[1]==['extend','flat_or_down']
    assert run(model(),48)==(first,['horizon'])
    assert run(model(),49)[1]==['extend','horizon']
    b=model()
    b[23*H]=hour('1.50')
    b[22*H]=hour('1.002')
    assert run(b)==(first,['flat_or_down'])
    b[22*H]=hour('1.10')
    b[23*H]=hour('.94')
    assert run(b)[1]==['extend','flat_or_down']
    b[DAY]=hour('.9','.7','.75')
    a,c=run(b)
    assert c==['extend'] and a[1:3]==(v.iso(DAY),'stop') and a[5]==D('.7492')
    b[DAY]=hour('1.1','.85','1.2')
    a,c=run(b)
    assert a[2]=='stop' and a[5]==D('.8491')
    b=model()
    b[46*H]=hour('1.2')
    b[70*H]=hour('1.35')
    b[72*H]=hour('1.30','.7','1.45')
    a,c=run(b)
    assert c==['extend','extend','horizon'] and a[2]=='time' and a[5]==D('1.4485')
    b.pop(38*H)
    try:run(b)
    except Absent as e:assert e.debit==D('.6006') and e.what=='extra_hold'
    else:raise AssertionError
    b=model()
    b[36*H]=hour('.02')
    try:run(b)
    except Absent as e:assert e.debit==D('.6006') and e.what=='sale'
    else:raise AssertionError
    b[36*H]=hour('200')
    try:run(b)
    except Absent as e:assert e.debit==D('.6006') and e.what=='extra_mark'
    else:raise AssertionError
    b=model()
    del b[48*H]
    try:run(b)
    except Absent as e:assert e.debit==D('.6006') and e.what=='final_open'
    else:raise AssertionError
    t=list(first)
    t[1:3]=[v.iso(23*H),'stop']
    assert run({},t=tuple(t))==(tuple(t),[])
    print('13 synthetic checks passed')
if __name__=='__main__':check()
