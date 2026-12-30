"""Rebuild one-time buyout, finite control, and royalty alternatives independently."""
from check import HERE, BASE, F, read, digest, norm
import csv
import json
import math
from collections import defaultdict


def buyout():
    path = BASE/"handoff"/"Results.json"
    data = read(path)
    overhead, setup = (12+4+4)*40, 10*40
    collection = 0.96
    se = math.sqrt((260*(1-.13)+200*(1-.10))/2000**2)
    monthly = (4000+overhead)/collection
    year1 = (48000+12*overhead+setup)/(10*collection)
    assert abs(data["min_ongoing_fee"]-monthly) <= .005
    assert abs(data["min_fee_year1"]-year1) <= .005
    assert abs(data["se"]-se) < 1e-12
    assert len(data["cases"])==6
    for k,reported in enumerate(data["cases"]):
        rate = .03 if k<3 else .03-1.96*se
        keep = (0,.5,1)[k%3]
        pilot = 2000*60*rate-100
        future = max(0,4000*60*rate*keep-200)
        estimate = .30*(pilot+3*future)
        paid = estimate*collection
        def persistence(fee):
            return (fee/.3-pilot+3*200)/(3*4000*60*rate)
        expected = dict(rate=rate,retained=keep,pilot_margin=pilot,future_monthly_margin=future,
                        one_off=estimate, ongoing_net=paid-overhead,
                        year1_total=paid*10-12*overhead-setup,
                        year1_one_missed=paid*9-12*overhead-setup, net16=paid*14-16*overhead-setup,
                        qualifying_months=14 if paid-overhead>=4000 else 0,
                        required_persistence=persistence(monthly),
                        year1_required_persistence=persistence(year1))
        assert set(expected)==set(reported)
        for name,value in expected.items():
            tolerance = 1e-6 if "persistence" in name or name in ("rate","retained") else .00501
            assert abs(value-reported[name]) <= tolerance, (k,name,value,reported[name])
    return dict(cases=6,min_fee=monthly,min_fee_y1=round(year1,2),half_persistence_y1=data["cases"][1]["year1_total"],
                lower_half_persistence_y1=data["cases"][4]["year1_total"],source_sha256=digest(path))


def finite():
    root=BASE/"earnin"/"short_window"
    path=root/"Results.json"
    data=read(path)
    out={}
    for key in ("0.05","0.0"):
        remain=1-F(key)
        span=1+remain+remain**2
        served=sum((12-j)*remain**j for j in range(3))
        paid=sum((10-j)*remain**j for j in range(3))
        hours=10+12*(12+4)+4*served
        annual=paid*1008-hours*40
        ceiling=6*(1008-160)-160-480*6/span
        fee=((4000+640)/span+160)/F("0.96")
        expected=dict(earned=1050*served,paid=1050*paid,cash=1008*paid,hours=hours,net=annual,
                      steady_net=span*(1008-160)-640,steady_active=span,steady_hours=16+4*span,
                      ideal_max_sustained_month=ceiling,signings_needed_to_fill=6/span,
                      fee_needed_at_1_signing=fee,margin_share_needed=fee/3500)
        for field,value in expected.items():
            assert abs(data[key][field]-value)<=F(1,200),(key,field,data[key][field],value)
        out[key]=dict(annual=annual,steady=expected["steady_net"],ceiling=ceiling)
    return dict(cases=out,source_sha256=digest(path))


def growth():
    path=BASE/"royalty"/"Growth.json"
    data=read(path)
    def net(g):
        return 4642*.98*sum((1+g/100)**(i//4)*(.4 if i==34 else 1)/4 for i in range(35))-39600
    for row in data["scenarios"]:
        amount=net(float(row["illustrative_annual_growth_pct"]))
        assert abs(row["net_after_cost_at_expiry"]-amount)<=.005
        assert abs(row["net_including_time"]-amount+860)<=.005
        assert abs(row["monthly_average_net_after_time"]-(amount-860)/103.2)<=.005
    thresholds={"growth_pct_for_nominal_break_even":0,"growth_pct_for_break_even_after_time":860,
                "growth_pct_for_term_average_target_after_time":860+4000*103.2}
    for key,goal in thresholds.items():
        rate=float(data[key])
        assert net(rate-.0000005)<=goal<=net(rate+.0000005)
    return {key:data[key] for key in thresholds}|dict(source_sha256=digest(path))


def royalties():
    root=BASE/"royalty"
    summary=read(root/"Summary.json")
    for key,value in summary["sha256"].items():
        assert digest(root/key)==value
    tables=defaultdict(list)
    with (root/"Monthly.csv").open(encoding="utf-8-sig",newline="") as f:
        for row in csv.DictReader(f):
            tables[row["asset"]+"/"+row["scenario"]].append(row)
    assert set(tables)==set(summary["scenarios"]) and len(tables)==17
    assert 39600+max(500,39600*.01)==40100
    assert 40000-37500+9719+2*37500==87219
    checks=0
    errors=[]
    def verify(value,wanted,label):
        nonlocal checks
        checks += 1
        if abs(F(value)-wanted) > F(1,200):
            errors.append([label,float(value),float(wanted)])
    for slug,rows in tables.items():
        asset,test=slug.split("/")
        photo=asset=="photo"
        open_cash=F(2500 if photo else 400)
        annual=F((1719 if test=="without_license" else 9719) if photo else 4642)
        fraction=F(1,2) if test in ("half","combined") else F(1)
        friction=F(0) if test=="no_charges" else F(1,20) if test in ("higher_cost","combined") else F(1,50)
        retention=F(3,4) if test in ("annual_decay","combined") else F(1)
        lag=3 if test in ("lag","combined") else 0
        omit=test in ("missing_largest","combined")
        checks_due={2+lag+3*j if photo else 1+lag+3*j: j for j in range(5 if photo else 34)}
        if not photo:
            checks_due[104+lag]=34
        assert len(rows)==(16 if photo else 104+lag)
        last=open_cash
        gross,admin,hours=F(0),F(0),F(4)
        for t,row in enumerate(rows,1):
            assert t==int(row["m"])
            date_month=(2016*12+11 if photo else 2022*12+1)+t-1
            assert row["period"]==f"{date_month//12:04d}-{date_month%12+1:02d}"
            current=F(0)
            if t in checks_due:
                j=checks_due[t]
                hours+=F(1,2)
                if not (omit and j==0):
                    current=annual*fraction/4*(retention**(j//4))*(F(2,5) if j==34 else F(1))
            service=99 if (photo and test!="no_charges" and (t-1)%12==0) else 0
            gross+=current
            admin+=service
            due=gross*(1-friction)-admin
            end=F(row["cash"])
            net=F(row["net_flow"])
            assert end-last==net==F(row["modeled_receipt_before_charges"])-F(row["modeled_friction"])-F(row["admin"])
            verify(end,open_cash+due,slug+f"/{t}/cash")
            verify(row["admin"],service,slug+f"/{t}/admin")
            verify(row["owner_hours_to_date"],hours,slug+f"/{t}/owner_hours")
            last=end
            if t in (12,16,len(rows)):
                point=summary["scenarios"][slug]["checkpoints"][str(t)]
                for field,expected in dict(receipts_before_charges=gross,net_receipts=due,
                                           administration=admin,cash_excluding_unpriced_rights=open_cash+due,
                                           no_exit_proceeds_net_vs_cash_less_time=open_cash+due-40000-40*hours).items():
                    verify(point[field],expected,slug+f"/{t}/"+field)
    assert not errors,(len(errors),errors[:16])
    return dict(scenarios=len(tables),months=sum(map(len,tables.values())),checks=checks,
                standard_trademark_purchase=40100,waiver_expiry_loss=round(4642*8.6*.98-39600,2),
                photo_net_without_major_license=round((9719-8000)*.98-99,2),
                checksums={x:digest(root/x) for x in ("Summary.json","Monthly.csv")})


if __name__=="__main__":
    report=norm(dict(single_payment=buyout(),three_month_limit=finite(),royalties=royalties(),royalty_growth=growth()))
    print(report)
    (HERE/"Alternatives.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
