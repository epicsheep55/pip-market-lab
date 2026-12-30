"""Build the original 15 features and 12 ranks without importing the trading engine."""
from source import *

def mean(x):
    return math.fsum(x)/len(x)

def trailing(items):
    need(len(items)==168)
    closes=[r[3] for r in items]
    if any(v<=0 for v in closes):
        return None
    day=closes[144:]
    last=day[-1]
    mu=mean(day)
    deviation=math.sqrt(mean([(x-mu)**2 for x in day]))
    changes=[v-u for u,v in zip(closes[153:167],closes[154:])]
    length=sum(map(abs,changes))
    advance=sum(x for x in changes if x>0)
    quotes=[r[4] for r in items]
    turnover=sum(quotes[162:])
    earlier=sum(quotes[138:162])
    if min(turnover,earlier)<=0:
        return None
    return [last/closes[k]-1 for k in (166,161,143,95,0)]+[
            last/max(r[1] for r in items[143:167])-1,
            4*turnover/earlier,sum(r[6] for r in items[162:])/turnover,
            mean([abs(r[3]/r[0]-1) for r in items[120:144]]),
            advance/length if length else .5,last/mu-1,(last-mu)/deviation if deviation else 0.,
            mean(closes[160:])/mu-1,mean(closes[159:167])/mean(closes[143:167])-1,
            sum(quotes[144:])]

def samples(tape,t):
    return [trailing([tape[s][k] for k in range(t-168*H,t,H)]) for s in SYMS]

def pick(fields,sentiment):
    names=dict.fromkeys(ROLES)
    valid=[(s,row) for s,row in zip(SYMS,fields) if row is not None]
    if len(valid)<4:
        return names
    share=sum(q[2]>0 for _,q in valid)/len(valid)
    high={}
    for s,x in valid:
        one,six,day,three,week,high_break,surge,flow,noise,rsi,offset,z,trend,old,turnover=x
        def bid(i,condition,value):
            if condition and (i not in high or value>high[i]):
                names[i]=s
                high[i]=value
        rise=min(day,six)>0
        retreat=z< -1.75 and rsi<.4
        bid(1,rise,day)
        bid(2,week>0 and six<-.015 and one>0,-six)
        bid(3,high_break>0 and surge>1.25,high_break)
        bid(4,surge>=1.2 and six>0 and flow>.54,flow)
        bid(5,s in SYMS[:4] and day>=0 and week>0,week)
        bid(6,surge>=2 and .005<six<.10,surge)
        bid(7,.5<rsi<.8 and old<=0 and trend>0,trend)
        bid(8,sentiment is not None and sentiment<=35 and one>0 and day<0,-day)
        bid(9,z<=-1.75 and rsi<.4,-z)
        bid(10,min(week,three)>0,week+three/2)
        bid(11,share>=.60 and rise,day)
        bid(11,share<=.40 and retreat,-z)
        bid(12,noise<.004 and surge>1.5 and high_break>0 and flow>.5,high_break/(.0001+noise))
    return names

def signal(tape,mood,t):
    return pick(samples(tape,t),mood.get((t//DAY-1)*DAY))

def feature_proof(tape,mood):
    start=min(tape[SYMS[0]])
    spec=json.loads(read(LAB/'protocol.json',PROTOCOL))['data']
    pin=spec['sources']['majors']['jsonl']
    blob=read(LAB/'inputs/majors.jsonl',pin)
    rows=0
    for t,raw in zip(range(start+168*H,L,6*H),blob.splitlines(),strict=True):
        n,m,features=json.loads(raw)
        need(start+H*n==t and m==mood.get((t//DAY-1)*DAY),'feature stamp')
        need(features==samples(tape,t),'feature mismatch '+str(t))
        rows+=1
    return dict(digest=pin,decisions=rows,asset_decisions=rows*len(SYMS),fields_per_asset=15)
