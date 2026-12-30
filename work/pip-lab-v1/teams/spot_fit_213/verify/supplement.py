import sys
from pathlib import Path
from datetime import datetime, UTC
from fractions import Fraction as F
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base))
from study_v2 import read,sha,saved,prepare,venues,down,sealdata
from reference import decimal
files=['../Clarification.md','Grid.json','Summary.json','Seal2.json','Supplement.md','supplement.py']

def report():
    raw=venues(prepare())
    primary=read(base/'Grid.json')
    derived={}
    for name,records in raw.items():
        details={}
        for coin,m in records.items():
            u=F('0.62')
            minimum=down(m.minqty,m.step)
            assert minimum==m.minqty
            upper=u/(minimum*(1+m.fee))
            tick=down(upper,m.tick)
            assert tick*minimum*(1+m.fee)<=u<(tick+m.tick)*minimum*(1+m.fee)
            grid={}
            for cents,r in primary[name][coin].items():
                ticket=F(cents)/100
                left=F(r['left'])
                cost=F(r['cost'])
                assert left+cost==ticket
                loss=F(r['loss'])
                cash_rate=left/ticket
                cap=F('0.001999')*ticket+F('0.000620')
                deployed=F('0.001999')*cost+F('0.000620')
                grid[cents]={'unspent_fraction':decimal(cash_rate,18),'unspent_percent':decimal(cash_rate*100,16),
                              'whole_ok':loss<=cap,'deployed_ok':loss<=deployed,
                              'zero_fee_base_ok':minimum*m.ask<=ticket}
            details[coin]={'price_bound':decimal(upper,16),'tick_price_bound':decimal(tick,10),
                           'zero_fee_price_bound':decimal(u/minimum,16),
                           'cent_grid':grid}
        derived[name]=details
    summary=read(base/'Summary.json')['KuCoin']
    current=[c for c,r in summary['assets'].items() if r['first_ready_cents'] is not None]
    derived['calendar']={}
    for label,rows in summary['calendar'].items():
        by=rows['by_asset_micro']
        count=read(base/'Baseline.json')['archived_schedule'][label]['counts']
        total=sum(by[c] for c in current)
        derived['calendar'][label]={'fit5_change_micro':total,'blocked2_change_micro':sum(by.values())-total,
             'fit5_count':sum(count[c+'USDT'] for c in current),
             'blocked2_count':sum(n for pair,n in count.items() if pair.removesuffix('USDT') not in current)}
    return derived

def lock():
    n=read(base/'Seal2.json')
    n.pop('at')
    assert n==sealdata()
    return {k:sha(base/k) for k in files}

if __name__=='__main__':
    mode=sys.argv[1]
    seal=base/'ExtraSeal.json'
    if mode=='seal':
        saved(seal,{'at':datetime.now(UTC).isoformat(),'sha256':lock()},'save')
    else:
        assert read(seal)['sha256']==lock()
        data=report()
        saved(base/'Extra.json',data,mode)
        print(data['calendar'])
        for name in ('KuCoin','Kraken'):
            for c,x in data[name].items():
                grid=x['cent_grid']
                print(name,c,x['tick_price_bound'],grid['62']['unspent_percent'],*[sum(row[k] for row in grid.values()) for k in ('whole_ok','deployed_ok','zero_fee_base_ok')])
