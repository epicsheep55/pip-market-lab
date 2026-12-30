"""PIP-132 invented cases only and confirmation of the source digest chain."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import report
import reconstruct as r


def fake(selected,points):
    return dict(group='majors',decision=0,id=1,selected=selected,ticket=620000,next_actual=None,
                comparable=None not in points.values(),
                alternatives=[dict(symbol=s,gross=v,net=v-1 if v is not None else None,
                                   at=86400,reason='time' if v is not None else 'exit_missing')
                              for s,v in points.items()])


def main():
    r.runtime()
    assert sys.argv[1:] in ([],['--seal'])
    before=report.method()
    # Stop is evaluated inside the triggering hour, not one hour later.
    assert r.leg([0,100,110,140],[0,85,90,120],1,2)==('stop',1,.85)
    assert r.leg([0,100,80,0],[0,86,70,0],1,2)==('stop',2,.80)
    assert r.leg([0,100,110,140],[0,86,90,5],1,2)==('time',3,1.4)
    assert r.leg([0,0,110,140],[0,0,90,120],1,2)==('no_entry',1,None)
    assert r.leg([0,100,0,140],[0,86,0,120],1,2)==('held_missing',2,None)
    assert r.leg([0,100,110,0],[0,86,90,0],1,2)==('exit_missing',3,None)
    assert r.values(620000,1)==(0,-8678)
    assert r.values(420000,1)==(0,-7879)
    # Gross sees the rounded entry ratio. Charged proceeds retain the raw binary64 ratio.
    assert r.values(620000,.9999999999999)==(0,-8678)
    assert r.values(500000,1-1e-13)==(0,-8199)
    assert r.values(500000,1)==(0,-8198)
    flat=[0.0]*15
    climbs=flat.copy()
    climbs[1]=climbs[2]=.1
    menu=('A','B','C','D')
    assert r.rank(1,menu,50,[climbs,climbs,flat,flat],menu)=='A'
    assert r.rank(1,menu[:-1],50,[climbs,climbs,flat,None],menu) is None
    a=fake('SOLUSDT',{'SOLUSDT':4,'A':0,'B':0,'C':0})
    b=fake('A',{'SOLUSDT':5,'A':-2,'B':1,'C':-2,'D':-2})
    u=fake('C',{'SOLUSDT':1,'A':3,'B':None,'C':100})
    summary=report.summary([a,b,u])
    assert summary['coverage']['unknown']==1 and summary['coverage']['comparable']==2
    assert summary['coverage']['missing_causes']=={'exit_missing':1}
    assert summary['gross']['all_picks']['sum']=='102'
    assert summary['gross']['matched_picks']['sum']=='2'
    assert summary['gross']['including']['benchmark']['sum']=='1'
    assert summary['gross']['including']['difference']['sum']=='1'
    assert summary['gross']['including']['difference']['median']=='1/2'
    assert summary['gross']['excluding']['difference']['sum']=='3/2'
    assert summary['gross']['excluding']['difference']['median']=='3/4'
    assert summary['net']['excluding']['difference']['signs']==dict(above=1,equal=0,below=1)
    assert report.summary([u])['gross']['including']['difference']['median'] is None
    assert report.summary([])['net']['matched_picks']['sum'] is None
    hold=report.slice_rows([a,b,u],{('majors',1):('artificial',{})},True)
    check=hold['subsets']['all']
    assert check['coverage']['starts']==2 and check['coverage']['comparable']==1
    assert check['gross']['including']['benchmark']['sum']=='0'
    assert check['gross']['excluding']['benchmark']['sum']=='1/2'
    after=report.method()
    assert before==after
    proof=dict(stop_timing=True,all_missing_types=True,rounding=True,exact_means=True,
               no_partial_means=True,no_signal_filter=True,non_SOL_keeps_SOL_peer=True)
    if sys.argv[1:]:
        sha=r.save('Seal.json',dict(method=after,artificial=proof,stage='before peer repricing, original outcomes known'))
        report.confirm(sha)
        print(sha)
    else:
        print('Synthetic checks passed.')


if __name__=='__main__':
    main()
