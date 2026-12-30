"""Build an offline view of the independently checked PIP-284 ledgers."""
import csv
import json
from calendar import month_abbr
from datetime import date
from pathlib import Path

ROOT=Path(__file__).resolve().parent
funds=("MSTY","NVDY","YMAX","SPYI")
costs={"base":"0.10% each way","free":"No trading charge","higher":"0.50% each way"}
models={"chart_then_nport":"Shareholder chart","nport":"SEC monthly returns"}
summary=json.loads((ROOT/"Summary.json").read_text(encoding="utf-8"))


def load(name):
    with (ROOT/name).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def money(x):
    return "Unpriced" if x is None else ("−" if x<0 else "")+f"${abs(x):,.2f}"


def monthlabel(s):
    d=date.fromisoformat(s+"-01")
    return month_abbr[d.month]+" "+str(d.year)


def tag(value):
    return "muted" if value is None else ("down" if value<0 else "up")


def cells(cost,h):
    out=[]
    for s in funds:
        x=summary["cash"][cost]["calendar_"+s]["checkpoints"][str(h)]
        cash=x["net_received"]
        assert x["full"]==0 and x["drawn"]==cash
        left=x["left_after_capped_draws"]
        held=x["wealth_cash_held"]
        change=x["pnl_incl_receivables"]
        pending=x["pending"]
        assert max(cash,held or 0)<50000
        roc=summary["feasibility"][s]["pct_paid_roc"]
        chart=f'<i class="cash" style="width:{cash/500:.5f}%"></i>'
        if left is not None:
            chart+=f'<i class="left" style="width:{left/500:.5f}%"></i>'
        else:
            chart+='<span class="missing">Exit unpriced</span>'
        unit=f'{x["shares"]:,} units at close'
        out.append(f'''<article class="fund">
          <div><b>{s}</b><small>{unit}</small></div>
          <div class="track" aria-hidden="true">{chart}</div>
          <div><small>Cash paid</small><b>{money(cash)}</b></div>
          <div><small>After spending</small><b>{money(left)}</b></div>
          <div><small>Gain incl. claims</small><b class="{tag(change)}">{money(change)}</b></div>
          <div class="rn"><small>{money(pending)} unpaid at close  ·  {roc:.2f}% of 2025 payouts classified as return of capital</small></div>
        </article>''')
    hidden="" if cost=="base" and h==12 else " hidden"
    return f'<div class="cashcase" data-fee="{cost}" data-h="{h}"{hidden}>'+''.join(out)+'</div>'


stock=load("StockSales.csv")
fund=load("AlternativeTiming.csv")


def paths(cost,model):
    a=[r for r in stock if r["scenario"]==cost and r["start"]=="2023-10-31"
       and r["fraction"]=="0" and r["floor"]=="0"]
    bp=summary["cases"][cost]["one_way_bps"]
    b=[r for r in fund if r["case"]=="NVDY" and int(r["cost_bps"])==bp
       and r["guard"]=="0" and r["series"]==model]
    assert len(a)==len(b)==24 and [r["month"] for r in a]==[r["month"] for r in b]
    dates=[monthlabel(r["month"]) for r in a]
    lines=[[40000]+[float(x["net_left"]) for x in a],
           [40000]+[float(y["net_remaining"]) for y in b]]
    assert all(0<=x<=80000 for line in lines for x in line)
    def xy(i,n):
        return f"{65+i*34:.2f},{296-n/300:.2f}"
    chart=[]
    for n in (0,20000,40000,60000,80000):
        y=296-n/300
        style="floorline" if n==40000 else "grid"
        chart.append(f'<path d="M65 {y:.2f} H881" class="{style}"/><text x="55" y="{y+5:.2f}" text-anchor="end">${n//1000}k</text>')
    for i in (0,6,12,16,24):
        label={0:"Start",6:"Apr 24",12:"Oct 24",16:"Feb 25",24:"Oct 25"}[i]
        chart.append(f'<text x="{65+i*34}" y="323" text-anchor="middle">{label}</text>')
    for i,series in enumerate(lines):
        c=("stock","fundline")[i]
        pts=" ".join(xy(j,x) for j,x in enumerate(series))
        chart.append(f'<polyline points="{pts}" class="{c} curve"/>')
        for j,n in enumerate(series):
            x,y=xy(j,n).split(",")
            title=("NVDA","NVDY")[i]+" "+(dates[j-1] if j else "at start")+" "+money(n)
            chart.append(f'<circle class="{c} dot" cx="{x}" cy="{y}" r="3"><title>{title}</title></circle>')
    row,marks=[],[]
    for i,(x,y) in enumerate(zip(a,b,strict=True),1):
        left=lines[0][i]
        right=lines[1][i]
        row.append(f'<tr><th>{dates[i-1]}</th><td>{money(float(x["paid_out"]))}</td><td>{money(left)}</td><td>{money(float(y["draw"]))}</td><td>{money(right)}</td></tr>')
        label=f"{dates[i-1]}  ·  NVDA {money(left)}  ·  NVDY {money(right)}"
        hidden="" if i==12 else " hidden"
        marks.append(f'<p class="readout" data-n="{i}"{hidden}>{label}</p>')
    default="" if cost=="base" and model=="chart_then_nport" else " hidden"
    return f'''<div class="linecase" data-fee="{cost}" data-model="{model}"{default}>
       <div class="pane"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 928 338" role="img" aria-label="Twenty-four ending balances. The full values follow in the monthly table.">
       <title>Balances after modeled withdrawals</title>{''.join(chart)}
       <line class="guide" x1="473" x2="473" y1="18" y2="296"/>
       </svg></div>
       <div aria-live="polite">{''.join(marks)}</div>
       <details><summary>All monthly payments and balances</summary>
       <div class="tablebox"><table><thead><tr><th>Month</th><th>NVDA paid</th><th>NVDA left</th><th>NVDY paid</th><th>NVDY left</th></tr></thead><tbody>{''.join(row)}</tbody></table></div></details>
    </div>'''


def options(values):
    return "".join(f'<option value="{k}">{v}</option>' for k,v in values.items())


template=(ROOT/"View.template.html").read_text(encoding="utf-8")
repl={"{{COSTS}}":options(costs),"{{MODELS}}":options(models),
      "{{FUNDS}}":"\n".join(cells(k,h) for k in costs for h in (12,16)),
      "{{PATHS}}":"\n".join(paths(k,m) for k in costs for m in models)}
for key,value in repl.items():
    assert template.count(key)==1
    template=template.replace(key,value)
(ROOT/"Payouts.html").write_text(template,encoding="utf-8")
print("Offline report built for",len(costs)*2,"cash and",len(costs)*len(models),"withdrawal views.")
