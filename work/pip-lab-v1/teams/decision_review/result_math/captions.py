"""Before/after first panel wording against strict public rows. Amounts in micro-USDC."""
from pathlib import Path
import sys,json,re

assert __debug__ and sys.version_info[:2]==(3,12)
root=Path(__file__).resolve().parent
teams=root.parents[1]
def read(p):
    return json.loads(p.read_text(encoding='utf-8'))

for tag in sys.argv[1:]:
    assert re.fullmatch('[0-9a-f]{12}',tag)
    views=read(root/f'Pools-{tag}.json')
    ledgers=read(root/f'Controls-{tag}.json')['ledgers']
    baseline=tag=='893d5b5a5415'
    report={'panel':tag,'timing':[],'singular':[],'negative_sales':{},'warnings':[],'errors':[]}
    for v in views['views']:
        clock,setup,fee,method=v['state']
        key='/'.join(v['state'])
        study='creative_pools' if clock in ('00:10','23:20') else 'pools_later'
        part='opening' if clock[:2]=='00' else 'late'
        data=read(teams/study/'verify'/f'{part}.json')['data']['portfolios']
        selected,=[p for p in data if p['coverage']=='strict' and p['setup']==setup and
                   p['cut']==int(fee) and p['policy']==method]
        for slot,line,t in zip(selected['slots'],v['lanes'],ledgers[key]['trades'],strict=True):
            assert slot['rank']==t['rank']
            assert abs(float(line['end'][:-1])*15/100-t['end'])<0.0001
            if slot['outcome']!='sold':continue
            net=slot['gross_usd']-slot['exit_fee']
            assert net-slot['basis']==t['net']
            if net<0:
                report['negative_sales'][key]=dict(rank=slot['rank'],gross=slot['gross_usd'],
                    fee=slot['exit_fee'],receipt=net,basis=slot['basis'],change=t['net'])
        if method=='separate':
            report['timing'].append(key)
            if 'two one-minute windows later (61–179 seconds)' not in v['timing']:
                report['errors'].append([key,'elapsed time wording'])
        if ledgers[key]['wins']==1:
            report['singular'].append(key)
            if '1 win in ' not in v['slip'][2]:report['errors'].append([key,'win grammar'])
        if 'A sale fee exceeded its proceeds.' in v['slip'][4]:report['warnings'].append(key)
        if (key in report['warnings'])!=(key in report['negative_sales']):
            report['errors'].append([key,'negative sale warning'])
    example=report['negative_sales']['23:43/reuse/75/clock']
    assert example['change']==-627696
    report['example']='lost 62.7696¢ on a 62¢ stake in pick 3' in views['notes'][0]
    assert len(report['negative_sales'])==6 and len(report['singular'])==6 and len(report['timing'])==16
    assert len(report['errors'])==(28 if baseline else 0)
    assert report['example']!=baseline
    target=root/f'Captions-{tag}.json'
    if not target.exists():
        with target.open('x',encoding='utf-8') as out:json.dump(report,out,indent=2,ensure_ascii=False)
    assert report==read(target)
    print(tag,'expected fee warnings',len(report['negative_sales']),'found',len(report['warnings']),
          'caption differences',len(report['errors']))
