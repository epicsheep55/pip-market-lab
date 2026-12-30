"""Accessible month-by-month rendering of the sealed standard-cost records."""
import calendar,csv
from decimal import Decimal as D
from pathlib import Path
from html.parser import HTMLParser
P=Path(__file__).resolve().parent
def read(name):
    with (P/name).open(encoding="utf-8") as file:return list(csv.DictReader(file))
primary=[r for r in read("Months.csv") if r['cost']=='standard' and r['omit']=='none']
monthly=[r for r in primary if r['policy']=='keep']
cash=[r for r in read('TimingLedger.csv') if r['cost']=='standard' and r['quantity_at']=='previous']
assert len(monthly)==len(cash)==120
money=lambda x: ('−' if x<0 else '')+'$'+f'{abs(x):,.0f}'
def table(title,body):
    return ('<div class="scroll" tabindex="0"><table><caption>'+title+'</caption><thead><tr><th scope="col">Year</th>'+
            ''.join('<th scope="col">'+s+'</th>' for s in list(calendar.month_abbr)[1:]+['Dec value'])+
            '</tr></thead><tbody>'+''.join(body)+'</tbody></table></div>')
change=[];counts={'hit':0,'loss':0,'up':0}
for i in range(10):
    cells=[]
    for r in monthly[i*12:i*12+12]:
        gain=D(r['gain']); c='loss' if gain<0 else 'hit' if gain>=4000 else 'up'
        counts[c]+=1
        cells.append(f'<td class="{c}">{money(gain)}</td>')
    change.append(f'<tr><th scope="row">{2016+i}</th>'+''.join(cells)+'<td class="end">'+money(D(r['net']))+'</td></tr>')
assert list(counts.values())==[51,41,28]
gain_table=table('Monthly gain or loss after modeled costs, with no withdrawals',change)
schedules=[]
for title,book,count in [('Reserve up to a year in advance',[r for r in primary if r['policy']=='annual'],41),
                         ('Monthly sales sized at the same close',[r for r in primary if r['policy']=='monthly'],55),
                         ('Monthly sales sized from the prior close',cash,48)]:
    items=[];total=0
    for i in range(5,10):
        group=book[i*12:i*12+12]
        assert all(int(r["day"][:4])==2016+i for r in group)
        cells=['<td class="hit">Paid</td>' if D(r['paid'])==4000 else '<td class="loss">Miss</td>' for r in group]
        total+=sum('Paid' in c for c in cells)
        items.append(f'<tr><th scope="row">{2016+i}</th>'+''.join(cells)+'<td class="end">'+money(D(group[-1]['net']))+'</td></tr>')
    assert total==count
    schedules.append(table(f'{title}  ·  {total} of 60 paid',items))
page='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pip • Monthly gains and bill dates</title>
<style>
*{box-sizing:border-box}body{background:#fbfaf6;color:#192f33;font:16px/1.45 "Segoe UI",sans-serif;margin:0}
main{width:min(1400px,96vw);margin:2rem auto 3rem}h1,h2{font-family:Georgia,serif;line-height:1.14;margin:.5em 0}h1{font-size:clamp(28px,3vw,46px)}
p{max-width:80ch}a{color:#106558}small{text-transform:uppercase;letter-spacing:.11em;font-weight:700}
.scroll{overflow:auto;margin:1.1em 0 1.5em}table{width:100%;border-spacing:3px;text-align:right;white-space:nowrap;font-size:clamp(12px,1.02vw,16px);font-variant-numeric:tabular-nums}
td,th{padding:.4em .55em}caption{text-align:left;font-weight:700;font-size:16px;margin-bottom:.4em}
th{color:#405457;background:#fbfaf6}tr th:first-child{text-align:left;position:sticky;left:0}
.end{font-weight:700;background:#e5e8e5}.loss{color:#822d28;background:#f6ded5}.hit{color:#fff;background:#156a5c}.up{color:#254c49;background:#e1eeea}
.legend{display:flex;flex-wrap:wrap;gap:.5rem;font-size:14px}.legend span{padding:.2rem .65rem}
footer{border-top:1px solid #ccd6cf;padding-top:.5rem;color:#455956;font-size:14px}
@media print{main{margin:0;width:100%}h1{font-size:22px}h2{font-size:18px}body,caption{font-size:12px}.scroll{overflow:visible;break-inside:avoid}table{font-size:9px;border-spacing:1px}td,th{padding:3px}*{print-color-adjust:exact}}
</style><main>
<small>Pip &nbsp; / &nbsp; December selections &nbsp; / &nbsp; Conditional history &nbsp; / &nbsp; 29 Dec 2026</small>
<h1>51 months reached $4,000. 41 lost money.</h1>
<p>One hypothetical $40,000 account followed the first three companies in each December report. Only 2024 had complete dated prices locally. Other months rely on public monthly observations and assumed trading dates. Amounts below are rounded to dollars.</p>
<div class="legend"><span class="hit">51 gains of $4,000 or more</span><span class="up">28 smaller gains</span><span class="loss">41 losses</span></div>
'''+gain_table+'''
<h2>Which $4,000 bills could be paid on time?</h2>
<p>Three separate paths started spending after five years of saving. Each began 2021 with $119,523 including claims. The same-close calculation assumes knowing the sale price when choosing how much to sell. The prior-close version first fell $113 short in March 2021. Skipping a bill left more money invested.</p>
'''+''.join(schedules)+'''
<footer><p>Each order costs $1 plus 0.05%. Balances include sales awaiting settlement and outstanding dividends. A payment requires cash available by the monthly deadline. No top-ups, taxes or currency costs. Two 2022 annual returns remain disputed. No executable prices or actual payments were verified.</p>
<a href="README.md">Summary</a> · <a href="Evidence.md">Evidence</a> · <a href="Months.csv">Monthly ledger</a> · <a href="TimingLedger.csv">Timing check</a></footer></main></html>'''
class Audit(HTMLParser):
    def __init__(self):super().__init__();self.n=0
    def handle_starttag(self,tag,attrs):
        if tag=='td':self.n+=1
        if tag=='a':assert (P/dict(attrs)['href']).is_file()
        assert tag not in ('script','iframe')
check=Audit();check.feed(page);check.close();assert check.n==25*13
out=P/'Calendar.html'
if out.exists():assert out.read_text(encoding='utf8')==page
else:out.write_text(page,encoding='utf8',newline='\n')
print('Verified monthly display and 180 scheduled bills.')
