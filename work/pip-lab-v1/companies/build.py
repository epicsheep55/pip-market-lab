import io,csv,sys
from pathlib import Path
from decimal import Decimal as D
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F.parent/'explore'))
from package import Report,need
from collections import defaultdict
def c(x):return int(round(D(x)*100))
def bind(p):
    p.read(F/'Plan.md')
    a=F.parent/'teams'/'company_only';g=a/'results'
    p.read(a/'Plan.md','170ad2f7b69dfd5d30fda590c271bd808c3e71e01c7e6595fb95706f0fc30d20')
    e=p.obj(g/'Evidence.json','542f8be59dab6db9fcc29ec979dc4a08697370fbb7e47897f0cc1b6a8e9904a9')
    m=p.obj(a/'independent'/'Match.json','3146f77269c983a5790a4d7ec589ebf1fefe69a0cbc2adf4b3ebb39023df82e3')
    h=p.obj(a/'independent'/'Confirmed.json','17af287c69e202aeec48320f9ec7832483503eda6b6b7797c385d021beda48ea')
    p.read(a/'Seal.json',e['seal'])
    need(m['discrepancies']=={}and m['rows']['Accounts']==5060 and m['rows']['Months']==2772 and h['checked']['Challenge']==84 and not e['missing_selected'],'reviews')
    def rows(n,d=None):
        b=p.read(g/(n+'.csv'),d or e['csv_sha256'][n])
        r=list(csv.DictReader(io.StringIO(b.decode('ascii'))))
        need(len(r)==(84 if d else e['counts'][n]),n+' incomplete')
        return r
    names=('drift','resize','drift_no_named','resize_no_named','drift_no_best','resize_no_best','broad','first','named','qqq','cash')
    season=[str(2016+i//12)+'-'+str(i%12+1).zfill(2)for i in range(126)]
    table={key+'|'+cost:dict(annual=[],a12=[],a16=[],trend=[])for key in names for cost in ['standard','stress']}
    def key(r):return table[r['strategy']+'|'+r['cost']]
    for v in rows('Small'):
        need(c(v['cash'])==800 and not int(v['buys']),'small')
    for v in rows('Accounts'):
        n=int(v['months']);bag=key(v)
        k=season.index(v['start'])
        need(season[k+n-1]==v['end']and abs(D(v['cash'])-D(v['net'])-40000)<D('.000002'),'dates')
        x=[c(v['cash']),c(v['fees']),int(v['loss_months']),int(v['goal_months']),int(round(D(v['drawdown'])*10000)),
           int(v['closures']),v['worst_month'],c(v['worst_net'])]
        if n in (12,16):
            passed=int(D(v['cash'])>=40000+4000*n)
            need(passed==int(x[0]>=4000000+400000*n),'rounding')
            bag['a'+str(n)].append([k,*x,passed])
        elif n==126:
            need('full'not in bag,'duplicate')
            bag['full']=[*x,v['peak_date'],v['trough_date'],int(round(D(v['max_weight'])*10000)),v['max_name'],v['max_date']]
        else:bag['annual'].append([k,n,*x])
    for v in rows('Months'):
        li=key(v)['trend']
        need(v['month']==season[len(li)] and c(v['opening'])==(li[-1][0]if li else 4000000),'continuous')
        li.append([c(v['closing']),c(v['net']),c(v['fees']),c(v['daily_min']),c(v['daily_max'])])
    for tag,b in table.items():
        for n in [12,16]:
            seq=b['a'+str(n)]
            seq.sort()
            need([r[0]for r in seq]==list(range(127-n)),'months')
            need(seq[0][1]==b['trend'][n-1][0],'fresh')
        need(len(b['trend'])==126 and b['trend'][-1][0]==b['full'][0],'finish')
        need(sorted((r[0],r[1])for r in b['annual'])==[(0,60),(60,66),(120,6)],'splits')
    opp=table['drift|standard']
    need(not any(row[-1]for row in opp['a12'])and [r[0]for r in opp['a16']if r[-1]]==[110],'sole 16m')
    signal={}
    for v in rows('Signals'):
        k=v['year']+'|'+v['group']
        need(k not in signal and len(set(v['top'].split('+')))==5,'group')
        signal[k]=[v['top'].split('+'),int(v['eligible']),v['effective']]
    diag=[]
    for v in rows('Challenge','e8cf253845b653a8f5febed430a45bd823606f514d8cf4d1890f476695a1a326'):
        if v['strategy']=='drift' and v['cost']=='standard'and v['start']=='2025-03' and v['months']=='16':
            need(c(v['baseline'])==opp['a16'][-1][1],'offset')
            diag.append([v['removed'].replace(':',' '),c(v['cash'])])
    need(len(diag)==10 and sum(t[1]<10400000 for t in diag)==6,'deletions')
    return dict(grid=table,dates=season,picks=signal,effects=sorted(diag,key=lambda x:x[1]))
if __name__=='__main__':Report(F,'Companies',bind).run(sys.argv[1:])
