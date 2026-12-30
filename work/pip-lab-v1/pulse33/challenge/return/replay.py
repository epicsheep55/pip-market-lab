"""Zero-funded replay and conditional settlements. No transfer, market read or orders."""
import csv, io, json, runpy, sys
from datetime import date, timedelta
from decimal import Decimal as D, localcontext, ROUND_FLOOR, ROUND_CEILING
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent
LAB = MAIN.parents[1]
CENT = D(".01")
Z = D(0)
SEALS = {
    "Plan.md": "ea980becc952f463a442f6d09b63c3fdc6ba1cf2a2f46e665a4dac3fb0af65b4",
    "ProxyPlan.md": "0d82a2f7ccd0a98449064304986a85bf9e9875314eaf7910328620156ac23a92",
    "../Result.json": "80d0f22971a4c17472fad08638e8ae5a182c24da42808793c21f3ebfe21215f4",
    "../simulate.py": "bdc4d67e026824c175be14dac0ec5c68a333f844b7f269f08d005a03b5c4b9e0",
}
FUND_COLUMNS = ("SPAXX", "VMRXX", "VUSXX")


def need(condition, cause):
    if not condition:
        raise ValueError(cause)


def pin(p, expected):
    need(sha256(p.read_bytes()).hexdigest()==expected,p.name+" drift")


def usd(v):
    return format(v,".2f")


def floor(v):
    return v.quantize(CENT,rounding=ROUND_FLOOR)


def slices(earned):
    need(earned.is_finite() and earned >= 0 and earned == floor(earned),"cash must be whole cents")
    return [floor(earned * D(w)) for w in (".4",".4",".1",".1")]


def permitted(earned):
    return sum(debit>=10 for debit in slices(earned))


def sufficient(amount,locked):
    step=D("0.0001")
    rate=(100*D(amount)/locked).quantize(step,rounding=ROUND_CEILING)
    need(floor(locked*(rate-step)/100)<amount<=floor(locked*rate/100),"percentage rounding")
    return format(rate,".4f")


def funding(start, end, receipts):
    # Only an isolated synthetic gate. Unverified, noncash and principal entries are disallowed.
    accepted=Z
    seen=set()
    for uid,kind,earned,paid,status,dollars in receipts:
        need(uid not in seen and dollars.is_finite() and dollars==floor(dollars),"receipt integrity")
        seen.add(uid)
        if (kind=="new_core_cash" and status is True and start<=earned<=paid<=end):
            accepted += dollars
    return max(Z,accepted)


def negatives(start,end):
    day=timedelta(days=1)
    rejected=[
        ("old","new_core_cash",start-day,start,True,D(100)),
        ("delay","new_core_cash",end,end+day,True,D(100)),
        ("later","new_core_cash",end+day,end+day,True,D(100)),
        ("bad_clock","new_core_cash",end,start,True,D(100)),
        ("capital","principal",start,end,True,D(100)),
        ("old_gain","locked_gain",start,end,True,D(100)),
        ("failed","failed_growth",start,end,True,D(100)),
        ("mark","unsettled",start,end,True,D(100)),
        ("rumor","new_core_cash",start,end,1,D(100)),
    ]
    need(funding(start,end,rejected)==0,"funding contamination")
    eligible=("new","new_core_cash",start,end,True,D(100))
    fee=("fee","new_core_cash",end,end,True,-CENT)
    need(funding(start,end,[eligible])==100 and funding(start,end,[fee])==0,"cash sign")
    need(permitted(funding(start,end,[eligible,fee]))==2,"fee wipes out eligibility")
    try:
        funding(start,end,[eligible,eligible])
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate")
    expected={"0.00":0,"24.99":0,"25.00":2,"99.99":2,"100.00":4}
    for x,n in expected.items():
        need(permitted(D(x))==n and sum(slices(D(x)))<=D(x),"threshold")
    return dict(synthetic_only=True,ignored=[r[0] for r in rejected],duplicate_refused=True,
                negative_net_credited_usd="0.00",allowed_debits_by_surplus=expected,
                one_cent_fee_on_100_leaves_eligible=2)


def archive(days):
    # This optional diagnostic is local, uses the existing pinned CPython reader
    # and reads only dates and null counts. No installation or extension loading.
    d=LAB/"multi_asset"
    pin(d/"Daily.parquet","89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b")
    binary=d/"vendor"/"_duckdb.cp312-win_amd64.pyd"
    pin(binary,"ffe044f49e846c9b5336e106e6bd40aef09a2e2bc4c8685561844dce74361023")
    sys.path.insert(0,str(d/"vendor"))
    try:
        import _duckdb as db
    finally:
        del sys.path[0]
    need(Path(db.__file__).resolve()==binary,"reader location")
    cfg={"allow_unsigned_extensions":"false","autoinstall_known_extensions":"false",
         "autoload_known_extensions":"false","threads":"1","max_temp_directory_size":"0B"}
    with db.connect(":memory:",config=cfg) as con:
        table=con.read_parquet(str(d/"Daily.parquet"))
        cond=f""""Date"::DATE between DATE '{days[0]}' and DATE '{days[-1]}'"""
        quotes=table.filter(cond).project('"Date"::DATE,SPAXX,VMRXX,VUSXX').fetchall()
    need([r[0] for r in quotes]==days,"archive calendar discrepancy")
    fields={s:sum(row[i] is not None for row in quotes) for i,s in enumerate(FUND_COLUMNS,1)}
    need(len(days)==253 and sum(fields.values())==0,"reassess coverage before proceeding")
    return dict(first=str(days[0]),last=str(days[-1]),sessions=len(days),nonmissing=fields,
                missing_per_column=len(days),valid_returns=0,adjusted_return_pct=None)


def annual(rows,budget):
    end=rows[-1]["settled"]
    mult=end/budget
    return dict(terminal_usd=usd(end),net_usd=usd(end-budget),months=len(rows),
        fees_usd=usd(sum(r["fees"] for r in rows)),
        cumulative_pct=format((mult-1)*100,".6f"),
        annual_equivalent_pct=format((mult**(D(12)/len(rows))-1)*100,".6f"))


def receipts(key,rows,stop,writer):
    start,budget,cost,_=key
    initial=prev=peak=D(budget)
    old=Z
    all_change=Z
    retired=False
    for r in rows:
        q=r["settled"]
        all_change+=r["change"]
        peak=max(peak,q)
        locked=floor((peak-initial)/2)
        need(q==r["after_cost"] and r["peak"]==peak and r["core"]==locked,"cash flow")
        need(locked-old==r["locked_step"]>=0 and abs(q-r["growth_cash"]-locked)<D("1e-38"),"Core")
        need(abs((prev+r["change"])-q)<D("1e-38") and abs(q-initial-all_change)<D("1e-38"),"P&L")
        need(r["buys"]==r["sales"] and prev>=old,"funding")
        if retired:
            need(q==prev and not any(r[f] for f in ("buys","fees","locked_step","skipped")),"retired")
        elif q<=D(".8")*peak:
            need(stop==r["month"],"stop date")
            retired=True
        need(retired==bool(stop and stop<=r["month"]),"stop transition")
        cash_fields=(prev,prev-old,r["fees"],r["change"],q,peak,r["locked_step"],locked,r["growth_cash"])
        writer.writerow([start,budget,cost,r["month"],*[format(v,"f") for v in cash_fields],
                         r["buys"],r["sales"],r["skipped"],int(retired)])
        old,prev=locked,q


def replay():
    for file,digest in SEALS.items():
        pin(HERE/file,digest)
    sim=runpy.run_path(str(MAIN/"simulate.py"))
    report,trace=sim["build"]()
    need(report==json.loads((MAIN/"Result.json").read_bytes()),"frozen report")
    inputs=sim["read_inputs"]()
    sessions=sim["panel"](*inputs)
    cal={s["month"]:i for i,s in enumerate(sessions)}
    archive_result=None
    synthetic=None
    cases=[]
    file=io.StringIO(newline="")
    writer=csv.writer(file,lineterminator="\n")
    writer.writerow("start budget cost month open_cash open_growth fees net_change conditional_cash "
                    "peak core_addition core growth_cash buys sales below_minimum retired_at_close".split())
    with localcontext() as ctx:
        ctx.prec=80
        for row in report["cases"]:
            if row["policy"]!="Guard":
                continue
            key=(row["start"],row["budget_usd"],row["cost"],"Guard")
            opening,budget,cost,_=key
            stop=row["stop_month"]
            guard=trace[key]
            monthly=trace[key[:3]+("Monthly",)]
            lock=trace[key[:3]+("Lock",)]
            receipts(key,guard,stop,writer)
            summary=dict(start=opening,budget_usd=budget,cost=cost,stop=stop,
                         guard=annual(guard,D(budget)),monthly=annual(monthly,D(budget)),
                         below_minimum=row["below_minimum"],eligible_return_count=0)
            cases.append(summary)
            if not stop:
                summary["reason"]="no simulated entry" if not row["simulated_buys"] else "no stop"
                continue
            # Only the first stop, the calendar then fixes the first possible opportunity.
            t=cal[stop]
            next_settlement=sessions[t+1]["fund_in"]
            base=sessions[t+1]["fund_out"]
            begin=sessions[t+1]["coin_out"]+timedelta(days=1)
            finish=sessions[t+13]["coin_out"]
            next_date=sessions[t+14]["fund_in"]
            days=[d for d in inputs[0] if base<=d<=finish]
            need(str(begin)=="2020-05-01" and str(finish)=="2021-04-30" and
                 str(next_date)=="2021-05-07","calendar")
            if archive_result is None:
                archive_result=archive(days)
                synthetic=negatives(begin,finish)
            need(str(base)==archive_result["first"] and str(days[-1])==archive_result["last"],"clock")
            q=next(i for i,r in enumerate(guard) if r["month"]==stop)
            need(guard[:q+1]==lock[:q+1],"counterfactual path change before stop")
            locked=guard[q]["core"]
            credited=funding(begin,finish,[])
            need(credited==0 and permitted(credited)==permitted(Z)==0,"unauthorized return")
            def recovery(threshold):
                for i in range(q+1,len(lock)):
                    if lock[i]["settled"]>=threshold:
                        return dict(month=lock[i]["month"],months_after_stop=i-q,
                            lock_usd=usd(lock[i]["settled"]),excess_vs_guard_usd=usd(lock[i]["settled"]-guard[i]["settled"]))
                return None
            summary.update(reason="no documented attributable post-stop receipt",core_at_stop_usd=usd(locked),
                settlement_assumed_by=str(next_settlement),from_date=str(begin),through_date=str(finish),
                sole_fifth_session=str(next_date),earned_usd=None,credited_usd=usd(credited),
                zero_surplus_control_credited_usd=usd(Z),eligible_debits=permitted(credited),
                principal_reused_usd=usd(Z),conditional_cash_end_usd=usd(guard[-1]["settled"]+credited),
                control_cash_end_usd=usd(guard[-1]["settled"]),unchanged_cash_months=len(guard)-q-1,
                minimum_surplus_usd={"two_funds":"25.00","four_assets":"100.00"},
                required_net_pct_on_locked_cash={str(v):format((100*D(v))/locked,".10f") for v in (25,100)},
                first_sufficient_pct_at_four_places={str(v):sufficient(v,locked) for v in (25,100)},
                lock_only_principal_recovery=recovery(D(budget)),
                lock_only_prior_peak_recovery=recovery(guard[q]["peak"]),
                lock_only_terminal_excess_usd=usd(lock[-1]["settled"]-guard[-1]["settled"]))
        need(len(cases)==8 and sum(c["stop"] is not None for c in cases)==2,"case membership")
    written=file.getvalue().encode("ascii")
    need(len(written.splitlines())==433,"guard months")
    return dict(research_only=True,orders=0,simulated_reentries=0,series=archive_result,controls=synthetic,
        snapshots=cases,guard_months=432,guard_csv_sha256=sha256(written).hexdigest(),
        interpretation="Unknown cash return. Zero evidence-based funding. Compounding includes inactive months."),written


if __name__=="__main__":
    print(json.dumps(replay()[0],sort_keys=True,allow_nan=False))
