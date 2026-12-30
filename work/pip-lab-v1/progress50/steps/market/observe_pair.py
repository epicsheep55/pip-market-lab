"""Two separate manually initiated paper visits. No accounts, credentials or trading."""
from pathlib import Path
from decimal import Decimal as D,localcontext,ROUND_CEILING
from datetime import datetime
from email.utils import parsedate_to_datetime
import ast,hashlib,json,math,re,sys,time
from urllib.request import build_opener,Request,HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlencode
F=Path(__file__).resolve().parent
PINS=["ba962a63f772e9b3efbdac7007db0f5169ccd224b8ff7d5b573cb32fae3fa9de","65bd219328552fdcf74684fc7dbf9e5f3994576a5df34920ac2034443c0a8f91","4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae","83678b83912e265007c3c1f578a0df2c2fe1aaacc689190435bee31bb532f1b0","61b3cfe8ee3b1e69c9ae0d1db3b33fd196bd78a57ea3ba6560d1d1e2bc91814d","a6c38d6cca7f9c420d75d6920b59eeca75e3da2fdf62075f091d7ea7ff797761"]
SIZE=F.parent/'size'
WINDOW={k:int(datetime.fromisoformat('2026-12-29T23:'+t+':00+00:00').timestamp())for k,t in ((1,'14'),(2,'19'))}
def digest(p):
    assert p.is_file()and p.resolve()==p
    return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    assert p.resolve()==p and p.is_file()
    return json.loads(p.read_bytes())
def seal():
    assert [digest(p)for p in (F/'Plan.md',SIZE/'Conditional.json',F.parent/'diagnosis/observe.py',F.parent/'sample/first.py',F.parent/'pair.py',F.parent/'limit.py')]==PINS
    assert digest(SIZE/'Agreement.json')=='a20043670282d5b865e52ab9a2fc87ab1ae8cece22a09c1252c3b043c8d92b9d'
seal()
sys.path.insert(0,str(F.parent/'diagnosis'))
import observe as d
sys.path.pop(0)
assert Path(d.__file__).resolve()==F.parent/'diagnosis/observe.py'
f=d.f
m=f.m
S,N=m.STABLE,m.NATIVE
DEX=('Raydium','Raydium CLMM','Raydium CP')
def output(name,obj):
    p=F/name
    assert p.resolve()==p and p.parent==F
    with p.open('xb')as g:g.write((json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8'))
    return digest(p)
def ms():return time.time_ns()//1000000
def age(t,event):
    if not m.number(event,1):return -1
    lag=D(t)-D(str(event))*1000
    if lag<0:return -1
    return int(lag.to_integral_value(rounding=ROUND_CEILING))
def tier(c):
    return {420000:500,620000:750,820000:1000}[m.tier(c)]
def opening(tier_bps,size):
    matches=[a for a in read(SIZE/'Conditional.json')['rows'] if a['capital_cents']==800 and a['tier_bps']==tier_bps and a['size']==size]
    assert len(matches)==2 and {m['bridge']for m in matches}=={0,1}
    assert matches[0]['principal']==matches[1]['principal']
    return matches[0]['principal']if any(t['possible']for t in matches)else None
def encode(i,decision,v,e,previous):
    c=v['evidence']
    a=age(decision,v['at'])
    mg=age(decision,c.get('migration_at'))
    sold,flow=age(decision,c.get('sale_at')),age(decision,c.get('flow_at'))
    recent=bool(m.canonical(c.get('creator'))and c['creator']not in(S,N,c['mint'],c['pair']) and  type(c.get('seller_wallets'))is int and 1<=c['seller_wallets']<=10**9
                and m.number(c.get('sale_at'),1)and m.number(c.get('flow_at'),1)
                and c['sale_at']<=c['flow_at']<=v['at']and 0<=flow<=sold<=120000)
    size=dict(zip(m.PROGRAMS,[165,170])).get(c.get('token_program'),0)
    base={N:'SOL',S:'USDC'}.get(c.get('quote_mint'),'other')
    market=m.sha(m.enc([c['mint'],c['pair']]))
    verified=bool(d.verified(e) and c['mint']not in (S,N)and c['pair']not in (S,N))
    duplicate=market==previous
    eligible=bool(0<=a<=60000 and 0<=mg<=60000 and verified and e['migration']and e['rug']and recent
                  and size and base!='other' and not duplicate)
    return dict(i=i,market=market,age_ms=a,migration_ms=mg,sale_ms=sold,flow_ms=flow,verified=verified,
                migration=e['migration'],rug=e['rug'],macro=e['macro'],veto=e['veto'],tier_bps=tier(c),
                size=size,base=base,recent=recent,duplicate=duplicate,eligible=eligible)
def raw(x):
    if type(x)is str and re.fullmatch('[1-9][0-9]{0,19}',x)and int(x)<2**64:return int(x)
    return None
def impact(x):
    if 'priceImpact'in x:
        v=x['priceImpact']
        if type(v)not in (int,D):return None,'invalid'
        n=D(v);field='points'
    else:
        v=x.get('priceImpactPct')
        if v is None:return None,'missing'
        if type(v)is not str or not 0<len(v)<=40 or not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?',v):
            return None,'invalid'
        with localcontext(prec=48):n=D(v)*100
        field='ratio'
    if not n.is_finite()or len(n.as_tuple().digits)>64 or n.copy_abs()>100 or abs(n.as_tuple().exponent)>400:
        return None,'invalid'
    if field=='points' and x.get('priceImpactPct')is not None:
        mirror,_=impact({'priceImpactPct':x['priceImpactPct']})
        if mirror is None:return None,'invalid'
        with localcontext(prec=150):
            diff=(D(mirror)-n).copy_abs()
        if diff>D('0.000001')or (D(mirror).copy_abs()>1)!=(n.copy_abs()>1)or D(mirror)*n<0:
            return None,'conflict'
    return str(n),field
def paths(x,c,buy,amount,out):
    token,pool=c['mint'],c['pair']
    path=[S,N,token]if c['quote_mint']==N else [S,token]
    if not buy:path=path[::-1]
    legs=x.get('routePlan')
    if type(legs)is not list or len(legs)!=len(path)-1:return False,False,'unsupported_hops'
    if any(type(e)is not dict or type(e.get('swapInfo')) is not dict for e in legs):
        return False,False,'invalid_path'
    fee=x.get('feeBps',0)
    charge=x.get('feeMint')
    plat=x.get('platformFee')
    if type(fee)is not int or not 0<=fee<10000 or (fee and charge not in (path[0],path[-1])):
        return False,False,'invalid_cost'
    if plat is not None and (type(plat)is not dict or type(plat.get('feeBps'))is not int or plat['feeBps']!=fee or plat.get('feeMint',charge)!=charge):
        return False,False,'invalid_cost'
    debit=amount
    charged=False
    sound=True
    for j,item in enumerate(legs):
        leaf=item['swapInfo']
        left,right=path[j:j+2]
        if (type(item.get('bps'))is not int or item['bps']!=10000 or item.get('candidateSwaps')not in(None,[])
            or item.get('percent')is not None and(type(item['percent'])is not int or item['percent']!=100)):
            return False,False,'split_or_partial'
        if (leaf.get('inputMint'),leaf.get('outputMint'))!=(left,right):return False,False,'different_path'
        if token in (left,right):
            if leaf.get('ammKey')!=pool or leaf.get('label')!='Pump.fun Amm':return False,False,'different_pool'
        elif leaf.get('label')not in DEX or not m.canonical(leaf.get('ammKey')) or leaf.get('ammKey')in (*path,pool):
            return False,False,'unsupported_bridge'
        given,credit=raw(leaf.get('inAmount')),raw(leaf.get('outAmount'))
        if j==0 and charge==left and fee:
            charged=True
            debit=amount-amount*fee//10000
        if not given or not credit or given!=debit:sound=False
        debit=credit or 0
    if type(plat)is dict and 'amount' in plat:
        amt=plat['amount']
        if type(amt)is str and re.fullmatch(r'0|[1-9][0-9]{0,19}',amt):amt=int(amt)
        if type(amt)is not int or amt!=(amount if charged else debit)*fee//10000:
            return False,False,'invalid_fee_amount'
    net=debit if charged else debit-debit*fee//10000
    sound=bool(sound and net==out)
    return True,sound,'ok'if sound else'amount_chain'
class UnsafeReply(Exception):pass
class ProviderLimit(Exception):pass
def verify_date(headers,started,ended):
    dates=headers.get_all('Date',[])
    if len(dates)!=1:return False
    try:
        server=parsedate_to_datetime(dates[0])
        if server.tzinfo is None:return False
        at=round(server.timestamp()*1000)
        return started-12000<=at<=ended+1000
    except (ValueError,IndexError,OverflowError,TypeError):return False
def check(x,c,buy,amount):
    if type(x)is not dict:raise ValueError('response')
    if any(x.get(k)not in (None,'')for k in ('transaction','swapTransaction','swapInstruction','swapInstructions','swapTransactions',
              'taker','receiver','payer','instructions','signature','signatures','serializedTransaction','setupInstructions',
              'computeBudgetInstructions','cleanupInstruction','otherInstructions','transactions','messageBytes')):
        raise UnsafeReply()
    for k in ('error','errorCode','errorMessage','message','status','statusCode','code'):
        text=re.sub('[^a-z0-9]','',str(x.get(k,'')).casefold())
        if any(t in text for t in ('429','ratelimit','toomanyrequests','throttl','quotaexceeded')):raise ProviderLimit()
    a,b=(S,c['mint'])if buy else(c['mint'],S)
    src=(x.get('inputMint'),x.get('outputMint'),raw(x.get('inAmount')))==(a,b,amount)
    router=x.get('router')=='metis'and x.get('swapMode')=='ExactIn'and x.get('errorCode')is None and not x.get('error')and not x.get('errorMessage')
    router=bool(router and all(x.get(k)is None or (type(x[k])is int and x[k]==200) for k in ('code','statusCode')) and
                (x.get('status')is None or type(x['status'])is str and x['status'].lower()in ('ok','success','200') or
                     type(x['status'])is int and x['status']==200)
                and x.get('success',True)is True and x.get('errors')in(None,[]) and x.get('error')in (None,'')
                and x.get('errorMessage')in (None,'') and x.get('message')in (None,''))
    out,low=raw(x.get('outAmount')),raw(x.get('otherAmountThreshold'))
    bps=x.get('slippageBps')
    slip=bool(out and low and low<=out and type(bps)is int and bps==74 and abs(low*10000-out*9926)<10000 and low*10000>=out*9925)
    pct,field=impact(x)
    path,amounts,why=paths(x,c,buy,amount,out)
    timing=all(x.get(k)in(None,'')for k in ('expireAt','expiresAt','timestamp','createdAt','quoteTime','validUntil'))
    tags=[name for ok,name in ((router,'provider'),(timing,'unexpected_clock'),(src,'direction_or_input'),(slip,'slippage'),(path and amounts,why),
         (pct is not None,'impact_unavailable'),(pct is None or D(pct).copy_abs()<=1,'over_limit'))if not ok]
    return dict(input=amount,expected=out,minimum=low,requested_bps=74,impact=pct,field=field,path_ok=path,
                amounts_ok=amounts,direction_ok=src,router_ok=router,slippage_ok=slip,ok=not tags,
                reason=tags[0]if tags else'ok',issues=tags)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def url(c,buy,amount):
    mint=c['mint']
    assert m.canonical(mint)and mint not in (S,N)and type(amount)is int and 0<amount<2**64
    assert c['quote_mint']in (S,N)
    code=f.APP/'data/entry_quotes.py'
    assert d.sha(code)==d.PINS[-1]
    tree=ast.parse(code.read_bytes())
    block,=[ast.literal_eval(k.value)for k in tree.body if isinstance(k,ast.Assign)and getattr(k.targets[0],'id','')=='_EXCLUDE']
    assert type(block)is str and block.isprintable()
    block+=(','+','.join(DEX) if c['quote_mint']==S else ',Raydium CP' if buy else ',Raydium CLMM,Raydium CP')
    a,b=(S,mint)if buy else(mint,S)
    query=dict(inputMint=a,outputMint=b,amount=str(amount),slippageBps='74',excludeRouters='jupiterz,dflow,okx',excludeDexes=block)
    result='https://api.jup.ag/swap/v2/order?'+urlencode(query,safe=',')
    assert len(result)<5500 and 'taker='not in result
    return result
def leg(c,buy,amount,decision):
    q=dict(input=amount,ok=False,reason='unavailable')
    endpoint=url(c,buy,amount)
    req=Request(endpoint,headers={'Accept':'application/json','User-Agent':'Pip-Paper-Study'})
    f.disarmed()
    started=ms()
    q.update(start_ms=started-decision)
    try:
        with build_opener(NoRedirect()).open(req,timeout=4)as response:
            assert response.status==200 and response.geturl()==endpoint
            payload=response.read(175001)
            clock_ok=verify_date(response.headers,started,ms())
        assert 0<len(payload)<=175000
        x=json.loads(payload,parse_float=D,object_pairs_hook=f.unique,parse_constant=lambda s:(_ for _ in ()).throw(ValueError()))
        q.update(check(x,c,buy,amount))
        q['response_date_ok']=clock_ok
        if not clock_ok:
            q['issues'].append('unverified_response_date')
            q.update(ok=False,reason=q['issues'][0])
    except ProviderLimit:q.update(reason='http_429')
    except UnsafeReply:q.update(reason='unexpected_payload')
    except HTTPError as ex:q.update(reason='http_'+str(ex.code))
    except (TimeoutError,OSError):q.update(reason='unavailable')
    except Exception:q.update(reason='unreadable')
    ended=ms()
    q.update(end_ms=ended-decision)
    if not 0<=started-decision<=ended-decision<=12000:
        if q['ok']:q.update(ok=False,reason='expired')
    f.disarmed()
    return q
def stopped(leg):
    return leg['reason'] in ('unexpected_payload','http_429','http_401','http_403','unreadable')
def checkrows(logs,previous):
    projections,info=f.project(logs)
    assert len(logs)==len(projections)==info['observations']
    assert all(x['cycle']<=y['cycle']and x['at']<=y['at']for x,y in zip(logs,logs[1:]))
    now=ms()
    rows=[encode(i,now,v,e,previous)for i,(v,e)in enumerate(zip(logs,projections,strict=True))]
    return rows,now
def perform(report,logs):
    decision=report['decision_ms']
    chosen=next((r for r in report['rows']if r['eligible']),None)
    if not chosen:return 'no_fresh_market'
    i=chosen['i']
    report.update(selected=i)
    c=logs[i]['evidence']
    amount=opening(chosen['tier_bps'],chosen['size'])
    report.update(principal=amount)
    if amount is None:return 'setup_limit'
    if ms()-decision>2000:return 'preparation_delay'
    if ms()-decision+chosen['sale_ms']>120000:return 'sale_evidence_expired'
    buy=leg(c,True,amount,decision)
    report['buy']=buy
    if not buy['ok']:
        report['stopped']=stopped(buy)
        return 'buy_unavailable'
    # One gap for the public price request rate. Never repeat either query.
    time.sleep(2.65)
    if not 2600<=ms()-decision-buy['end_ms']<=7000 or ms()-decision>7700:
        return 'pair_window'
    if ms()-decision+chosen['sale_ms']>120000:return 'sale_evidence_expired'
    sale=leg(c,False,buy['minimum'],decision)
    report['sale']=sale
    if not sale['ok']:
        report['stopped']=stopped(sale)
        return 'sale_unavailable'
    assert sale['input']==buy['minimum']
    return 'indicative_pair'
def visit(i,seal_expected):
    seal()
    assert digest(Path(__file__).resolve())==seal_expected and d.inputs()==d.PINS
    t=time.time()
    assert WINDOW[i]<=t<WINDOW[i]+60
    assert not (F/f'Visit-{i}.json').exists()and not (F/f'Start-{i}.json').exists()
    previous=None;prior=None
    if i==2 and (F/'Start-1.json').exists():
        prior=digest(F/'Visit-1.json')
        last=read(F/'Visit-1.json')
        assert not last['stopped'] and last['visit']==1 and last['program']==seal_expected
        if last['selected']is not None:previous=last['rows'][last['selected']]['market']
    report=dict(visit=i,plan=PINS[0],program=seal_expected,earlier=prior,started_ms=int(t*1000),decision_ms=None,
                rows=[],selected=None,principal=None,buy=None,sale=None,elapsed_ms=None,stopped=False,
                reason='unavailable',verified_trades=0,live_authority=False,scope='public_only',coverage=False,disarmed=False)
    report['attempt']=output(f'Start-{i}.json',dict(visit=i,plan=PINS[0],program=seal_expected,started_ms=report['started_ms'],earlier=prior))
    try:
        f.disarmed()
        f.B=int(t)
        f.A=f.B-120
        logs=f.public_lines()
        rows,decision=checkrows(logs,previous)
        report.update(rows=rows,decision_ms=decision,coverage=True)
        reason=perform(report,logs)
        elapsed=ms()-decision
        if report['selected']is not None:
            chosen=rows[report['selected']]
            if chosen['migration_ms']+elapsed>90000 or elapsed<0 or (reason=='indicative_pair'and (elapsed>12000 or chosen['sale_ms']+elapsed>120000)):
                reason='expired'
        f.disarmed()
        seal()
        assert d.inputs()==d.PINS and digest(Path(__file__).resolve())==seal_expected
        report.update(reason=reason,elapsed_ms=elapsed,disarmed=True)
    except Exception as ex:
        report.update(reason='read_or_guard_failure',stopped=True,issue=type(ex).__name__)
    result=output(f'Visit-{i}.json',report)
    print('visit',i,report['reason'],'stopped',report['stopped'],'rows',len(report['rows']),'chosen',report['selected'],'amount',report['principal'],result)
    print('buy',report['buy'],'sale',report['sale'])
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)
    assert len(sys.argv)==4 and sys.argv[1]=='once'and sys.argv[2]in ('1','2')
    visit(int(sys.argv[2]),sys.argv[3])
