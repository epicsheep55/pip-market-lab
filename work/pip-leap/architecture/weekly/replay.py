"""Offline validation on the two normalized panels, from this folder only."""
from diagnose import *
import csv,io

def make_data(o,x,z,diag):
    data={}
    buffer=io.StringIO(newline='')
    writer=csv.writer(buffer,lineterminator='\n')
    writer.writerow(['group','scheduled_week','start_utc','end_utc','half','status','reason','winner_a','winner_b','repeat_a','repeat_b','entry_a','entry_b','exit_a','exit_b','gain_a_usd','gain_b_usd','follow_usd','skip_usd','random_expected_usd'])
    for n,symbols in SYMBOLS.items():
        panel=x['panels'][n];mods=panel['models'];w=[];d=diag[n]
        core={k:{r:v[r]for r in ['n','base','remaining','skips','expected','excess']}for k,v in mods['primary'].items()}
        for row in panel['events']:
            i=row['index']
            dates=[o['dates'][j][:10] for j in (i,i+1)]
            prices=[];a=b=c=None;assets=row.get('pair',['','']);why=''
            if row['state']=='complete':
                values=row['profits']['primary']
                a=sum(values)/2
                b=sum(v for v,skip in zip(values,row['skips'])if not skip)/2
                c=a*(1-sum(row['skips'])/2)
                prices=[*map(int,row['skips']),*row['entries'],*row['ends'],*['%.7f'%(v/1e6)for v in [*values,a,b,c]]]
            elif row['state']=='missing_price':
                why='The WIF sale price was missing.'
            else:
                why='Ranking history incomplete on '+', '.join(o['dates'][q][:10]for q in row['gaps'])+'.'
            w.append(dict(date=dates[0],end=dates[1],assets=assets,repeat=row.get('skips'),gain=row.get('profits',{}).get('primary'),all=a,skip=b,reason=why))
            writer.writerow([n,i-2,*[s+'T01:00:00Z'for s in dates],row['half'],row['state'],why,*assets,*(prices or ['']*11)])
        check(len(w)==74)
        for metric,col in [('all','base'),('skip','remaining')]:
            check(isclose(mean(y[metric]for y in w if y[metric]is not None),core['all'][col]),metric)
        data[n]=dict(symbols=symbols,core=core,weeks=w,muted=d['muted'],exact=d['test']['exact'],
                    raw=mods['raw']['all']['base'],stress=mods['stress']['all']['base'],
                    hold=z['sensitivity'][n]['primary']['common_hold'])
    return data,buffer.getvalue().encode('utf-8-sig')
def proof():
    for line in (HERE/'SHA256SUMS.txt').read_text().splitlines():
        h,n=line.split(maxsplit=1)
        check(Path(n).name==n and digest(HERE/n)==h,'kit integrity')
    o,x,z,diag=readall(HERE,HERE)
    data,table=make_data(o,x,z,diag)
    check(table==(HERE/'Weeks.csv').read_bytes())
    check(data==json.loads((HERE/'Reader.json').read_bytes()))
    print(z['checks'],'cross-checks. Both studies reconstructed. All 148 scheduled weeks verified.')
if __name__=='__main__':proof()
