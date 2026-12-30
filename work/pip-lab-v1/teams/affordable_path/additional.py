"""Separate arithmetic supplement on the immutable Adaptive mix schedules."""
import csv
from datetime import UTC,datetime
from decimal import Decimal as D
from fractions import Fraction
import json
import os
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import route_check as a

PRIMARY="accd97822602d75e27eb67580b5fbcccb784161bb23bf5e600064b78af82bf37"
PRIMARY_FREEZE="df9a1e8cb2a2d1ed9f9176d1951602f62e0266c5e003bfdc5d9490adbd0eff60"
ALLOWED={"AdditionSeal.json","Costs.json","Comparison.json","Handoff.json"}


def restrict(event,args):
    if event.startswith(("socket.","subprocess.","os.system","os.spawn","os.remove","os.rename","os.mkdir")):
        raise PermissionError("no requests or other changes")
    if event=="open" and args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
        p=Path(args[0]).resolve()
        if p.parent!=HERE or p.name not in ALLOWED or not args[2]&os.O_EXCL:
            raise PermissionError("named study outputs, create only")


def save(name,data):
    assert name in ALLOWED and (HERE/name).resolve()==HERE/name
    path=HERE/name
    body=(json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")
    if not path.exists():
        with path.open("xb") as handle:
            handle.write(body)
    assert path.read_bytes()==body
    return a.digest(path)


def seal(mode):
    assert sys.version_info[:2]==(3,12) and __debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site
    assert a.digest(HERE/"Freeze.json")==PRIMARY_FREEZE and a.digest(HERE/"Evidence.json")==PRIMARY
    assert a.manifest()==a.read(HERE/"Freeze.json")["sha256"]
    binding={k:a.digest(HERE/k) for k in ("Additional.md","additional.py","Evidence.json","Freeze.json")}
    if mode=="freeze" and not (HERE/"AdditionSeal.json").exists():
        save("AdditionSeal.json",dict(utc=datetime.now(UTC).isoformat(),sources=binding))
    assert binding==a.read(HERE/"AdditionSeal.json")["sources"]
    return a.digest(HERE/"AdditionSeal.json")


def converted(price,lamports):
    n,d=Fraction(str(price)).as_integer_ratio()
    assert n>0 and d>0 and lamports in a.LAMPORTS
    return -((-n*lamports)//(1000*d))


def allowed(cash,fee):
    return a.TICKET+2*fee<=min(820000,cash//10)


def threshold():
    def move(bp):
        return a.gross(1+bp/10000,10)-a.TICKET-620
    minimum=Fraction(620621*10000**2,620000*9990**2)-1
    assert 30<minimum*10000<31 and move(30)<=0<move(31)
    assert converted(62.22,5000)==312 and converted(62.2,5000)==311 and converted(62,5000)==310
    assert allowed(6206200,310) and not allowed(6206199,310)
    return dict(fraction=str(minimum),percent=f"{float(100*minimum):.8f}",
                at_30bp=move(30),at_31bp=move(31),flat=move(0))


def run():
    check=a.read(HERE/"Evidence.json")
    assert check==a.run(a.manifest())
    coverage=a.read(a.ROOM/"Coverage.json")
    bar=a.tape()
    groups={}
    floors={sym:[] for sym in a.SYMBOLS}
    for phase in a.PHASES:
        key="majors|11|"+phase
        left=coverage[key]["start"]+a.HOUR
        right=coverage[key]["end_exclusive"]-a.HOUR
        p=check["periods"][phase]
        with (a.ROOM/"Sales.csv").open("r",newline="",encoding="ascii") as fh:
            schedule=[r for r in csv.DictReader(fh) if r["key"]==key]
        assert len(schedule)==p["starts"]
        for r in schedule:
            ratio=float.fromhex(r["ratio_hex"])
            floors[r["symbol"]].append((D(".61938")*D(str(ratio)),phase))
        pair=sum(p["assets"][symbol]["lower_net"] for symbol in ("TAOUSDT","ZECUSDT"))
        others=sum(v["lower_net"] for sym,v in p["assets"].items() if sym not in ("TAOUSDT","ZECUSDT"))
        assert pair+others==p["cases"]["lower"]["net"]
        scenarios={}
        def sol(t):
            b=bar("SOLUSDT",t)
            assert b is not None,"missing proxy leaves supplement unresolved"
            return b[0]
        for lamports in a.LAMPORTS:
            fees_in=[]
            fees_out=[]
            gains=[]
            cash=a.START
            blocked=None
            minimum_headroom=None
            for order,r in enumerate(schedule,1):
                buy=converted(sol(int(r["entry"])),lamports)
                fee_limit=min(820000,cash//10)
                margin=fee_limit-a.TICKET-2*buy
                if not allowed(cash,buy) and blocked is None:
                    blocked=dict(n=order,decision=a.utc(int(r["decision"])),required=a.TICKET+2*buy,allowance=fee_limit)
                if blocked is None:
                    minimum_headroom=margin if minimum_headroom is None else min(margin,minimum_headroom)
                sell=converted(sol(int(r["sale"])),lamports)
                gain=int(r["base_10"])-buy-sell
                fees_in.append(buy)
                fees_out.append(sell)
                gains.append(gain)
                cash+=gain
            assert cash-a.START==sum(gains)==p["cases"]["lower"]["net"]+p["cases"]["lower"]["fixed_total"]-sum(fees_in+fees_out)
            passive=a.gross(sol(right)/sol(left),10)-a.TICKET-converted(sol(left),lamports)-converted(sol(right),lamports)
            assert allowed(a.START,converted(sol(left),lamports))
            best=max(0,max(gains))
            scenarios[str(lamports)]=dict(total_entry=sum(fees_in),total_sale=sum(fees_out),fixed_total=sum(fees_in+fees_out),
                                         net=sum(gains),positive=sum(g>0 for g in gains),best=best,less_best=sum(gains)-best,
                                         passive=passive,first_block=blocked,minimum_funded_headroom=minimum_headroom,
                                         funded_cash=cash if blocked is None else None)
        groups[phase]=dict(TAO_ZEC=pair,remaining_five=others,scenarios=scenarios)
    minima={}
    for symbol,values in floors.items():
        v,p=min(values)
        assert all(v*a.MICRO<f["items"][symbol]["minimum"] for f in check["field"])
        minima[symbol]=dict(sale_usd=f"{v:.6f}",minimum_usd_12_places=f"{v:.12f}",period=p,sales=len(values))
    return dict(seal=seal("check"),units="microdollars except sale_usd, minimum_usd_12_places and indicated ratios",
                threshold=threshold(),sale_minima=minima,periods=groups)


if __name__=="__main__":
    assert sys.argv[1:] in (["freeze"],["calculate"],["check"])
    sys.addaudithook(restrict)
    mode=sys.argv[1]
    threshold()
    print("supplement seal",seal(mode))
    if mode!="freeze":
        if mode=="check":
            assert (HERE/"Costs.json").is_file()
        print("verified cases",save("Costs.json",run()))
