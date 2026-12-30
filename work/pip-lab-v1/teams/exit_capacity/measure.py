"""Reporting and omission replays, always separate from the forward clock."""
from collections import Counter,defaultdict
from source import H,ZERO,START,STARTING,CHECK,PRIOR,END,TIMES,DATES,display,mon,need,CHARGE
from book import play


def drawdowns(rows, attr):
    top = None
    worst = maximum = ZERO
    peak_at=rows[0].hour
    dollar_from=dollar_to=pct_from=pct_to=peak_at
    for x in rows:
        val=getattr(x,attr)
        if val is None:
            return dict(peak=None,dd=None,dd_fraction=None,dd_from=None,dd_to=None,
                        frac_from=None,frac_to=None)
        if top is None or val>top:
            top=val
            peak_at=x.hour
        need(top>0,"peak")
        loss=top-val
        if loss>maximum:
            maximum=loss
            dollar_from,dollar_to=peak_at,x.hour
        if loss/top>worst:
            worst=loss/top
            pct_from,pct_to=peak_at,x.hour
    return dict(peak=top,dd=maximum,dd_fraction=worst,dd_from=display(dollar_from),
                dd_to=display(dollar_to),frac_from=display(pct_from),frac_to=display(pct_to))


def monthly(replay):
    result=[]
    group=defaultdict(list)
    for p in replay.points.values():
        if p.hour>=START:
            group[mon(p.hour)].append(p)
    for month,rows in group.items():
        first=replay.points[rows[0].hour-H]
        last=rows[-1]
        bought=[b for b in replay.buys if rows[0].hour<=b.E<=rows[-1].hour]
        pieces=[f for f in replay.fills if rows[0].hour<=f.t<=rows[-1].hour]
        sales=[x for x in pieces if x.qty]
        base=last.settled-first.settled
        need(base==sum((x.net for x in sales),ZERO),"monthly")
        result.append(dict(month=month,until=last.hour+H,hours=len(rows),complete=mon(last.hour+H)!=month,
                           purchases=len(bought),sale_orders=len(sales),closed=sum(x.left==0 for x in sales),
                           attempts=len(pieces),net=base,cash=last.cash,settled=last.settled,
                           mark=last.mark,basis=last.basis,positions=last.positions,queued=last.queued,
                           queued_basis=last.queued_basis))
    return result


def cycles(replay):
    groups=defaultdict(list)
    trades=[]
    for f in replay.fills:
        groups[f.D].append(f)
    for b in replay.buys:
        g=groups[b.D]
        if not g:
            continue
        need(len(g)==1+(g[-1].t-g[0].t)//H and g[0].t==g[0].due and len(set(x.due for x in g))==1,
             "skip attempt")
        need(all(x.t>x.E and x.symbol==b.symbol and x.qty>=0 for x in g),"sale binding")
        steps=[x for x in g if x.qty>0]
        left=b.qty
        for x in g:
            left-=x.qty
            need(left==x.left,"quantity")
        net=sum((x.net for x in g),ZERO)
        credit=sum((x.credit for x in g),ZERO)
        need(net==credit-b.debit+b.buy*left*(1+CHARGE),"cycle")
        trades.append(dict(D=b.D,symbol=b.symbol,E=b.E,qty=b.qty,debit=b.debit,due=g[0].t,
                           reason=g[0].reason,last=g[-1].t,sold_out=g[-1].left==0,
                           left=g[-1].left,attempts=len(g),orders=len(steps),delay=len(g)-1,
                           credit=credit,net=net,return_fraction=net/b.debit if not left else None,
                           drag=sum((x.drag for x in g),ZERO),over=sum(x.qty*x.sell>x.limit for x in g)))
    return trades


def evaluate(replay,months,trades,refs,original,window):
    label,a,b,period=window
    pts=[replay.points[i] for i in range(a-H,b,H)]
    before,last=pts[0],pts[-1]
    months=[x for x in months if a<x["until"]<=b]
    net=last.settled-before.settled
    closed=[x for x in trades if a<=x["last"]<b and x["sold_out"]]
    buys=[x for x in replay.buys if a<=x.E<b]
    attempts=[x for x in replay.fills if a<=x.t<b]
    sales=[x for x in attempts if x.qty>0]
    closes=[x for x in sales if x.left==0]
    scans=[x for x in replay.scans if a<=x.D<b]
    need(len(closed)==len(closes),"closed position count")
    need(net==sum((x.net for x in sales),ZERO)==sum((x["net"] for x in months),ZERO),"window net")
    tally=lambda k:sum((getattr(x,k) for x in sales),ZERO)
    need(tally("move")-tally("drag")==net,"window attribution")
    need(sum(m["complete"] for m in months)==period,"calendar")
    earned=Counter()
    for piece in sales:
        earned[piece.symbol]+=piece.net
    strongest=max(earned,key=earned.get) if earned else None
    top=earned.get(strongest,ZERO)
    baseline=None
    if refs[b].reason=="ok" and (a==START or refs[a].reason=="ok"):
        baseline = refs[b].value - (refs[a].value if a!=START else ZERO)
    old = original[replay.case.slots,replay.case.bp,label]
    states=Counter(x.state for x in scans)
    missing=sum(x.mark is None for x in pts[1:])
    delayed=[x for x in closed if x["delay"]>0]
    breach=[x for x in closed if 100*x["net"] < -15*x["debit"]]
    out=dict(period=label,from_utc=display(a),until=display(b),full_months=period,
             scans=len(scans),blocked_full=states["full"],held=states["held"],idle=states["no_signal"],
             rejected_D=states["close_turnover"],rejected_E=states["open_turnover"],buys=len(buys),
             sale_attempts=len(attempts),executions=len(sales),partial_fills=sum(x.left>0 for x in sales),
             no_fill=len(attempts)-len(sales),over_cap=sum(f.qty*f.sell>f.limit for f in sales),
             completed=len(closed),winning=sum(x["net"]>0 for x in closed),
             stops=sum(x["reason"]=="stop" for x in closed),worse_than_stop=len(breach),
             worst_trade=min((x["return_fraction"] for x in closed),default=None),
             delayed=len(delayed),delayed_stops=sum(x["reason"]=="stop" for x in delayed),
             delay_hours=sum(x["delay"] for x in delayed),max_delay=max((x["delay"] for x in delayed),default=0),
             max_waiting=max(x.queued for x in pts[1:]),max_held=max(x.positions for x in pts[1:]),
             unmatched=last.positions,queued=last.queued,unmatched_basis=last.basis,
             queued_basis=last.queued_basis,free=last.cash,settled=last.settled,marked=last.mark,
             marked_change=(last.mark-before.mark) if last.mark is not None and before.mark is not None else None,
             missing_marks=missing,net=net,gross=tally("move"),charge=tally("fees"),adverse=tally("adverse"),
             rounding=tally("tick"),cost=tally("drag"),average=net/period if period else None,
             above_cash=net>0,passive=baseline,above_passive=net>baseline if baseline is not None else None,
             original_net=old["net"],original_over=old["over"],original_n=old["count"],
             delta_vs_original=net-old["net"],
             up_months=sum(m["net"]>0 for m in months if m["complete"]),
             loss_months=sum(m["net"]<0 for m in months if m["complete"]),
             goal_months=sum(m["net"]>=4000 for m in months if m["complete"]),
             worst_month=min((m["net"] for m in months if m["complete"]),default=None),
             best_month=max((m["net"] for m in months if m["complete"]),default=None),
             positive_asset=strongest if top>0 else None,asset_gain=max(ZERO,top),
             target=period*4000 if period else None,shortfall=period*4000-net if period else None,
             reached=net>=period*4000 if period else None)
    for key in ("settled","mark"):
        out.update({key+"_"+k:v for k,v in drawdowns(pts,key).items()})
    if replay.case.rule=="patient":
        need(out["over_cap"]==0,"capacity")
    return out


def omit(replay,bars,rules,end,kind):
    """Pure hindsight check. Keep original accepted order IDs only, including open positions."""
    field={"trade":lambda f:f.D,"month":lambda f:mon(f.t),"name":lambda f:f.symbol}[kind]
    sales=[f for f in replay.fills if f.t<end and f.qty>0]
    sums=Counter()
    for f in sales:
        sums[field(f)]+=f.net
    key=min((k for k in sums if sums[k]>0),key=lambda k:(-sums[k],k),default=None)
    dropped={f.D for f in sales if field(f)==key}
    eligible={b.D:b.symbol for b in replay.buys if b.E<end and b.D not in dropped}
    revised=play(replay.case,bars,rules,None,end=end,subset=eligible,detail=False)
    net=revised.points[end-H].settled-STARTING
    original=replay.points[end-H].settled-STARTING
    need(set(b.D for b in revised.buys)<=eligible.keys(),"new admissions")
    return dict(months=12 if end==CHECK else 16,by=kind,choice=key,gain=sums[key] if key is not None else ZERO,
                omitted=len(dropped),omitted_net=sum((f.net for f in sales if f.D in dropped),ZERO),
                original=original,available=len(eligible),accepted=len(revised.buys),
                rejected=len(eligible)-len(revised.buys),closed=sum(f.left==0 for f in revised.fills),
                open_cost=revised.points[end-H].basis,queued=revised.points[end-H].queued,net=net,
                reached=net>=(48000 if end==CHECK else 64000))


def compare_rows(replay,months,refs):
    """Compact, canonical economic events for independently implemented replication."""
    tags=replay.case.labels()
    def row(kind,t,D,symbol,reason,qty,px,value,left):
        return dict(**tags,kind=kind,t=t,D=D,symbol=symbol,reason=reason,qty=qty,px=px,value=value,left=left)
    for b in replay.buys:
        yield row("buy",b.E,b.D,b.symbol,"",b.qty,b.buy,b.debit,b.qty)
    for f in replay.fills:
        yield row("sell",f.t,f.D,f.symbol,f.reason,f.qty,f.sell,f.credit,f.left)
    for m in months:
        yield row("end",m["until"],"","","",m["positions"],m["cash"],m["settled"],m["mark"])
    for x in DATES:
        ref=refs[x]
        yield row("passive",x,START,"SOL",ref.reason,ref.qty,ref.px,ref.value,ref.left)
