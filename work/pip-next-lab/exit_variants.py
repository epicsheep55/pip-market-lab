"""Exploratory timing check on eligible original opportunities, with no order or account operations."""
from study import *
from live.book import _signal, _exit_units, TP1, TP2, STOPS
from decimal import localcontext,ROUND_CEILING
def model(c,p,q,t,mins,tiers,stress):
    begin=(int(t)//S+1)*S
    end=begin+mins*60
    if any(stamp not in q for stamp in range(begin,end,S)):return None
    raw=c.tokens_quote_raw
    entry,_,network=quoted_costs(c,p)
    fee=network*unit/2
    cost=entry*unit+fee
    scale=10**c.mint_decimals
    first=D(str(q[begin][0]))
    lowrate=min(1,D(str(c.quote_usdc_price)))
    def sell(units,mark):
        proceeds=D(c.return_quote_raw)*D(str(mark))/first*units/raw
        proceeds*=D('.99') if stress else 1
        return int(proceeds)*unit*lowrate-fee
    lot=dict(raw=raw,original=raw,basis=cost,tier=0,decimals=c.mint_decimals,high=0)
    legs=[]
    for when in range(begin,end,S):
        a,h,lo,mark=q[when]
        def price(mark):
            return sell(lot['raw'],mark)*scale/lot['raw']
        low=price(lo)
        action=_signal(lot|{'price':low})
        if action in STOPS:
            legs.append([action,lot['raw'],sell(lot['raw'],lo)])
            break
        if when+S==end:
            legs.append(['time',lot['raw'],sell(lot['raw'],mark)])
            break
        if not tiers:continue
        lot['price']=price(mark)
        lot['high']=max(lot['high'],lot['price'])
        action=_signal(lot)
        if action not in (TP1,TP2) or lot['raw']<=1:continue
        part=_exit_units(lot,action)
        multiple=D('1.20')if action==TP1 else D('1.40')
        need=cost*part*multiple/raw
        minimum=((need+fee)/(unit*lowrate)).to_integral_value(rounding=ROUND_CEILING)*unit*lowrate-fee
        if sell(part,mark)>=minimum:
            legs.append([action,part,minimum])
            lot['tier']+=1;lot['raw']-=part
    assert sum(r[1]for r in legs)==raw
    return dict(start=begin,finish=when+S,net=float(sum(r[2]for r in legs)-cost),legs=[x[0]for x in legs])
def run():
    _,meta,anchors=data()
    selected=[(a,p)for a,p in anchors if not route_risk(Candidate(**a['evidence']),Plan(**a['plan']),a['at'])]
    assert len(selected)==6
    variants=[]
    for minutes,tier in ((5,False),(15,False),(30,False),(60,False),(60,True)):
        for stress in (False,True):
            observations=[];last=0;busy=[];missing=[]
            for a,_ in selected:
                if a['at']<last:
                    busy.append(a['cycle'])
                    continue
                c=Candidate(**a['evidence']);plan=Plan(**a['plan']);q=read_bars(c)
                with localcontext(prec=72):r=model(c,plan,q,a['at'],minutes,tier,stress)
                if not r:
                    missing.append(a['cycle'])
                    last=(int(a['at'])//S+1)*S+minutes*60
                    continue
                assert r['start']>=last
                last=r['finish']
                if minutes==15:
                    ref=change(c,plan,q,a['at'],stress)
                    assert abs(ref['net']-r['net'])<1e-9
                observations.append(dict(cycle=a['cycle'],**r))
            xs=[r['net']for r in observations]
            total=float(sum(xs)) if not missing else None
            variants.append(dict(minutes=minutes,tiers=tier,worse=stress,net=total,priced=len(xs),expected=len(selected)-len(busy),busy=busy,missing=missing,
                            wins=sum(t>0 for t in xs),without_best=total-max(xs)if total is not None else None,events=observations))
    return variants
if __name__=='__main__':
    v=run()
    for x in v:
        print(x['minutes'],x['tiers'],x['worse'],x['priced'],x['wins'],x['net'],x['without_best'])
    if '--save' in sys.argv:
        text=json.dumps(v,sort_keys=True,indent=2)+'\n'
        p=root/'timing.json'
        if p.exists():assert p.read_text('utf8')==text
        else:
            with p.open('x',encoding='utf8',newline='\n')as f:f.write(text)
