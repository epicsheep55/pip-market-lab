"""Passive holdings, one prespecified attempt to convert gains into payments."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from experiment import code_spec,PROTOCOL
from archive import CENT, GOAL, START, require, DAY, HOME, sha, save, read, pin, table, interpreter, load
from portfolio import PRIMARY,FRESH,BP,PASSIVE,Lot,new_ticket,over,sold_values,Watermark,streak
import json

DRAWRULE="e63426c323096901bd38ff9a76cad481362aa7bbe099d39859360336bb39e99f"
DRAWSPEC="d3ac25ddd34e0f23d18f24d53e3ef54dcd4197acb79b1a41dcd50e4c80aa4e47"
FIRST="dee78bf5d55fc8934c15598c9e9cd7ea79b244add173bd59fc3f7110851eaf49"
DHEAD={
    "DrawMonths":"period bp month need forecast fraction legs removed credit net paid free settled marked excess".split(),
    "DrawAccounts":"period bp months buys denied legs excess gross cost net paid end_cash positive met run peak worst".split(),
    "DrawSales":"period bp month symbol basis credit net excess".split(),
    "DrawDetails":"period bp low_cash low_settled low_marked draw_ppm high_on low_on recovery most_legs start_marked_payout_disruption shortfall remaining_vs_principal".split(),
}

def bind():
    orig=json.loads(read(HOME/"Results.json",FIRST))
    require(pin("Code.json",code_spec())==orig["code"] and orig["protocol"]==PROTOCOL,"prior score changed")
    for k,v in orig["outputs"].items():read(HOME/k,v)
    read(HOME/"DrawPlan.md",DRAWRULE)
    read(HOME/"DrawFields.md",DRAWSPEC)
    return {"rules":DRAWRULE,"schema":DRAWSPEC,"first":FIRST,
            "scripts":{f:sha(read(HOME/f))for f in ("draw.py","test_draw.py","DrawFixtures.json")}}

def portion(need,forecast,final):
    if final:return 10_000
    if need<=0 or forecast<need:return 0
    return (10_000*need+forecast-1)//forecast

def payment(free,settled,marked):
    return max(0,min(free,settled-START,marked-START,GOAL))//CENT*CENT

def value(data,lots,day,bp):
    return sum(sold_values(l,bp,100*data[s][day].cl)[0]for s,l in lots.items())

def simulate(data,label,bp,window):
    start,end=window
    d=start
    free=START
    total=paid=gross=0
    months=[];sales=[]
    lots={}
    peak=Watermark();low_cash=low_settled=low_marked=START
    buys=denied=flags=0
    first_challenge=""
    while d<=end:
        if d.weekday()==0 and (d-start).days<7:
            for s in PASSIVE:
                entry=new_ticket(START)
                lot=Lot(d,data[s][d].op,entry)
                if entry>free or over(lot,bp,data[s][d-2*DAY].vol):denied+=1;continue
                buys+=1
                lots[s]=lot
                free-=entry
        initial=sum(v.debit for v in lots.values())
        last=(d+DAY).day==1
        if last:
            key=[label,bp,d.isoformat()[:7]]
            need=GOAL+START-(free+initial)
            forecast=value(data,lots,d-2*DAY,bp)-initial
            part=portion(need,forecast,d==end)
            require(0<=part<=10000,"quantity fraction")
            nb=removed=proceeds=excess=0
            for s in sorted(lots):
                lot=lots[s]
                basis=lot.debit*part//10000
                if basis==0:continue
                rem=lot.debit-basis
                require(rem>=0 and lot.bought<d-2*DAY,"slice date")
                receipt=Lot(lot.bought,lot.entry,basis)
                credit,prefee=sold_values(receipt,bp,100*data[s][d].cl)
                flagged=int(over(receipt,bp,data[s][d-2*DAY].vol))
                if rem:lots[s]=Lot(lot.bought,lot.entry,rem)
                else:del lots[s]
                nb+=1
                removed+=basis;proceeds+=credit;gross+=prefee
                excess+=flagged
                sales.append(key+[s,basis,credit,credit-basis,flagged])
            flags+=excess
            free+=proceeds
            require(sum(v.debit for v in lots.values())+removed==initial,"remaining units")
            total+=proceeds-removed
        settled=free+sum(v.debit for v in lots.values())
        marked=free+value(data,lots,d,bp)
        if last:
            release=payment(free,settled,marked)
            if release<min(GOAL,max(0,settled-START))//CENT*CENT and not first_challenge:
                first_challenge=d
            free-=release;marked-=release;settled-=release;paid+=release
            require(not release or min(marked,settled)>=START,"principal for payout")
            months.append(key+[need,forecast,part,nb,removed,proceeds,proceeds-removed,
                               release,free,settled,marked,excess])
        require(min(free,marked,settled)>=0 and settled+paid==START+total,"capital")
        low_cash=min(low_cash,free);low_marked=min(low_marked,marked);low_settled=min(low_settled,settled)
        peak.step(d,marked+paid)
        d+=DAY
    require(len(lots)==0 and buys+denied==3 and sum(r[4]for r in sales)==buys*new_ticket(START),"full sale")
    require(sum(r[9]for r in months)==total==sum(r[6]for r in sales),"net reconciliation")
    require(sum(r[10]for r in months)==paid==START+total-free,"payment reconciliation")
    account=[label,bp,len(months),buys,denied,len(sales),flags,gross,gross-total,total,paid,free,
        sum(a[10]>0 for a in months),sum(a[10]==GOAL for a in months),streak(a[10]==GOAL for a in months),peak.peak,peak.draw]
    info=[label,bp,low_cash,low_settled,low_marked,peak.ppm,peak.start,peak.end,peak.recovery,
          max(r[6] for r in months),first_challenge,GOAL*len(months)-paid,free-START]
    return {"DrawAccounts":[account],"DrawDetails":[info],"DrawSales":sales,"DrawMonths":months}

def main(mode):
    if mode=="lock":
        print("draw rules",pin("DrawSeal.json",bind(),True))
        return
    require(mode in ("score","check"),"draw stage")
    digest=pin("DrawSeal.json",bind())
    create=mode=="score"
    data,_=load()
    rows={key:[]for key in DHEAD}
    for label,window in (PRIMARY|FRESH).items():
        for bp in BP:
            outputs=simulate(data,label,bp,window)
            for n,entries in outputs.items():rows[n].extend(entries)
    require(len(rows["DrawAccounts"])==150 and len(rows["DrawMonths"])==2060,"draw coverage")
    encoded={k+".csv":table(DHEAD[k],records)for k,records in rows.items()}
    require(digest==pin("DrawSeal.json",bind()),"seal changed")
    locked={"seal":digest,"counts":{k:len(v)for k,v in rows.items()},
        "files":{k:save(k,v,create)for k,v in encoded.items()}}
    print("draw scores",save("DrawResults.json",locked,create),locked["counts"])
    for a in rows["DrawAccounts"]:
        if a[0] in PRIMARY:print(a)
    for bp in BP:
        a=[x for x in rows["DrawAccounts"]if x[1]==bp and x[0]in FRESH]
        print(bp,"fresh top payouts",max(a,key=lambda x:x[10]),
              "most funded",max(x[13]for x in a),"most consecutive",max(x[14]for x in a))
if __name__=="__main__":
    interpreter()
    main(sys.argv[1])
