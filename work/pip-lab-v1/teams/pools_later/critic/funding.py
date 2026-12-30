"""Isolated price-cache checks and derived dollar limits for the shifted clocks."""
from datetime import datetime,timezone
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
import csv, hashlib, io, json, sys, zipfile
from itertools import product
from pathlib import Path

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
sys.path.insert(0,str(HERE))
from clock import put


def load(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


assert digest((HERE.parent/'Plan.md').read_bytes())=='13a45beca3fdf57e208e0f0696798fa0e2a21dab66a9338a27f120f0d5e8ee6a'
USD=D('.000001')
P=D('.62')
C=D('.80')


def up(v):
    return v.quantize(USD,rounding=ROUND_CEILING)


def fmt(v):
    return format(v,'f')


def load_prices():
    saved=load(LAB/'pump_trial/Marks.json')
    late=load(LAB/'pump_trial/Design.json')
    early=load(LAB/'opening_trial/Design.json')
    cache=LAB.parents[1]/'tmp/pip63-sample'
    name='SOLUSDC-1m-2026-10-15.zip'
    data=(cache/name).read_bytes()
    check=(cache/(name+'.CHECKSUM')).read_bytes()
    assert digest((LAB/'pump_trial/Marks.json').read_bytes())==late['usd']
    assert digest(data)==early['price_source']==saved['archive']
    assert digest(check)==saved['checksum']
    assert check.decode('ascii').split()==[digest(data),name]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.namelist()==[name[:-4]+'.csv'] and z.testzip() is None
        raw=z.read(z.namelist()[0])
    assert digest(raw)==saved['contents']
    base=int(datetime(2026,10,15,tzinfo=timezone.utc).timestamp())*10**6
    prices={}
    for i,row in enumerate(csv.reader(io.StringIO(raw.decode('ascii')), strict=True)):
        start=base+i*60_000_000
        assert len(row)==12 and int(row[0])==start and int(row[6])+1==start+60_000_000
        o,h,l,c=map(D,row[1:5])
        assert 0<l<=min(o,c)<=max(o,c)<=h
        if int(row[8])>0 and D(row[5])>0:
            prices[i]=c
    assert i==1439 and saved['rows']==1440
    return prices


def costs(v,units):
    dollar=up(units*v/10**9)
    # Independent whole-number upward conversion at the same USD mark.
    assert v*10**6==int(v*10**6)
    assert int(dollar*10**6)==(units*int(v*10**6)+10**9-1)//10**9
    return dollar


def trial(v,rate):
    fee=costs(v,50_000)
    bridge=costs(v,rate*(165+128))
    targets=[costs(v,rate*(size+128)) for size in (165,170)]
    def apply(sizes,existing):
        spend=D(0)
        purchases=deposits=0
        for typ in sizes:
            target=targets[typ]
            reserve=P+2*fee+target+(0 if existing else bridge)
            if reserve>C or spend+reserve>D(8):
                continue
            spend+=reserve
            purchases+=1
            deposits+=int(not existing)
            existing=True
        return purchases,deposits,spend
    booked=[]
    for seq in product((0,1), repeat=3):
        n,shared,spend=apply(seq,False)
        assert (n,shared)==((0,0) if rate==5080 else (3,1))
        assert apply(seq,True)[:2]==(3,0)
        booked.append(spend)
    return dict(bridge_deposit_usd=fmt(bridge),
                first_with_small_usd=fmt(P+2*fee+bridge+targets[0]),
                first_with_extended_usd=fmt(P+2*fee+bridge+targets[1]),
                target_only_small_usd=fmt(P+2*fee+targets[0]),
                target_only_extended_usd=fmt(P+2*fee+targets[1]),
                hypothetical_new_setup_accepted=n, shared_debits=shared,
                minimum_three_reservations_accepted_usd=fmt(min(booked)),
                maximum_three_reservations_accepted_usd=fmt(max(booked)))


def inspect(prices,begin):
    marks=[prices[i] for i in range(begin,begin+16)]
    assert len(marks)==16
    v=marks[0]
    fee=D(50_000)*v/10**9
    upper=D('.97')*P-fee
    allowed=up(upper/D('.85'))-USD
    assert D('.85')*allowed<upper<=D('.85')*(allowed+USD)
    necessary=up(P*D('.95')+2*fee)
    separate=P*D('.95')+2*up(fee)
    public=P*D('.95')+2*fee.quantize(D('.0001'),rounding=ROUND_CEILING)
    hypothetical=costs(v,5_050_000)
    assert D('.4')+hypothetical>C
    assert necessary<=separate<=public
    bound={}
    for setup,units in [('reuse',0),('target_december',2575*(165+128)),
                        ('target_october',5080*(165+128))]:
        bound[setup]=upper>D('.85')*(P+fee+units*v/10**9)
    assert bound==dict(reuse=True,target_december=False,target_october=False)
    # Passive sale at the scheduled final window with no fees.
    lamports=(P*10**9/v).to_integral_value(rounding=ROUND_FLOOR)
    passive=(lamports*marks[-1]/10**9).quantize(USD,rounding=ROUND_FLOOR)-P
    return dict(network_entry_usd=fmt(up(fee)),admitted=0,cash_usd='8.000000',
                required_floor_usd=fmt(D('.40')+hypothetical),
                required_old_floor_usd=fmt(D('.42')+hypothetical),
                required_ticket_usd=fmt(P+hypothetical),
                first_possible_stop_max_debit_usd=fmt(allowed),possible_stop=bound,
                reverse_minimum_usd=fmt(necessary), reverse_each_fee_rounded_usd=fmt(separate),
                public_minimum_usd=fmt(public), strict_reuse_reserve_usd=fmt(P+2*up(fee)),
                October=trial(v,5080),December=trial(v,2575),
                fee_free_passive_change_usd=fmt(passive),
                network_charges_usd=[fmt(costs(m,50_000)) for m in marks])


if __name__=='__main__':
    tape=load_prices()
    times=load(HERE/'Clocks.json')
    results={}
    for period,minute in [('opening',32),('late',23*60+42)]:
        first,last=(times[period][k+'_sol_minute'] for k in ('first','last'))
        assert [first,last]==['%02d:%02d:00'%divmod(m,60) for m in [minute,minute+15]]
        results[period]=inspect(tape,minute)
    put('Funding.json',results)
    print('Checked source and all required SOL conversion minutes.')
