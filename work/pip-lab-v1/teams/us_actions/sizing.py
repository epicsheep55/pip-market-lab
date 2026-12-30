"""Independent secondary case. No quote fetch or dividend assumptions."""
import sys, csv, io, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import D, buy, HERE, output, guard, sha
from sessions import dates, endpoints
def generate():
    base=HERE.parent/'companies'
    data=(base/'DecemberInputs.json').read_bytes()
    check=(base/'critic'/'Secondary.csv').read_bytes()
    guard(sha(data)=='821a0e64386a29e7cba06cd2ddb6b869dc7484d5068d931b1f512457072ad3e3','SEC 1')
    guard(sha(check)=='c30c424ed4877d1c742a8de5f73136692eaac9f20b5582805a218387342d71ee','SEC 2')
    seen={(v['close'],v['symbol']):v for v in csv.DictReader(io.StringIO(check.decode()))}
    series=dates()
    ends={series[t].isoformat()for t in endpoints(series)}
    result=io.StringIO()
    table=csv.writer(result,lineterminator='\n')
    table.writerow('day,symbol,price,bp,budget,shares,cost,residual,next_total,one_share'.split(','))
    for source in json.loads(data):
        k=(source['close_day'],source['symbol'])
        pair=seen.pop(k)
        price=D(source['reported_price'])
        guard(k[0]in ends and k[0]<source['publication'] and k[1]in ('NVDA','GOOGL'),'observation')
        guard(price*100==D(pair['other_cents'])==D(pair['Citi_cents']) and pair['Citi_reference']==source['reference'],'cross-check')
        for bp in (5,20):
            for budget in map(D,('4000','0.80','8')):
                rate=D(bp)/10000
                shares,cost=buy(budget,price,rate)
                additional=(shares+1)*price*(1+rate)+1
                guard(0<=cost<=budget<additional and (shares>0)==(cost>0),'whole share boundary')
                table.writerow([*k,price,bp,budget,shares,cost,budget-cost,additional,price*(1+rate)+1])
    guard(not seen and len(result.getvalue().splitlines())==25,'coverage')
    return result.getvalue().encode('ascii')
if __name__=='__main__':
    guard(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'runtime')
    result=generate()
    print(output(HERE/'EntryOnly.csv',result))
    print(result.decode())
