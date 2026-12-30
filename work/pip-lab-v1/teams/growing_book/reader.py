"""A self-contained offline reader for the four sealed PIP-195 histories."""
from base64 import b64encode
from datetime import datetime
import csv
import io
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from dates import HERE, COMPUTED, by_case, TITLES, num
from archive import HOUR, START, RATES, file, month_shift, timestamp, save, require, runtime

DATES = "61d747cabefc6a4bfde921ea9575a1f1ccee140b2a9b91d129b8abd7509bdaa4"
LABELS = dict(standard="Standard",stress="Higher",lower="Thin")
ORDER = ("majors/validation","majors/later","solana/validation","solana/later")
NOTES = {
    "majors/validation":"Four direct changes of strategy. Two months gained and four lost. ZEC was the only asset with positive total proceeds above cost.",
    "majors/later":"Long hold supplied every sale. Without the 11 April ZEC gain, the remaining sales lost 3.30¢ in total.",
    "solana/validation":"Three active months, three losses. Skipping months helped the comparison with Adaptive mix. Cash still finished ahead.",
    "solana/later":"The June WIF position sold during July’s cash instruction. A missing RAY price prevented a full comparison with Adaptive mix."
}


def dollar(value,k=2):
    return "$"+num(value,k) if value is not None else "Unknown"


def cents(value,k=2):
    if value is None:
        return "Unknown"
    sign = "−" if value<0 else "+" if value>0 else ""
    return f"{sign}{abs(value)/10000:.{k}f}¢"


def tone(value):
    return "up" if value and value>0 else "down" if value and value<0 else ""


def month_name(ym,style="%b"):
    return datetime.fromisoformat(ym+"-01").strftime(style)


def chart(data,period,key):
    group,phase = key.split("/")
    lo, hi = -1.50,1.00
    width,top,bottom = 690,9,189
    start, end = timestamp(period[0]["month"]), timestamp(month_shift(period[-1]["month"],1))
    x = lambda t: width*(t-start)/(end-start)
    y = lambda amount: top+(hi-(amount-START)/1e6)*(bottom-top)/(hi-lo)
    out = ['<div class="graphic"><div class="axis">']
    for n in range(9_000_000,6_499_999,-500_000):
        out.append(f'<span style="top:{y(n)/2:.2f}%">{dollar(n)}</span>')
    out.append('</div><div class="plot"><svg role="img" aria-label="Settled balance after each sale under three cost assumptions" viewBox="0 0 690 200" preserveAspectRatio="none">')
    for n in range(9_000_000,6_499_999,-500_000):
        out.append(f'<path class="{"base" if n==START else "grid"}" d="M0 {y(n)}H{width}"/>')
    for r in period[1:]:
        out.append(f'<path class="monthline" d="M{x(timestamp(r["month"])):.2f} {top}V{bottom}"/>')
    for kind in ("lower","stress","standard"):
        path = [f"M0 {y(START)}"]
        for o in by_case(data["Positions"],group,phase,kind):
            path.append(f'H{x(int(o["observed"])+HOUR):.3f}V{y(int(o["settled_after"])):.3f}')
        path.append(f"H{width}")
        out.append(f'<path class="line {kind}" d="{" ".join(path)}"/>')
    out.append('</svg><div class="months">')
    for r in period:
        t = timestamp(r["month"])
        t1 = timestamp(month_shift(r["month"],1))
        out.append(f'<span style="width:{100*(t1-t)/(end-start):.4f}%">{month_name(r["month"])}</span>')
    out.append('</div></div></div>')
    return "".join(out)


def monthly(period):
    out = ['''<div class="history"><h3>Six monthly decisions</h3><p class="small">Open a month for the evidence behind the choice and any sale carried over.</p>
    <table><thead><tr><th>Month</th><th>New entries</th><th class="room">Prior net</th><th class="room">First buy</th><th class="room">Buys / sales</th><th>Net</th><th>Settled</th></tr></thead><tbody>''']
    for r in period:
        i = r["group"]+"-"+r["month"]
        previous = month_name(r["prior_month"],"%B %Y")
        net = r["net"]
        source = r["prior_chosen_net"] if r["role"] else r["prior_best_with_sales_net"]
        prior = cents(source) if r["role"] else "—"
        e = r["roles_eligible"]
        winner = (f'{r["role_name"]} led with {r["prior_chosen_sales"]} closed sales and {cents(source,4)}.'
                  if r["role"] else f'No positive score. The best eligible role with a sale earned {cents(source,4)}.')
        warn = (f' Roles {r["roles_excluded"].replace(" ",", ")} were unavailable. A full ranking is unknown.' if e<12 else
                " Two missing WIF openings were canceled. Complete prices could change the comparison." if r["prior_canceled"] else "")
        carry = f' A prior {r["brought_forward_symbol"][:-4]} purchase settled for {cents(r["brought_forward_net"],4)}.' if r["brought_forward_sales"] else ""
        first = f'{r["first_ticket_cents"]}¢' if r["purchases"] else "—"
        out.append(f'''<tr class="summary"><td><button type="button" data-row="{i}" aria-expanded="false" aria-controls="{i}" aria-label="Show details for {month_name(r["month"],"%B %Y")}"><span aria-hidden="true">+</span>{month_name(r["month"])}</button></td><td>{r["role_name"]}{"<sup>†</sup>" if warn else ""}</td><td class="room">{prior}</td><td class="room">{first}</td><td class="room">{r["purchases"]} / {r["sales"]}</td><td class="{tone(net)}">{cents(net)}</td><td>{dollar(r["ending_settled"],3)}</td></tr>
        <tr id="{i}" class="detail" hidden><td colspan="7"><div><p><b>{previous} evidence</b> · {winner} {e} of 12 roles were eligible. {r["prior_pending"]} pending outcomes stayed out of the score. Opening prices covered {r["prior_bars_observed"]:,} of {r["prior_bars_expected"]:,} observations.{warn}</p>
        <p><b>{month_name(r["month"],"%B %Y")} result</b> · {r["purchases"]} purchases, {r["sales"]} sales, {r["idle"]} idle and {r["busy"]} occupied reviews. First buy {first}. Costs on sales came to {r["costs"]/10000:.4f}¢.{carry} Settled balance {dollar(r["ending_settled"],6)}. Cash outside open holdings {dollar(r["outside_cash"],6)}.</p></div></td></tr>''')
    warning = " † Incomplete original histories or canceled prior openings make a complete-data comparison uncertain." if any(r["roles_excluded"] or r["prior_canceled"] for r in period) else ""
    out.append(f'</tbody></table><p class="caption">Prior net is the chosen role’s earlier paper result. This month’s net includes any earlier purchase sold now.{warning}</p></div>')
    return "".join(out)


def section(data,period,key,i):
    g,p = key.split("/")
    case = {k:by_case(data["Accounts"],g,p,k)[0] for k in RATES}
    s = case["standard"]
    fixed = by_case(data["Accounts"],g,p,sizing="Flat")[0]
    original = by_case(data["Accounts"],g,p,policy="Role11",sizing="Flat")[0]
    sol = data["Controls"][key+"/standard"]["sol_final"]
    bridge = data["Attribution"][key+"/standard"]["bridge"]
    changes = (("Skipping months",bridge["timing"] if bridge else None),
               ("Changing roles",bridge["roles"] if bridge else None),
               ("Resizing tickets",s["net"]-fixed["net"]))
    comp = (("Variable tickets",s["final"]),("Fixed 62¢",fixed["final"]),
            ("Adaptive mix at 62¢",original["final"]),("One SOL purchase",sol),("Cash",START))
    costs = "".join(f'<div><span class="key {k}"></span>{LABELS[k]}<strong>{dollar(case[k]["final"],4)}</strong></div>' for k in RATES)
    delta = "".join(f'<div><dt>{label}</dt><dd class="{tone(v)}">{cents(v,4)}</dd></div>' for label,v in changes)
    comparisons = "".join(f'<div><dt>{label}</dt><dd>{dollar(v,4)}</dd></div>' for label,v in comp)
    return f'''<section class="window" id="window{i}" aria-labelledby="switch{i}" {"hidden" if i!=1 else ""}>
    <h2>{TITLES[key]}</h2>
    <div class="split"><div class="chartbox">
    <div class="eyebrow">Settled balance · Standard charges</div>
    <div class="total"><strong>{dollar(s["final"],4)}</strong><span class="{tone(s["net"])}">{cents(s["net"])} &nbsp; {s["net"]/80000:+.2f}%</span></div>
    {chart(data,period,key)}
    <div class="legend">{costs}</div></div>
    <aside><div class="eyebrow">Standard comparisons</div><dl>{comparisons}</dl>
    <div class="eyebrow">Difference from Adaptive mix</div><dl>{delta}</dl>
    <p class="caption">Skip months first, then change roles, then resize. Each step keeps the preceding changes.</p></aside></div>
    <div class="take"><div><b>{s["sales"]}</b> settled sales</div><div><b>{s["stake_min"]//10000}–{s["stake_max"]//10000}¢</b> purchase range</div><div><b>{s["drawdown_pct"]:.2f}%</b> drawdown</div><div><b>{s["losing_months"]}/6</b> losing months</div></div>
    <p class="finding">{NOTES[key]}</p>{monthly(period)}</section>'''


def render():
    evidence = json.loads(file(HERE/"Dates.json",DATES))
    proofs = json.loads(file(HERE/"Computed.json",COMPUTED))["files"]
    data = {name:json.loads(file(HERE/(name+".json"),proofs[name+".json"])) for name in ("Accounts","Attribution","Controls")}
    data["Positions"] = list(csv.DictReader(io.StringIO(file(HERE/"Positions.csv",proofs["Positions.csv"]).decode())))
    content = file(HERE/"Choices.csv",evidence["files"]["Choices.csv"])
    choices = [{k:(int(v) if v.lstrip("-").isdigit() and k!="roles_excluded" else v) for k,v in r.items()}
               for r in csv.DictReader(io.StringIO(content.decode()))]
    require(len(choices)==24)
    sections, switches = [], []
    for i,key in enumerate(ORDER):
        period = [r for r in choices if r["group"]+"/"+r["phase"]==key]
        sections.append(section(data,period,key,i))
        name, span = TITLES[key].split(" · ")
        switches.append(f'''<button id="switch{i}" class="pick" aria-controls="window{i}" aria-pressed="{str(i==1).lower()}"><b>{name} · {"Later" if i%2 else "Earlier"}</b><span>{span}</span></button>''')
    css = (HERE/"Report.css").read_text(encoding="utf8")
    js = (HERE/"Report.js").read_text(encoding="utf8")
    digest = b64encode(sha256(js.encode()).digest()).decode()
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; form-action 'none'; base-uri 'none'">
<title>How $8 changed over six months · Pip Research 195</title><style>{css}</style></head>
<body><main><header><div class="brand"><svg aria-hidden="true" width="27" height="27" viewBox="0 0 27 27"><rect fill="#0a5957" width="27" height="27" rx="6"/><path d="M5 20h5v-6h6V8h6" fill="none" stroke="#eff591" stroke-width="2.6"/><circle cx="22" cy="8" r="2" fill="#eff591"/></svg>Pip <span>Research &nbsp; / &nbsp; 195</span></div><div class="right">Historical simulation <button id="print">Print all</button></div></header>
<div class="intro"><div><h1>How $8 changed over six months</h1><p>Only one account finished ahead. Larger purchases cut its gain by 0.55¢. Higher charges erased the profit.</p></div>
<div class="counts"><div><b>1 <small>/ 4</small></b>beat cash</div><div><b>25 <small>/ 100</small></b>sales per later test</div></div></div>
<nav aria-label="Choose a six-month period">{"".join(switches)}</nav>{"".join(sections)}
<footer><h3>What the simulation assumes</h3><div class="notes">
<p><b>One continuous account.</b> On the first of each month at midnight UTC, choose the best positive result from the previous month’s settled paper sales. Otherwise pause new entries. A held position keeps its original exit. Each purchase is 7.75% of settled equity rounded down to cents.</p>
<p><b>Identical choices, different costs.</b> Each leg costs 20 basis points and $0.0031 at standard, 50 and $0.0062 at higher, or 10 and $0.00031 at thin. The chart follows settlements. Intratrade changes are unknown.</p>
<p><b>Research only.</b> The dates were previously examined and periods overlap. Both later accounts missed the minimum of 100 sales. The original broad venue minimum exceeded every modeled ticket. No live rule changed.</p></div>
<div class="links"><a href="README.md">Full findings</a><a href="Timeline.md">Monthly evidence</a><a href="Choices.csv">Dated table</a><a href="Concentration.csv">Concentration</a><a href="second_reader/Review.md">Independent replay</a><a href="counterexample/Review.md">Timing checks</a></div></footer>
</main><script>{js}</script></body></html>\n'''.encode()


if __name__=="__main__":
    runtime()
    body = render()
    require(sys.argv[1:]==["run"])
    print(save("Growth.html",body))
