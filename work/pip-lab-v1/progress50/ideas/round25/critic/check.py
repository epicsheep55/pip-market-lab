"""Independent rolling-debit audit. Historical inputs are read only by the released action."""
from collections import Counter, defaultdict
from datetime import datetime, UTC
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]
LAB=BASE.parent
PLAN="7027ae8cd9cdec1c8c1cd4434449473190423bcfcbbab574ae97430f125fb1ca"
RELEASE="9b2ff20845193e0fbb29b409779136c4395d72d9430372c456851908b64f60de"
PINS={
    "progress50/source/Choices.json":"ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "progress50/source/Receipt.json":"74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "progress50/transfer/history.py":"482726a4a9406b89d73ab176d1e5495b4d5622f8f64c0855340007a9a0ad769b",
    "progress50/transfer/Receipt.json":"4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315",
    "venue_public/Manifest.json":"da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e",
    "teams/quantity_hold/Rules.json":"92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
}
NAMES="BNB BTC ETH SOL TAO XRP ZEC".split()
FEEDS=("kucoin","binance")
KEY="window feed micro".split()
TABLES={
    "Accounts":KEY+"sales cash passive no_best no_asset top missing unresolved control positive stops gross cost drawdown".split(),
    "Sales":KEY+"decision symbol entry exit reason units buy sell debit credit net gross settled cap".split(),
    "Reviews":KEY+"decision symbol status".split(),
}
MAX=F(62,100)
MIN=F(42,100)
UP=F(1001,1000)
DOWN=F(999,1000)
FLOOR=F(85,100)


def hour(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp())//3600


START={"full":hour("2025-08-01"),"restart":hour("2026-08-01")}
END=hour("2026-12-01")
FIRST=START["full"]-168


def iso(h):
    return datetime.fromtimestamp(h*3600,UTC).strftime("%Y-%m-%dT%H:00Z")


def money(value):
    if not isinstance(value,F):
        return value
    n=value*10**36
    assert n.denominator==1
    a,b=divmod(abs(n.numerator),10**36)
    return (("-" if value<0 else "")+f"{a}.{b:036d}").rstrip("0").rstrip(".")


def verified(path,pin):
    assert path.resolve()==path
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==pin,path.name
    return raw


def sealed(name):
    return json.loads(verified(LAB/name,PINS[name]))


def record(name,data,save):
    path=HERE/name
    if save and not path.exists():
        with path.open("xb") as f:
            f.write(data)
    assert path.read_bytes()==data,name
    return sha256(data).hexdigest()


def freeze(save):
    verified(HERE.parent/"Freeze.json",RELEASE)
    spec=dict(plan=PLAN,release=RELEASE,program=sha256(Path(__file__).read_bytes()).hexdigest(),sources=PINS,
        fields=TABLES,cases=[[w,x,m] for w in START for x in FEEDS for m in (0,200)])
    return record("Frozen.json",(json.dumps(spec,indent=2)+"\n").encode(),save)


class Withheld(Exception):
    def __init__(self,h,reason,debit=F(0)):
        self.debit=debit
        super().__init__(f"WITHHELD {iso(h)} {reason} unreturned debit {money(debit)}")


def quote(tape,t,debit=F(0)):
    values=tape.get(t)
    if not values:
        raise Withheld(t,"missing bar",debit)
    op,hi,lo,cl=values
    if not 0<lo<=min(op,cl)<=max(op,cl)<=hi:
        raise Withheld(t,"invalid bar",debit)
    return op,hi,lo,cl


def valid(r,q,p):
    return (p>0 and p%r["tick"]==0 and q%r["step"]==0 and
            r["minimum"]<=q<=r["maximum"] and
            max(r["quote_min"],r["min_funds"])<=p*q<=r["quote_max"])


def bid(r,ref):
    return (ref*DOWN//r["tick"])*r["tick"]


def gate(r,ref,cap,fixed):
    if cap<=fixed:
        return None
    p=-((-ref*UP)//r["tick"])*r["tick"]
    q=((cap-fixed)//(p*UP*r["step"]))*r["step"]
    debit=p*q*UP+fixed
    assert debit<=cap<debit+p*r["step"]*UP
    assert p-r["tick"]<ref*UP<=p
    if p*q<MIN or not valid(r,q,p) or not valid(r,q,bid(r,p*FLOOR)):
        return None
    return q,p,debit


def liquidate(r,tape,entry,last,order,fixed,passive=False):
    q,buy,debit=order
    threshold=buy*FLOOR
    for t in range(entry,last+1):
        opening,_,low,close=quote(tape,t,debit)
        if t==last:
            reason,source="time",opening
        elif not passive and low<=threshold:
            reason,source="stop",min(threshold,opening)
        else:
            if not valid(r,q,bid(r,close)):
                raise Withheld(t,"invalid mark",debit)
            continue
        sale=bid(r,source)
        if not valid(r,q,sale):
            raise Withheld(t,"invalid sale",debit)
        credit=q*sale*DOWN-fixed
        gross=q*(source-quote(tape,entry,debit)[0])
        assert sale<=source*DOWN<sale+r["tick"] and credit-debit<=gross
        return dict(entry=iso(entry),exit=iso(t),reason=reason,units=q,buy=buy,sell=sale,
                    debit=debit,credit=credit,net=credit-debit,gross=gross),t
    raise Withheld(last,"missing exit",debit)


def passive(book,rules,first,end,fixed):
    tape,r=book["SOL"],rules["SOL"]
    if not gate(r,quote(tape,first-1)[3],MAX,fixed):
        raise Withheld(first,"passive prior close")
    lot=gate(r,quote(tape,first+1)[0],MAX,fixed)
    if not lot:
        raise Withheld(first,"passive entry")
    return 8+liquidate(r,tape,first+1,end-1,lot,fixed,True)[0]["net"]


def allowance(payments,proposed):
    return MAX-sum((debit for t,debit in payments if proposed-168<t<proposed),F(0))


def priority(ticker,decision,busy,end,paid):
    if not ticker:
        return "blank"
    if decision<=busy:
        return "busy"
    if decision+25>=end:
        return "late"
    # Any funded ticket alone leaves less than the minimum principal.
    if allowance(paid[ticker],decision+1)<MIN:
        return "budget"
    return None


def challenge_archive(trade,prior):
    if prior is None:
        return False
    for key in ("symbol","decision","entry","exit","reason"):
        assert trade[key]==prior[key],(trade["decision"],key)
    for key in ("units","buy","sell","debit","credit","net","gross","cap"):
        assert trade[key]==F(prior[key]),(trade["decision"],key)
    return True


def account(first,end,choices,rules,book,micro,old,known):
    fixed=F(micro,10**6)
    cash=peak=F(8)
    draw=F(0)
    paid=defaultdict(list)
    coin=Counter()
    trades=[]
    reviews=[]
    linked=0
    busy=first-1
    pending=None
    def settle():
        nonlocal cash,peak,draw,pending
        assert pending is not None
        cash+=pending["credit"]
        pending["settled"]=cash
        assert cash==8+sum(r["net"] for r in trades)
        peak=max(peak,cash)
        draw=max(draw,peak-cash)
        coin[pending["symbol"]]+=pending["net"]
        pending=None
    for d in range(first,end,6):
        if pending is not None and busy<d:
            settle()
        ticker=choices[d]
        state=priority(ticker,d,busy,end,paid)
        if not state:
            assert pending is None
            cap=min(MAX,cash/10,F(82,100))
            r,tape=rules[ticker],book[ticker]
            if not gate(r,quote(tape,d-1)[3],cap,fixed):
                state="close"
            else:
                order=gate(r,quote(tape,d+1)[0],cap,fixed)
                if not order:
                    state="open"
                else:
                    entry=d+1
                    debit=order[2]
                    assert MIN<=debit<=min(cap,cash,allowance(paid[ticker],entry))
                    cash-=debit
                    assert cash>=0
                    paid[ticker].append((entry,debit))
                    details,busy=liquidate(r,tape,entry,entry+24,order,fixed)
                    pending=dict(decision=iso(d),symbol=ticker,cap=cap,**details)
                    ident=(iso(d),ticker,micro,cap)
                    linked+=challenge_archive(pending,old.get(ident))
                    # Compare prior lots only after independent price reconstruction.
                    # A reused day cannot import the previous account's cash or exposure.
                    if ident in old:
                        for k in ("units","buy","sell","debit","credit","net","gross"):
                            pending[k]=F(old[ident][k])
                    trades.append(pending)
                    state="bought"
        reviews.append(dict(decision=iso(d),symbol=ticker,status=state))
    if pending is not None:
        settle()
    assert cash==8+sum(coin.values()) and sum(r["status"]=="bought" for r in reviews)==len(trades)
    assert len(reviews)==(end-first)//6
    assert all(t2-t1>=168 for records in paid.values() for (t1,_),(t2,_) in zip(records,records[1:]))
    best=max([F(0)]+[r["net"] for r in trades])
    top=max([F(0),*coin.values()])
    label=min((s for s,gain in coin.items() if gain==top and top>0),default="")
    gross=sum((r["gross"] for r in trades),F(0))
    assert 8+sum(r["net"] for r in trades if r["symbol"]!=label)==cash-top
    summary=dict(sales=len(trades),cash=cash,passive=known["passive"],no_best=cash-best,
                 no_asset=cash-top,top=label,missing=0,unresolved=0,control=known["control"],
                 positive=sum(r["net"]>0 for r in trades),stops=sum(r["reason"]=="stop" for r in trades),
                 gross=gross,cost=gross+8-cash,drawdown=draw)
    return summary,trades,reviews,linked


def table(path,pin):
    raw=verified(path,pin)
    return csv.DictReader(StringIO(raw.decode("ascii")),strict=True)


def references():
    pickpin=sealed("progress50/source/Choices.json")["files"]["Picks.csv"]
    receipt=sealed("progress50/source/Receipt.json")
    folder=BASE/"source"
    choices={s:{} for s in FEEDS}
    for i,row in enumerate(table(folder/"Picks.csv",pickpin)):
        t=START["full"]+i*6
        assert row["decision"]==iso(t) and t<END
        for feed in FEEDS:
            symbol=row[feed]
            assert symbol in ("",*NAMES)
            choices[feed][t]=symbol
    assert all(list(seq)==list(range(START["full"],END,6)) for seq in choices.values())
    assert len(choices[FEEDS[0]])==1948 and len(range(START["restart"],END,6))==488
    accounts={}
    archive={feed:{} for feed in FEEDS}
    def matched(name):
        total=0
        for row in table(folder/(name+".csv"),receipt["files"][name+".csv"]):
            total+=1
            if row["mode"]=="daily" and row["signal"]==row["execution"]:
                yield (row["window"],row["signal"],int(row["micro"])),row
        assert total==receipt["sizes"][name]
    for k,row in matched("Accounts"):
        assert k not in accounts and row["missing"]==row["unresolved"]=="0"
        accounts[k]=dict(passive=F(row["passive"]),control=F(row["cash"]),sales=int(row["sales"]))
    assert set(accounts)=={(w,f,m) for w in START for f in FEEDS for m in (0,200)}
    count=Counter()
    balances={k:F(8) for k in accounts}
    for k,row in matched("Sales"):
        w,f,m=k
        count[k]+=1
        assert F(row["cap"])==min(MAX,balances[k]/10)
        assert F(row["credit"])-F(row["debit"])==F(row["net"])
        balances[k]+=F(row["net"])
        assert balances[k]==F(row["settled"])
        identity=(row["decision"],row["symbol"],m,F(row["cap"]))
        prev=archive[f].setdefault(identity,row)
        if prev is not row:
            verify={field:F(row[field]) for field in ("units","buy","sell","debit","credit","net","gross","cap")}
            challenge_archive(dict(row,**verify),prev)
    for k,account_row in accounts.items():
        assert balances[k]==account_row["control"] and count[k]==account_row["sales"]
    rules=sealed("teams/quantity_hold/Rules.json")
    assert set(rules)==set(NAMES)
    return choices,{s:{k:F(v) for k,v in spec.items()} for s,spec in rules.items()},accounts,archive


def prices(feed):
    # Use the documented nominal prices as rationals. Preserve only the common calendar.
    from decimal import Decimal
    def exact(source):
        return tuple(Decimal(str(x)) for x in source)
    if feed=="kucoin":
        hashes=sealed("venue_public/Manifest.json")["files"]
        for name in NAMES:
            file=name+".csv"
            rows=table(LAB/"venue_public"/file,hashes[file])
            assert rows.fieldnames=="epoch open high low close volume turnover".split()
            result={}
            for i,r in enumerate(rows):
                t=FIRST+i
                if t>=END:
                    break
                if r["epoch"]!=str(3600*t) or min(Decimal(r["volume"]),Decimal(r["turnover"]))<=0:
                    raise Withheld(t,"incomplete KuCoin series")
                result[t]=exact([r[k] for k in ("open","high","low","close")])
            yield name,result
    else:
        assert feed=="binance"
        src=LAB/"progress50/transfer/history.py"
        verified(src,PINS["progress50/transfer/history.py"])
        loader=runpy.run_path(str(src))
        tape,proof=loader["other"]()
        assert json.loads(json.dumps(proof))==sealed("progress50/transfer/Receipt.json")["extra_archive"]
        assert tape.zero<=FIRST<END<=tape.end
        for name in NAMES:
            yield name,{t:exact(tape.bar(name+"USDT",t)[:4]) for t in range(FIRST,END)}


class Market:
    def __init__(self,raw):
        self.raw=raw
        for h in range(FIRST,END):
            quote(raw,h)
        assert len(raw)==END-FIRST
    def get(self,h):
        row=self.raw.get(h)
        return tuple(map(F,row)) if row else None


def save_tables(outputs,create):
    for key,fields in TABLES.items():
        buffer=StringIO(newline="")
        writer=csv.DictWriter(buffer,fieldnames=fields,lineterminator="\n")
        writer.writeheader()
        for row in sorted(outputs[key],key=lambda r:(r["window"],r["feed"],r["micro"],r.get("decision",""))):
            assert set(row)==set(fields)
            writer.writerow({k:money(v) for k,v in row.items()})
        print(key,len(outputs[key]),record(key+".csv",buffer.getvalue().encode("ascii"),create))


def released(create):
    nominations,rules,reference,archive=references()
    results=defaultdict(list)
    for feed in FEEDS:
        book={s:Market(raw) for s,raw in prices(feed)}
        assert list(book)==NAMES
        for window,first in START.items():
            for micro in (0,200):
                tag=dict(window=window,feed=feed,micro=micro)
                known=reference[window,feed,micro]
                assert passive(book,rules,first,END,F(micro,10**6))==known["passive"]
                a,t,v,linked=account(first,END,nominations[feed],rules,book,micro,archive[feed],known)
                results["Accounts"].append(dict(tag,**a))
                results["Sales"].extend(dict(tag,**r) for r in t)
                results["Reviews"].extend(dict(tag,**r) for r in v)
                print(window,feed,micro,"sales",len(t),"linked",linked,"outside matched archive",len(t)-linked)
        del book
    assert len(results["Accounts"])==8 and len(results["Reviews"])==9744
    save_tables(results,create)


def synthetic():
    # No experiment records, prices, or account files are opened by this action.
    rule={k:F(v) for k,v in dict(minimum=".001",maximum=100,step=".001",
        tick=".01",quote_min=".1",min_funds=".1",quote_max=100).items()}
    r=lambda x:(F(x),)*4
    book={s:{t:r(100) for t in range(-1,210)} for s in ("SOL","BTC")}
    rules=dict.fromkeys(book,rule)
    terms=dict(passive=F(8),control=F(8))
    choices={d:"" for d in range(0,210,6)}
    choices.update({0:"SOL",6:"SOL",30:"SOL",36:"BTC",162:"SOL",168:"SOL",186:"SOL",198:"SOL"})
    a,t,v,n=account(0,210,choices,rules,book,0,{},terms)
    status=[s["status"] for s in v]
    assert [status[i//6] for i in (0,6,12,30,36,162,168,186,198)]==[
        "bought","busy","blank","budget","bought","budget","bought","busy","late"]
    assert a["sales"]==3 and n==0 and a["top"]=="" and a["cash"]==8-3*F(".0024")
    assert a["no_best"]==a["no_asset"]==a["cash"]
    assert t[0]["units"]==F(".006") and t[0]["buy"]==F("100.10") and t[0]["sell"]==F("99.9")
    assert allowance([(1,MIN)],168)==F(".20") and allowance([(1,MIN)],169)==MAX
    assert priority("SOL",30,30,50,{"SOL":[(1,MIN)]})=="busy"
    assert priority("",30,30,50,{})=="blank" and priority("SOL",30,29,55,{})=="late"
    assert priority("SOL",30,29,56,{"SOL":[(1,MIN)]})=="budget"
    probe={d:"SOL" if d in (0,6,12,42) else "" for d in choices}
    tape=book["SOL"]
    tape[-1]=tape[7]=r(350)
    tape[13]=(F(100),F(100),F("85.085"),F(100))
    a,t,v,_=account(0,210,probe,rules,book,200,{},terms)
    assert [v[d//6]["status"] for d in (0,6,12,42)]==["close","open","bought","budget"]
    assert len(t)==1 and t[0]["entry"]==t[0]["exit"] and t[0]["sell"]==F("84.99")
    assert t[0]["debit"]==F(".6014006") and a["stops"]==1
    allowed=gate(rule,F(100),MAX,F(0))
    assert not gate(rule,F(100),F(".39"),F(0))
    assert not gate(dict(rule,quote_min=F(".56")),F(100),MAX,F(0))
    tape[14]=r(80)
    trade,_=liquidate(rule,tape,14,38,allowed,F(0))
    assert trade["reason"]=="stop" and trade["sell"]==F("79.92")
    tape[44]=(F(100),F(100),F(70),F(80))
    trade,_=liquidate(rule,tape,20,44,allowed,F(0))
    assert trade["reason"]=="time"
    for h in (22,44):
        for malformed in (None,(F(100),F(100),F(90),F(10))):
            damaged={**tape,h:malformed}
            try:
                liquidate(rule,damaged,20,44,allowed,F(0))
            except Withheld as error:
                assert error.debit==allowed[2]
            else:
                raise AssertionError("Bad bar did not retain the outstanding debit")
    print("Synthetic checks passed. Historical files remain unopened during synthetic tests.")


if __name__=="__main__":
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit("Run using Python 3.12 -B -I -S")
    action,=sys.argv[1:]
    assert action in ("test","seal","released","verify")
    verified(HERE.parent/"Plan.md",PLAN)
    if action in ("test","seal"):
        synthetic()
        if action=="seal":
            print("Code seal",freeze(True))
    else:
        print("Code seal",freeze(False))
        try:
            released(action=="released")
        except Withheld as reason:
            record("Withheld.txt",(str(reason)+"\n").encode(),True)
            raise
