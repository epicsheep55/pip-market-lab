"""Frozen corroboration and alternate-choice rules. No outcome or account results."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prepare_v2 import *
KEYS=('weekly','confirmed','plurality')
PERIODS={'early':EARLY,'later':LATER,'recent':(v.epoch('2026-08-01'),LATER[1])}
def source_pins():
    assert pins()==data(DIR/'Setup-v2.json')
    assert hashed(DIR/'Inputs.json')=='9852d7e55b6d38e5ea3ee70e717902ee60f289360ff3e770f4630a3f3068a5a3'
    assert data(DIR/'Inputs.json')['predictions']==hashed(DIR/'Earlier.csv')
    return {p.name:hashed(p) for p in (DIR/'decide.py',DIR/'Inputs.json',DIR/'Setup-v2.json',DIR/'Plan.md')}
def select(weekly,other):
    assert len(other)==8 and all(symbol in ('',*v.TICKERS) for symbol in (weekly,*other))
    acc=Counter(x for x in (weekly,*other)if x)
    top=max(acc.values(),default=0)
    elected=[x for x,total in acc.items() if total==top and total>=2]
    return weekly if weekly and weekly in other else '',elected[0] if len(elected)==1 else ''
def sample():
    assert select('BTC',['SOL','SOL','ETH','ETH','','','',''])==('','')
    assert select('BTC',['SOL','SOL','BTC','BTC','','','',''])==('BTC','BTC')
    assert select('BTC',['SOL','SOL','BTC','SOL','','','',''])==('BTC','SOL')
    assert select('BTC',['SOL','ETH','','','','','',''])==('','')
    assert select('',['SOL','SOL','','','','','',''])==('','SOL')
    assert select('',['','','','','','','',''])==('','')
    assert select('BTC',['BTC','','','','','','',''])==('BTC','BTC')
    assert select('BTC',['SOL','SOL','BTC','','','','',''])==('BTC','')
def choices(schedules,period):
    keys=sorted(k for k in schedules if k.startswith('ideas/'))
    filtered=sorted(k for k in schedules if k not in keys and k!='original')
    dates=calendar(PERIODS[period])
    assert len(keys)==8 and WEEK in filtered and all(list(vv)==dates for vv in schedules.values())
    assert len(filtered)==(16 if period=='later'else 1)
    by={k:{}for k in KEYS}
    joint=Counter()
    tallies={16:Counter(),15:Counter()}
    for t in dates:
        weekly=schedules[WEEK][t]
        orig=schedules['original'][t]
        assert all(schedules[k][t]in ('',orig)for k in filtered)
        alternatives=[schedules[k][t]for k in keys]
        confirmed,group=select(weekly,alternatives)
        for k,s in zip(KEYS,[weekly,confirmed,group],strict=True):by[k][t]=s
        joint['all']+=1
        if orig:joint['root']+=1
        if weekly:joint['weekly']+=1
        if confirmed:joint['confirmed']+=1
        if group:
            joint['plurality']+=1
            if group!=weekly:joint['different_from_weekly']+=1
            if group!=orig:joint['different_from_original']+=1
        if period=='later':
            for total in tallies:
                filters=[k for k in filtered if total==16 or k!=PEER]
                assert len(filters)==total
                high=sum(bool(schedules[k][t]) for k in filters)>=10
                if high:
                    assert orig
                    tallies[total]['ten']+=1
                    if orig not in alternatives:tallies[total]['no_other_selector']+=1
    return by,dict(counts=dict(joint),inherited=tallies if period=='later'else {})
def main(save):
    assert source_pins()==data(DIR/'Choice-method.json')
    sample()
    report={}
    listing=[]
    example=None
    for period,path in (('early',DIR/'Earlier.csv'),('later',HERE/'Nominations.csv')):
        by,rec=choices(raw(path),period)
        report[period]=rec
        for t in calendar(PERIODS[period]):
            listing.append(dict(period=period,decision_utc=t,**{k:by[k][t] for k in KEYS}))
        if period=='later':example=output({k:by[k]for k in KEYS[1:]})
    known,_=review.choices.index()
    proposed=review.choices.parse(example,known)
    audit=review.pairs(proposed,known)
    assert set(audit)==set(KEYS[1:])
    p=keep(DIR/'Choices.csv',table(listing),save)
    print(report,audit)
    print(keep(DIR/'Choices.json',pack(dict(method=hashed(DIR/'Choice-method.json'),counts=report,screen=audit,lists=p)),save))
if __name__=='__main__':
    cmd,=sys.argv[1:]
    if cmd=='seal':print(keep(DIR/'Choice-method.json',pack(source_pins()),True))
    elif cmd in ('save','verify'):main(cmd=='save')
    else:raise SystemExit('seal, save, verify')
