"""PIP-192. Exact arithmetic only. No prices, forecasts, accounts, finance services or network."""
from fractions import Fraction
from datetime import UTC,datetime
from decimal import Decimal,localcontext,ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent


def require(condition,detail):
    if not condition:
        raise ValueError(detail)


def digest(name):
    return sha256((HERE/name).read_bytes()).hexdigest()


def lock(name,value):
    path=HERE/name
    if path.is_file():
        require(json.loads(path.read_bytes())["sealed"]==value,"Changed evidence "+str(path))
    else:
        blob=json.dumps({"utc":datetime.now(UTC).isoformat(),"sealed":value},
                        sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)
        with path.open("xb") as target:
            target.write((blob+"\n").encode())
    return digest(name)


def price(value):
    value=Fraction(value)
    with localcontext() as ctx:
        ctx.prec=40
        return str((Decimal(value.numerator)/Decimal(value.denominator)).quantize(Decimal(".01"),rounding=ROUND_HALF_UP))


def sequence(order,withdraw):
    amount=Fraction(3_000_000)
    months=[]
    for pct in order:
        change=amount*Fraction(pct,100)
        amount+=change-withdraw
        months.append(dict(percent=pct,market_change=price(change),withdrawal=withdraw,end=price(amount)))
    return dict(months=months,ending=price(amount))


def calculate():
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,"Use Python 3.12 -B")
    study,guide=json.loads((HERE/"Sources.json").read_bytes())["sources"]
    terms=study["observed"]
    rate=terms["initial_annual_basis_points"]
    years=terms["years"]
    require((rate,years,terms["modeled_percent_funds_remaining_probability"])==(390,30,90),"Study scope")
    require(study["research_edition"]==2025 and study["published"][:10]=="2025-12-03","Publication")
    require(guide["publisher"]=="FINRA","Definition")
    freeze=lock("Inputs.json",{name:digest(name) for name in ["Plan.md","Sources.json","income.py"]})
    monthly=10_000
    annual=12*monthly
    def need(bp):
        return Fraction(annual*10_000,bp)
    examples=[]
    for bp in (300,350,390,400):
        funds=need(bp)
        require(funds*Fraction(bp,10_000)==annual,"Round trip")
        examples.append(dict(basis_points=bp,starting_usd=price(funds),study_case=bp==rate))
    base=need(rate)
    examples_by_capital=[]
    for principal in (1_000_000,2_000_000,3_000_000):
        year=Fraction(rate*principal,10_000)
        examples_by_capital.append(dict(principal=principal,year1=price(year),average_month=price(year/12)))
    require(examples_by_capital[0]["year1"]=="39000.00","Source example")
    both = {"loss_first":(-5,5),"gain_first":(5,-5)}
    fixed={label:sequence(order,monthly) for label,order in both.items()}
    idle={label:sequence(order,0) for label,order in both.items()}
    require({r["ending"] for r in idle.values()}=={"2992500.00"},"Sequence equality without spending")
    require(Decimal(fixed["gain_first"]["ending"])-Decimal(fixed["loss_first"]["ending"])==1000,
            "Order with withdrawals")
    full,piece=divmod(base,monthly)
    need_30=monthly*12*years
    short=need_30-base
    require(full==307 and base==full*monthly+piece and 0<piece<monthly and short>0,"Zero real return")
    with localcontext() as ctx:
        ctx.prec=40
        annualized=(Decimal("1.31")**(Decimal(1)/3)-1)*100
    require(price(Fraction(annualized))=="9.42","Annualization cross-check")
    return dict(input_hash=freeze,unit="USD before personal tax and separate expenses",
          monthly=monthly,first_year=annual,illustrations=examples,year1_at_published_rate=examples_by_capital,
          fixed_month_end_withdrawals=fixed,no_withdrawal=idle,
          zero_real_return=dict(years=years,months=years*12,required=need_30,complete_months=full,
              last_partial=price(piece),gap=price(short)),
          target_pct_on_eight_dollars=100*monthly//8,finra_annualized_percent=price(Fraction(annualized)),
          approved_rule=False,confirmed_trades=0)


if __name__=="__main__":
    answer=calculate()
    print("PIP-192 checks",lock("Results.json",answer))
    print(json.dumps(answer,indent=2))
