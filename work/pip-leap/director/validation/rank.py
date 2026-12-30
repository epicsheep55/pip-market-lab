"""Fixed-clock price-input stability on the verified local archives."""
from fractions import Fraction as F
from collections import Counter
from itertools import product
from engine import rank_rules,THRESH,SYMS,RULES
from transfer import ASSETS,SIB
from verify import HERE,ARCH,BTC
from datetime import datetime,timezone
from hashlib import sha256
from zipfile import ZipFile
from io import BytesIO
from decimal import Decimal
import json,csv,argparse

BANDS=(0,1,5,10,20)
def ranking_certificate(ratios,chosen,rule,band):
    width=F(10000-band,10000+band)
    pool=sorted(ratios)
    if rule=="LAGGARD":
        worst={a:ratios[a]*(1/width if a==chosen else width) for a in pool}
        pick=min(pool,key=worst.get)
        midpoint=sorted(worst.values())[3]
        condition=midpoint>1 and midpoint-worst[chosen]>=F(3,100)
    else:
        worst={a:ratios[a]*(width if a==chosen else 1/width) for a in pool}
        pick=max(pool,key=worst.get)
        midpoint=sorted(worst.values())[3]
        condition=worst[chosen]>1
        if rule=="C02":
            condition=condition and worst[chosen]-midpoint>THRESH
    return pick==chosen,condition

def breakout_certificate(b,market,i,chosen,band):
    lo=10000-band
    hi=10000+band
    btc=b["BTC"]
    trend=199*btc[i][1]*lo > hi*sum(btc[j][1] for j in range(i-199,i))
    rising=lo*sum(btc[j][1] for j in range(i-23,i+1))>hi*sum(btc[j][1] for j in range(i-223,i-199))
    def hurdle(a):return max(b[a][j][0] for j in range(i-48,i))
    own=b[chosen][i][1]*lo>hurdle(chosen)*hi
    prior=all(b[a][i][1]*hi<=hurdle(a)*lo for a in market if a<chosen)
    return own and prior,trend and rising

def test():
    for rule in ("LAGGARD","RELATIVE","C02"):
        for k in BANDS:
            for advantage in (0,1,7,10,15,31,100,300):
                sample={a:F(101,100) for a in SYMS}
                sign=-1 if rule=="LAGGARD" else 1
                sample["BNB"]+=sign*(F(1300 if rule=="C02" else 300,10000)+F(advantage,10000))
                sample["ETH"]=sample["BNB"]-sign*F(advantage,10000)
                chosen=rank_rules(sample,True)[0][rule]
                if chosen is None:continue
                width=F(10000-k,10000+k)
                cert=all(ranking_certificate(sample,chosen,rule,k))
                observed=all(rank_rules({a:sample[a]*m for a,m in zip(SYMS,ms)},True)[0][rule]==chosen
                             for ms in product((width,1/width),repeat=7))
                assert cert==observed,(rule,k,advantage)
    print("Exact rank envelope agrees with synthetic corner checks.")

def load_inputs(ledger,market,transfer):
    origin=datetime(2025,1,1,tzinfo=timezone.utc) if transfer else datetime(2024,7,1,tzinfo=timezone.utc)
    if transfer: hashes=json.loads((HERE/"transfer-hashes.json").read_text())
    else: hashes=json.loads((HERE/"computed.json").read_text())["archive_hashes"]
    required={a:set() for a in set(market)|{"BTC"}}
    highs={a:set() for a in required}
    for t in ledger:
        i=int(t["decision"])
        if t["rule"]=="C04":
            required["BTC"].update(range(i-223,i+1))
            for a in market:
                required[a].update(range(i-48,i+1))
                highs[a].update(range(i-48,i))
        else:
            for a in market:required[a].update((i,i-24))
    def as_int(raw):return int(Decimal(raw.decode("ascii"))*100_000_000)
    b={a:{} for a in required}
    for name,digest in hashes.items():
        if "USDT-" not in name:continue
        symbol,spec,y,m=name.split("-")
        a=symbol.removesuffix("USDT")
        month=datetime(int(y),int(m),1,tzinfo=timezone.utc)
        offset=int((month-origin).total_seconds()//3600)
        folder=BTC if a=="BTC" else SIB if spec=="5m" else ARCH/"archive"
        blob=(folder/(name+".zip")).read_bytes()
        assert sha256(blob).hexdigest()==digest
        with ZipFile(BytesIO(blob)) as z:rows=z.read(name+".csv").splitlines()
        n=12 if spec=="5m" else 1
        for start in range(0,len(rows),n):
            i=offset+start//n
            if i not in required[a]:continue
            highest=None
            last=None
            for j in range(start+n-1,start-1,-1):
                row=rows[j].split(b",")
                if int(row[8]):
                    if last is None:last=as_int(row[4])
                    if i not in highs[a]:break
                    px=as_int(row[2])
                    highest=px if highest is None else max(highest,px)
            assert last is not None
            b[a][i]=highest,last
    assert all(required[a]==b[a].keys() for a in b)
    return b

def inspect(transfer):
    market=ASSETS if transfer else SYMS
    name="transfer-primary.csv" if transfer else "primary.csv"
    with (HERE/name).open(encoding="utf-8-sig",newline="") as f:
        ledger=list(csv.DictReader(f))
    b=load_inputs(ledger,market,transfer)
    results={}
    for rule in RULES:
        stats={k:Counter() for k in BANDS}
        for t in ledger:
            if t["rule"]!=rule:continue
            i=int(t["decision"])
            a=t["symbol"]
            assert int(t["buy"])==i+2
            if rule!="C04":
                xs={x:F(b[x][i][1],b[x][i-24][1]) for x in market}
                assert rank_rules(xs,(i+1)%24==0)[0][rule]==a
            last=True
            for band in BANDS:
                if rule=="C04":identity,predicate=breakout_certificate(b,market,i,a,band)
                else:identity,predicate=ranking_certificate(xs,a,rule,band)
                robust=identity and predicate
                assert band or robust
                assert last or not robust
                last=robust
                c=stats[band]
                c["total"]+=1
                c["identity_uncertain"]+=int(not identity)
                c["predicate_uncertain"]+=int(not predicate)
                c["both_certified"]+=int(robust)
                c["certified_row_net_micro" if robust else "uncertain_row_net_micro"]+=int(t["net"])
        results[rule]=stats
    return results

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--historical",action="store_true")
    test()
    if cli.parse_args().historical:
        result={k:inspect(k=="ecosystem") for k in ("broad","ecosystem")}
        (HERE/"rank.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
        for k,panel in result.items():
            for rule,entries in panel.items():
                print(k,rule,{band:stats["both_certified"] for band,stats in entries.items()},dict(entries[10]))
