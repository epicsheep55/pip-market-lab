"""Display verified integer records in dollars. No new trades, marks or assumptions."""
from pathlib import Path
import csv
import io
import json
import sys
from html import escape
from decimal import Decimal
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sources import HERE,read,check,month,when,digest,write,MONTHS,BOUNDS

RECEIPT='32486656dc737bbe07d13294f0f2214b776ad7421e488361a846accae6615d1f'
TABLES='5c6a5b361f5b59ae6f7fce3d44a4ad75c6b30279f82b48abfa1e58d5146e9312'


def usd(value):
    if value is None:
        return ''
    check(type(value) is int)
    return format(Decimal(value)/1_000_000,'.6f')


def csvbytes(rows):
    output=io.StringIO(newline='')
    csvout=csv.DictWriter(output,fieldnames=list(rows[0]),lineterminator='\n')
    csvout.writeheader()
    csvout.writerows(rows)
    value=output.getvalue()
    check(len(list(csv.DictReader(io.StringIO(value))))==len(rows))
    return value.encode('ascii')


def table_data(paths):
    ledgers,records=[],[]
    for case in ['moving','flat']:
        for rate in ['standard','lower','higher']:
            path=paths[case+'|'+rate]
            check(path['full']['first_block'] is None and path['full']['no_best_block'] is None)
            for i,row in enumerate(path['monthly']):
                check(row['opening']+row['net']==row['end']==row['cash_end']+row['open_cost'])
                check(row['month']==MONTHS[i])
                pct=Decimal(100)*row['net']/row['opening']
                ledgers.append(dict(case=case,rate=rate,utc_month=row['month'],opening_usd=usd(row['opening']),
                                    purchases=row['buys'],sales=row['n'],net_usd=usd(row['net']),
                                    settled_close_usd=usd(row['end']),cash_close_usd=usd(row['cash_end']),
                                    open_debit_usd=usd(row['open_cost']),spent_usd=usd(row['debits']),
                                    recovered_usd=usd(row['credits']),net_pct_of_opening=format(pct,'.8f'),
                                    reached_4000=row['net']>=4_000_000_000,reached_10000=row['net']>=10_000_000_000))
            for label,months in [('year',12),('full',16)]:
                x=path[label]
                check(x['end']==path['monthly'][months-1]['end']==40_000_000_000+x['net'])
                check(x['net']==sum(c['net'] for c in path['monthly'][:months]))
                records.append(dict(case=case,rate=rate,months=months,net_usd=usd(x['net']),end_usd=usd(x['end']),
                                    gross_usd=usd(x['gross']),fixed_usd=usd(x['fixed']),
                                    proportional_usd=usd(x['proportional']),sol_change_usd=usd(x['sol']),
                                    peak_to_trough_usd=usd(x['draw']),best_sale_usd=usd(x['best']),
                                    net_without_best_usd=usd(x['no_best_net']),minimum_ticket_usd=usd(x['minimum']),
                                    maximum_ticket_usd=usd(x['maximum']),sales=x['n'],positive_sales=x['wins'],
                                    positive_months=x['positive'],negative_months=x['negative'],
                                    months_reaching_4000=x['four'],months_reaching_10000=x['ten']))
    check(len(ledgers)==96 and len(records)==12)
    return {'MonthlyUSD.csv':csvbytes(ledgers),'AccountsUSD.csv':csvbytes(records)}


def svg(paths):
    plan=paths['moving|standard']
    left,width=110,1056
    column=width/16
    def axis(idx):
        return left+idx*column
    def barheight(amount):
        return 437-amount/1_000_000*.065
    def order_y(amount):
        return 760-(amount/1_000_000-3000)*.30
    objects=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1220 881" role="img" aria-labelledby="title desc">',
             '<title id="title">Changing purchase size did not produce a $4,000 month</title>',
             '<desc id="desc">The best standard month was October 2025, up $3,308.36. Seven months lost money. Purchase size ranged from $3,085.17 to $3,474.29 on 331 sales.</desc>',
             '<rect width="1220" height="881" fill="white"/>',
             '<g font-family="Segoe UI, Arial, sans-serif" font-variant-numeric="tabular-nums">']
    def txt(x,y,text,size=14,fill='#223246',weight=400,anchor='start'):
        objects.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{escape(text)}</text>')
    def line(x,y,x2,y2,color='#e5eaef',stroke=1,dash=None):
        extra=f' stroke-dasharray="{dash}"' if dash else ''
        objects.append(f'<path d="M{x:.2f} {y:.2f} L{x2:.2f} {y2:.2f}" fill="none" stroke="{color}" stroke-width="{stroke}"{extra}/>')
    def rect(x,y,w,h,color):
        check(w>0 and h>0 and x>=0 and y>=0 and x+w<1220 and y+h<881)
        objects.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{color}"/>')
    txt(36,43,'No month reached $4,000 with all gains retained',30,'#142e43',700)
    txt(36,76,'Starting balance $40,000   •   7.75% of settled equity per purchase   •   Standard charges   •   August 2025 to November 2026',16)
    txt(36,118,'Monthly change after costs',20,'#142e43',650)
    txt(axis(6),152,'FIRST YEAR',13,'#476175',650,'middle')
    txt(axis(14),152,'CONTINUATION',13,'#476175',650,'middle')
    for y,h in [(164,364),(610,150)]:
        rect(axis(12),y,column*4,h,'#f2f6fa')
        line(axis(12),y,axis(12),y+h,'#8597a6',1.6,'5 4')
    for level in range(-1000,4001,1000):
        y=barheight(level*1_000_000)
        label=('−' if level<0 else '')+'$'+f'{abs(level):,}'
        txt(94,y+5,label,14,'#455a6f',600 if level==4000 else 400,'end')
        line(left,y,left+width,y,'#566c84' if level in (0,4000) else '#dfe7ed',
             1.6 if level in (0,4000) else 1,'7 4' if level==4000 else None)
    for i,m in enumerate(plan['monthly']):
        net=m['net']
        y0,y1=barheight(0),barheight(net)
        center=axis(i+.5)
        paint='#117265' if net>=0 else '#b14a2d'
        rect(center-20,min(y0,y1),40,abs(y0-y1),paint)
        mark=('+' if net>=0 else '−')+f'{abs(net)/1e6:,.0f}'
        txt(center,y1-8 if net>=0 else y1+19,mark,14,paint,600,'middle')
    txt(36,582,'Purchase size at each decision',20,'#142e43',650)
    txt(axis(16),582,'Blue = moving     •     Dashed = fixed $3,100',15,'#375574',500,'end')
    for level in range(3000,3501,100):
        y=order_y(level*1_000_000)
        txt(94,y+5,'$'+f'{level:,}',14,'#455a6f',400,'end')
        line(left,y,left+width,y,'#63798b' if level==3100 else '#dfe7ed',
             1.7 if level==3100 else 1,'7 4' if level==3100 else None)
    limits=[when(m) for m in MONTHS]+[BOUNDS[-1]]
    marks=[]
    for trade in plan['trades']:
        t,p=trade[0],trade[7]
        i=MONTHS.index(month(t))
        x=axis(i+(t-limits[i])/(limits[i+1]-limits[i]))
        y=order_y(p)
        check(left<=x<=left+width and 610<=y<=760)
        marks.append(f'{x:.2f},{y:.2f}')
    check(len(marks)==331)
    objects.append('<polyline points="'+' '.join(marks)+'" stroke="#285ea6" stroke-width="2.4" stroke-linejoin="round" fill="none"/>')
    names=['Aug','Sep','Oct','Nov','Dec','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov']
    for i,label in enumerate(names):
        for y in (541,786):
            txt(axis(i+.5),y,label,14,'#384d61',550,'middle')
    for x,y,label in [(0,5,'2025'),(5,16,'2026')]:
        line(axis(x)+6,800,axis(y)-6,800,'#a3b0bf',1.2)
        txt(axis((x+y)/2),820,label,14,'#384d61',600,'middle')
    txt(36,859,'USD, rounded for display. Each sale counts in its closing month. Historical prices do not establish an executable fill.',15)
    objects.append('</g></svg>')
    data=('\n'.join(objects)+'\n').encode()
    ET.fromstring(data)
    return data


if __name__=='__main__':
    files=json.loads(read(HERE/'Receipt.json',RECEIPT))['files']
    confirmed=json.loads(read(HERE/'replay/Table-check.json',TABLES))['bound']['tables']
    for name,proof in confirmed.items():
        check(files[name]==proof['sha'])
        read(HERE/name,files[name])
    source=json.loads(read(HERE/'Paths.json',files['Paths.json']))
    rendered=table_data(source)
    rendered['Months.svg']=svg(source)
    proof={file:write(file,blob) for file,blob in rendered.items()}
    print(write('Publication.json',dict(tables=TABLES,receipt=RECEIPT,
          script=digest(read(HERE/'display.py')),documents=proof)),proof)
