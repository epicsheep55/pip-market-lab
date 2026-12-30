"""Summarize a validated, closed, four-pool Time Machine study in a separate process."""
from closed_run import archived_reporting
archived_reporting()
from forecast_check import checked
from records import ROOT
from freeze import checksum
import json, math, sys, time

def close(a,b):
    if abs(a-b)>1e-8:raise ValueError('Unreconciled amounts')

def export(stage):
    assert stage in ('fixed-3','fixed')
    data=checked(stage)
    hourly=ROOT/('hourly-'+stage+'.json')
    h=json.loads(hourly.read_bytes())
    assert h['stage']==stage and h['end']==data['end'] and h['start']+3600==data['start']
    assert data['end']<time.time() and h['protocol']==checksum(ROOT/'hourly-frozen.json')
    grp=h['outcomes']['shared8']
    info=dict(stage=stage,summary=checksum(ROOT/('score-'+stage+'.json')),
              source=checksum(hourly),start=h['start'],end=h['end'],forecast_start=data['start'],
              scored=data['cash']['n'],missing=data['cash']['missing'],
              up=data['green']['hits'],wins=data['cash']['hits'],forecasts=data['count'],
              assets=data['cash']['assets'])
    assert data['cash']['n']==data['green']['n'] and info['scored']+info['missing']==data['count']
    assert len(set((o['mint'],o['stamp'])for o in data['reviews']))==data['count']
    for method in ('positive','ranked'):
        z=grp[method]
        legs=[r for r in z['episodes'] if r['state']=='priced']
        assert len(legs)==z['closed'] and z['beginning']==8.0
        assert all(a['until']<=b['at'] for a,b in zip(legs,legs[1:]))
        report=dict(closed=len(legs),unresolved=z['unresolved'],selected=z['selected'],
            net=None,principal=None,returned=None,fees=None,locked=None,ending=None)
        if not z['unresolved']:
            principal=sum(r['principal']for r in legs)/1e6
            returned=sum(r['receipt']for r in legs)/1e6
            fees=sum(r['fee']for r in legs)*62e-9
            locked=sum(r['deposit']for r in legs)*62e-9
            net=returned-principal-fees-locked
            close(fees,z['fees'])
            close(locked,z['locked'])
            close(net,sum(r['net']for r in legs))
            close(net,z['total']or 0)
            close(8+net,z['ending'])
            report.update(net=round(net,8),principal=round(principal,8),returned=round(returned,8),
                          fees=round(fees,8),locked=round(locked,8),ending=round(8+net,8))
        info[method]=report
    dest=ROOT/('night-hourly-'+stage+'.json')
    assert dest.resolve()==dest
    if dest.exists():assert json.loads(dest.read_bytes())==info
    else:
        with dest.open('xb')as f:f.write(json.dumps(info,sort_keys=True,allow_nan=False).encode('ascii'))
    print(stage,checksum(dest))
    print('priced',info['scored'],'unpriced',info['missing'],'favorable',info['up'],'cash gains',info['wins'])
    for k in ('positive','ranked'):print(k,info[k])

if __name__=='__main__':export(sys.argv[1])
