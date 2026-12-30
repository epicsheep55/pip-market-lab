"""Bind same-date investment comparisons and separately labelled research examples."""
import math,sys
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
from package import Report,need
def dataset(p):
    pins=p.obj(D/'Inputs.json')
    for k,h in pins.items():p.read(k,h)
    study=p.obj('teams/chart_data/Panel.json')['studies'];r=p.obj('teams/chart_data/Release.json')
    need([s['id']for s in study]==[254,256,241,257,266,251,240] and r['sha256']['Panel.json']==pins['teams/chart_data/Panel.json'],'panels')
    allrows=0;total=0
    for s in study:
        n=len(s['dates'])
        seq=[(2026*12+6-k)for k in range(n,0,-1)]
        dates=['%04d-%02d'%(v//12,1+v%12)for v in seq]
        need(s['initial']==40000 and dates==s['dates'] and 78<=n<=126,'clock')
        keys=set()
        for t in s['series']:
            need(t['key'] not in keys and len(t['values'])==n and 0<=t['drop']<=1 and t['fees']>=0 and t['closures']>=0,'series')
            need(all(0<v<5000000 and math.isfinite(v) for v in t['values']),'marks')
            if t['key']=='cash':need(all(v==40000 for v in t['values']),'cash')
            keys.add(t['key']);allrows+=1;total+=n
        need('cash'in keys and len(keys)>=2,'benchmark')
    need(total==r['month_ends']==6696 and allrows==r['series']==62,'size')
    h=p.obj('opportunities/Hurdles.json');need(h['executable'] is False,'no trading')
    need(len(h['allocations'])==16 and len(h['growing'])==5,'targets')
    for a in h['allocations']:
        z=float(a['liquid_strategy']);q=float(a['illiquid'])
        need(z+q+float(a['protected'])==40000 and z>0,'shared capital')
        need(abs((48000+q)/z*100-float(a['need_for_liquid_end_pct']))<.000001,'cash')
    scan=p.obj('teams/parallel_pilot/Hub.json');x=scan['historical'];g=scan['synthetic'];d=p.obj('teams/dex_compare/Observed.json')
    u=x['reported_upstream']
    need(scan['research_only'] and x['realized_net_micro'] is None and g['speed_test_passed'] is False,'status')
    need(d['exact']==x['local']['input']==20 and d['transaction_directions']['m5']['none']==19 and d['market_times_verified']==0,'cross')
    need(u['raw_pools']==2000 and u['unique_mints']==429 and u['eligible_pools']==482 and u['total_ms']==5216,'directory')
    need(x['local']['requests']==6 and x['local']['comparable']==x['orders']==x['completed_sales']==0,'work')
    need(g['local']['input']==20000 and g['median_ms']['serial']<g['median_ms']['parallel'],'synthetic')
    b=p.obj('teams/creative_contributions/strongest/Result.json')['cases']
    examples={k:{field:v[field]for field in ('start','end','all_earned_over_114','average_gain','deposits','external_spent','available_shortfall','final_cash','drawdown','allocated') if field in v}for k,v in b.items()}
    need(b['original']['deposits']==120000 and b['original']['external_spent']==108000,'contributions')
    source=p.obj('teams/profit_review/REV5/Reference.json','40bc54080f33c3d1c5718fe027cc95538bf173ffd0b221fae1fb25d0543ccf9c')['small']
    tiny={k:float(source[slot+'/lot']['cash'])for k,slot in zip(('sBase','sHigh','sLater','sLaterHigh'),('prior/10','prior/40','all/10','all/40'),strict=True)}
    need([round(x,2)for x in tiny.values()]==[8.19,7.28,8.07,7.11],'aligned periods')
    return dict(studies=study,small=tiny,allocated=h['allocations'],larger=h['growing'],examples=examples)
if __name__=='__main__':Report(D,'Explore',dataset).run(sys.argv[1:])
