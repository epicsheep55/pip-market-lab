"""Build self-contained sales practice page from the graded examples."""
from html import escape
from grade import BASE, read, load, check
from decimal import Decimal

def money(x):
    x=int(x)
    return ('−' if x<0 else '')+'$'+'{0:,.2f}'.format(Decimal(abs(x))/100)

CASES={
'Reed':(
    'The current report deducts the listed discount from every unit. Include tax in sales.',
    'Row 101 now has four units and a $1.75 line discount. The December 14 register now shows $59.00. Everything else stays unchanged.',
    'The extra deductions were two copies of $1.30 and one of $0.55. Add $3.15 to the old total. The corrected lines are $37.25, $9.35 and $6.05. Both dates match.',
    'Row 101 becomes $49.65. Add $9.35 and $6.05. The old calculation took an extra $5.80, made up of three times $1.75 and one $0.55. Both dates still match.'),
'Kite':(
    'The current report adds the stated tax on top of each line. The buyer has not specified whether reported sales should include the embedded tax.',
    'The buyer confirms that the report should exclude embedded tax. There are no other changes.',
    'Prices already contain tax. The report counted it twice. The register measures collections and cannot settle the reporting convention. Ask whether sales should include or exclude the tax already collected.',
    'Remove the $2.30 that the old calculation added on top. The remaining $25.30 agrees with the register. Exclude the $2.30 embedded in that amount to meet the confirmed definition.'),
'Moss':(
    'The current report adds all rows as positive amounts. Include tax in sales.',
    'The register is corrected to $30.00 on December 17 and $12.50 on December 18. The pending event now uses ID 101 instead of 103.',
    'The old calculation wrongly counted the pending amount. After excluding it, events exceed the register by $0.50 on December 17 and fall short by $0.50 on December 18. The differences cancel for the period. Ask which dates and amounts the source owner can confirm.',
    'ID 101 is now used twice, including the pending row. Stop before removing pending events. Ask for distinct verified IDs or a corrected export, then rerun all daily comparisons.'),
'Juniper':(
    'The current report adds all rows as positive amounts. Include tax in sales. This example revisits an earlier exercise.',
    'Append refund 115 on December 13 for one unit at $19.00 with no discount or tax. Leave the daily register unchanged.',
    'Remove $140.00 pending and reverse the sign of $145.00 in refunds. That second adjustment lowers the old total by $290.00. All seven dates match, including the negative day.',
    'The December 13 event total drops $19.00 below the unchanged register. Ask for confirmation of the refund and an independent updated register. A revised sales figure must wait.')
}

CSS="""
:root{color-scheme:light;--ink:#152e34;--teal:#115b55;--line:#ccd9d7;--gray:#475f65}
*{box-sizing:border-box}body{margin:0;font:17px/1.5 system-ui,'Segoe UI',sans-serif;color:var(--ink);background:#f4f6f3}
main{max-width:880px;margin:auto;padding:32px 20px 54px}header{border-top:5px solid var(--teal);padding-top:16px}
h1,h2,p{margin:0 0 .7em}h1{font:600 clamp(32px,5.7vw,50px)/1.07 Georgia,serif;letter-spacing:-.025em;max-width:700px}
h2{font-size:1.35rem}strong,b{font-weight:650}
.tag{font-size:.74rem;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--teal);margin:0 0 12px}
a{color:var(--teal);text-underline-offset:3px}a:focus-visible,summary:focus-visible{outline:3px solid #bc6700;outline-offset:4px}
nav{display:flex;gap:10px 24px;flex-wrap:wrap;margin:20px 0 26px;font-weight:650}
section{background:#fff;border:1px solid var(--line);border-radius:14px;margin:18px 0;padding:clamp(14px,3.5vw,26px)}
ol{margin:0;padding-left:1.4em}li+li{margin-top:.5rem}.small,figcaption,footer{font-size:.92rem;color:var(--gray)}
.number,td,th{font-variant-numeric:tabular-nums}figure{margin:16px 0}figcaption{margin-bottom:6px}
table{border-collapse:collapse;width:100%;font-size:.94rem;white-space:nowrap}
td,th{border-bottom:1px solid #d8e2e0;text-align:right;padding:6px 8px}th{background:#edf4f2;font-weight:650}
td:first-child,th:first-child,td:nth-child(3),th:nth-child(3){text-align:left}
.scroll{max-width:100%;overflow-x:auto}.reg{margin-bottom:20px}
details{border-top:1px solid var(--line);padding:12px 0}summary{cursor:pointer;color:var(--teal);font-weight:700}
details p{margin-top:10px;margin-bottom:0}.answer{border-left:4px solid var(--teal);padding-left:14px;margin:14px 0}
.hold{border-left-color:#bc6700}.note{background:#f3f6ef;padding:14px 16px;border-radius:8px}.case h2{font-size:1.55rem;margin-bottom:8px}
footer{padding:20px 0}footer a{margin-right:14px}
@media(max-width:510px){main{padding:20px 10px}td,th{padding:6px 5px}table{font-size:.83rem}}
@media print{body{background:#fff;font-size:10pt}main{padding:0;max-width:none}nav,.skip{display:none}section{break-inside:avoid;border-radius:0;margin:10px 0;padding:14px}.case{break-before:page}td,th{padding:3px}.scroll{overflow:visible}summary{color:#000}}
"""

def build():
    results=load(BASE/'results/Grade.json')['rounds']
    folder=BASE/'buyer'
    events=read(folder,'events')
    controls=read(folder,'register')
    out=['''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Which sales totals can you release? | Private practice</title><style>''',CSS,'''</style></head>
<body><main id="top"><header><p class="tag">Private practice · Four fictional shops · USD</p>
<h1>Which sales totals can you release?</h1>
<p>Choose one shop. Start a timer before reading its records. Rebuild the old number, write down the correction or the question that blocks it, then open the change. Retest the same method before checking both answers.</p>
<p class="small">Allow up to 60 minutes for one small repair, its explanation and one revision. Keep your time on paper. This page stores nothing. The records are invented.</p></header>
<nav aria-label="Choose a shop">''']
    for name in CASES:
        out.append(f'<a href="#{name}">{name}</a>')
    out.append('''</nav><section><h2>What the buyer has confirmed</h2><ol>
<li>Check event IDs within each shop, including pending rows. A repeated ID stops that report. Other shops may reuse IDs.</li>
<li>Multiply units by the unit price. Subtract the discount once per line. Add sales, subtract refunds and ignore pending events on the dates shown.</li>
<li>Prices include tax. Compare each day with the register before removing any tax. A difference on even one date stops the report.</li>
<li>When requested, remove embedded tax once per line, reversing its sign on refunds. If the buyer has not chosen a tax definition, ask before releasing a figure.</li>
</ol><p class="small" style="margin:16px 0 0">All dates are in December 2026. The amounts here are dollars. The optional source files use cents.</p></section>''')
    for i,(name,(brief,change,first,second)) in enumerate(CASES.items(),1):
        base=results['questions'][name]
        later=results['retest'][name]
        out.append(f'''<section id="{name}" class="case"><p class="tag">Exercise {i} of 4</p>
<h2>{name} <span class="number">· {money(base["old_cents"])}</span></h2>
<p>{escape(brief)}</p>
<figure><figcaption>{name} events · Each discount and tax amount is for the whole row.</figcaption>
<div class="scroll" tabindex="0" role="region" aria-label="{name} events"><table aria-label="{name} sales events"><thead><tr>''')
        for column in ['Dec','ID','Event','Units','Unit price','Discount','Tax']:
            out.append(f'<th scope="col">{column}</th>')
        out.append('</tr></thead><tbody>')
        for e in events:
            if e['shop']!=name:
                continue
            cells=[str(int(e['date'][-2:])),e['event_id'],e['type'],e['units'],money(e['unit_cents']),money(e['discount_cents']),money(e['tax_cents'])]
            out.append('<tr>'+''.join('<td>'+escape(v)+'</td>' for v in cells)+'</tr>')
        control=' &nbsp;·&nbsp; '.join(f'<span style="white-space:nowrap">Dec {int(c["date"][-2:])} <b>{money(c["collected_cents"])}</b></span>' for c in controls if c['shop']==name)
        out.append(f'''</tbody></table></div></figure>
<p class="reg"><b>Daily register</b><br>{control}</p>
<details><summary>Open the buyer’s change</summary><p>{escape(change)}</p>
<p>The old method now reports <b>{money(later["old_cents"])}</b>. Decide again before opening the answer.</p></details>
<details><summary>Check both decisions</summary>''')
        for label,record,why in [('Original',base,first),('After the change',later,second)]:
            expected=record['required']
            hold=expected['status']=='hold'
            outcome='Hold the report' if hold else 'Release '+money(expected['sales_cents'])
            out.append(f'<div class="answer {"hold" if hold else "release"}"><b>{label} · {outcome}</b><p>{escape(why)}</p></div>')
        out.append('</details><a class="skip small" href="#top">Choose another shop</a></section>')
    out.append('''<section><h2>One more test before trusting a total</h2>
<p>Suppose Reed’s old $49.50 report is still on file, but the shop disappears from both the events and the register. Is it safe to report zero?</p>
<details><summary>Check the missing shop</summary><p><b>Hold.</b> Both files can omit the same records. A tested script wrongly called the full $49.50 an overstatement. Confirm the expected shops and dates independently. Ask for a complete export or an explicit zero-activity confirmation with a zero register. Reproduce the old number before explaining the difference.</p>
<p>Even matching dates can hide a missing sale. An independent daily event count gives you another check.</p></details></section>
<section><h2>Could the repair pay for your time?</h2>
<p>Write down your minutes for diagnosis, correction, checking, revision and explanation. A correct answer here shows only that you handled this example. For a fair timing test, try another unfamiliar report without reading its answers.</p>
<p class="note">At a hypothetical $95 fee, 80% credit, 98% collection and $5 direct cost leave $69.48. Subtract $40 per hour of delivery time and $10 for every 15-minute inquiry, including the successful one.</p>
<p>One hour of delivery and one inquiry leave <b>$19.48</b>. Two failed inquiries before the win turn that into a <b>$0.52 loss</b>. Fixed costs, reversals and taxes could reduce it further.</p>
<p class="small">Twenty wins with no failed inquiries leave $389.60 after that time allowance. Neither the price nor the demand has been demonstrated. No sale took place.</p></section>
<footer>Private exercise · PIP-305 · 29 December 2026<br><a href="buyer/Brief.md">Source rules</a>
<a href="buyer/events.csv">Events</a><a href="buyer/register.csv">Register</a><a href="buyer/reports.csv">Old reports</a><a href="README.md">Experiment results</a></footer></main></body></html>''')
    return ''.join(out)+'\n'

if __name__=='__main__':
    path=BASE/'Practice.html'
    text=build()
    if path.exists():
        check(path.read_text(encoding='utf-8')==text,'Existing page differs')
    else:
        path.write_text(text,encoding='utf-8',newline='\n')

