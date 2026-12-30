"""Private study. The receipt is single-use and this collector never repeats a request."""
from pathlib import Path
import datetime, hashlib, json, sys, urllib.request, urllib.error, re
assert sys.version_info[:2] == (3,12)
ROOT = Path(__file__).resolve().parent
def now():
    return datetime.datetime.now(datetime.UTC).isoformat()
def sha(data):
    return hashlib.sha256(data).hexdigest()
def save(path, value):
    with (ROOT/path).open('x',encoding='utf-8',newline='\n') as f:
        json.dump(value, f, ensure_ascii=False, sort_keys=True,indent=2)
        f.write('\n')
def selected(row, keys):
    return {key:row[key] for key in keys.split() if key in row}
def target(symbol):
    return symbol.replace('XBT','BTC').replace('-','').replace('/','') in {x+'USDT' for x in 'BNB BTC ETH SOL TAO XRP ZEC'.split()}
def project(name,data,kraken):
    if name.startswith('kucoin'):
        if data.get('code')!='200000':
            return {'failure':'application status','code':re.sub('[^0-9]','',str(data.get('code')))[:12]}
        payload=data['data']
        if name=='kucoin_rules':
            return {'total':len(payload),'items':[x for x in payload if target(x.get('symbol',''))]}
        if name=='kucoin_quotes':
            return {'time':payload.get('time'),'total':len(payload['ticker']),'items':[selected(x,'symbol symbolName buy sell bestBidSize bestAskSize last takerFeeRate takerCoefficient') for x in payload['ticker'] if target(x.get('symbol',''))]}
        if name=='kucoin_usdt':
            return {'currency':payload['currency'],'items':[selected(x,'chainId chainName withdrawalMinSize withdrawMinSize depositMinSize withdrawFeeRate withdrawalMinFee withdrawMinFee withdrawPrecision isWithdrawEnabled isDepositEnabled needTag maxDeposit depositFeeRate depositMinFee') for x in payload['chains']]}
    if data.get('error')!=[]:
        return {'failure':'application status','error_count':len(data.get('error',[]))}
    payload=data['result']
    if name=='kraken_rules':
        return {'total':len(payload),'items':{k:v for k,v in payload.items() if target(v.get('altname',k))}}
    if name=='kraken_quotes':
        return {'total':len(payload),'items':{k:selected(v,'a b c') for k,v in payload.items() if k in kraken or target(k)}}
    raise ValueError()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None
def capture(name,url,kraken):
    row={'url':url,'start':now(),'method':'GET'}
    try:
        opener=urllib.request.build_opener(NoRedirect())
        req=urllib.request.Request(url,headers={'Accept':'application/json'})
        with opener.open(req,timeout=16) as r:
            body=r.read(30_000_001)
            row.update(status=r.status,date=r.headers.get('Date'),age=r.headers.get('Age'),sha256=sha(body),bytes=len(body))
            if r.status!=200 or len(body)>30_000_000:
                row['failure']='response status or size'
            else:
                row.update(project(name,json.loads(body),kraken))
                if name=='kraken_rules' and not row.get('items'):
                    row['failure']='no pairs available'
    except urllib.error.HTTPError as e:
        row.update(status=e.code,date=e.headers.get('Date'),failure='HTTP error')
        e.close()
    except Exception as e:
        row['failure']=type(e).__name__
    row['end']=now()
    save(name+'.json',row)
    print(name,row.get('status'),row.get('failure'),len(row.get('items',[])),row.get('date'),row['end'])
    return row
def collect():
    files=['Plan.md','collect.py','../price_room/Sales.csv','../price_room/Joint.json','../affordable_path/Evidence.json','../../field/0.json','../../field/1.json','../../Study.md']
    save('Freeze.json',{'at':now(),'version':sys.version,'inputs':{p:sha((ROOT/p).read_bytes()) for p in files}})
    venues=[('kucoin',{'rules':'https://api.kucoin.com/api/v2/symbols','quotes':'https://api.kucoin.com/api/v1/market/allTickers','usdt':'https://api.kucoin.com/api/v3/currencies/USDT'}),
            ('kraken',{'rules':'https://api.kraken.com/0/public/AssetPairs?country_code=IL','quotes':'https://api.kraken.com/0/public/Ticker?pair='})]
    kraken={}
    for venue, requests in venues:
        for kind,url in requests.items():
            name=venue+'_'+kind
            if name=='kraken_quotes':
                assert kraken and all(re.fullmatch('[A-Z]+USDT',v['altname']) for v in kraken.values())
                url+=','.join(sorted(v['altname'] for v in kraken.values()))
            row=capture(name,url,kraken)
            if row.get('failure'):
                break
            if name=='kraken_rules':
                kraken=row['items']
if __name__=='__main__' and sys.argv[1:]==['freeze-and-collect-once']:
    collect()
