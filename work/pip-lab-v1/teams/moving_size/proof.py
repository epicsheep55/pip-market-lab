"""Check the presentation against the independently reconstructed paths, including dollar conversions."""
from pathlib import Path
from decimal import Decimal
import io
import csv
import re
import json
import sys
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sources import HERE,LAB,digest,check,read,write
from display import RECEIPT,TABLES

PINS={'Receipt.json':RECEIPT,'replay/Table-check.json':TABLES,
      'Seal.json':'0d7057275b168f27e9ccba90b7434886b9cca8988d7814680325635f142bdac7',
      'Match.json':'aa9a707107e59499e4723308136402c6c99e8d0790ed08a050fad7cc78bdc32a',
      'Publication.json':'aa73256c3b8d3045c88deac8c15088288c3412c1217d0bb0d807180979c38848',
      'replay/Receipt.json':'0c9ee9ef6e40620d8c8f1ec384b6b9a85e3c8bd8d548b23bdc59fd7ab706e18e',
      'replay/Review.md':'96141928d2a99b62c54e69bb07eb8add84911f83c37bcc184e12b067d8ddfc5d',
      'replay/Agreement.json':'a70e7e74de2b077a59997e3017da0c4caf504df05193b15440b37d86fc1f54e7',
      'critic/Proof.json':'6ac62782786353ba2d53caa31577c4dd2c98b62659c93bc8f159cdeafdac0246'}


def amount(m,sign=True):
    s=format(Decimal(m)/1_000_000,',.2f').replace('-','−')
    return ('+' if sign and m>0 else '')+s


def usd_files(records):
    months=list(csv.DictReader(io.StringIO(read(HERE/'MonthlyUSD.csv').decode())))
    funds=list(csv.DictReader(io.StringIO(read(HERE/'AccountsUSD.csv').decode())))
    check(len(months)==len({(x['case'],x['rate'],x['utc_month']) for x in months})==96)
    check(len(funds)==len({(x['case'],x['rate'],x['months']) for x in funds})==12)
    checks=0
    for r in months:
        hist=records[r['case']+'|'+r['rate']]['monthly']
        src,=[m for m in hist if m['month']==r['utc_month']]
        for before,after in [('opening','opening'),('net','net'),('end','settled_close'),('cash_end','cash_close'),
                             ('open_cost','open_debit'),('debits','spent'),('credits','recovered')]:
            check(Decimal(r[after+'_usd'])*1_000_000==src[before],after)
            checks+=1
        check((int(r['purchases']),int(r['sales']))==(src['buys'],src['n']))
        check(r['reached_4000']==str(src['net']>=4_000_000_000) and r['reached_10000']==str(src['net']>=10_000_000_000))
        check(abs(Decimal(r['net_pct_of_opening'])-Decimal(src['net']*100)/src['opening'])<=Decimal('.000000005'))
    for r in funds:
        src=records[r['case']+'|'+r['rate']][{'12':'year','16':'full'}[r['months']]]
        for before,after in [('net','net'),('end','end'),('gross','gross'),('fixed','fixed'),
                             ('proportional','proportional'),('sol','sol_change'),('draw','peak_to_trough'),
                             ('best','best_sale'),('no_best_net','net_without_best'),
                             ('minimum','minimum_ticket'),('maximum','maximum_ticket')]:
            check(Decimal(r[after+'_usd'])*1_000_000==src[before],after)
            checks+=1
        for before,after in [('n','sales'),('wins','positive_sales'),('positive','positive_months'),
                             ('negative','negative_months'),('four','months_reaching_4000'),('ten','months_reaching_10000')]:
            check(int(r[after])==src[before],after)
    return checks


def tables(book):
    text=read(HERE/'README.md').decode()
    rows=[[x.strip() for x in r.split('|')[1:-1]] for r in text.splitlines() if r.startswith('|') and not r.startswith('|---')]
    check(len(rows)==28)
    for i,rate in enumerate(['lower','standard','higher']):
        move=book['moving|'+rate]
        fixed=book['flat|'+rate]
        extension=lambda x:x['full']['net']-x['year']['net']
        summary=[move['year']['net'],fixed['year']['net'],extension(move),extension(fixed),
                 move['full']['net'],fixed['full']['net']]
        check(rows[i+1]==[rate.title()]+[amount(x) for x in summary],'net comparison')
        for j,(end,n) in enumerate([('year',12),('full',16)]):
            m=move[end]
            f=fixed[end]
            check(rows[5+i+3*j]==[str(n)+' months '+rate,amount(m['sol']),amount(m['draw'],False),
                                    amount(f['draw'],False),amount(m['no_best_net']),amount(f['no_best_net'])],'controls')
    for i,row in enumerate(rows[12:]):
        a,b=[book[k+'|standard']['monthly'][i] for k in ('moving','flat')]
        check(row==[a['month'],str(a['n']),amount(a['net']),amount(b['net']),amount(a['end'],False),
                    amount(a['cash_end'],False)],'monthly '+a['month'])
    return len(rows)-3


def evaluate():
    for path,pin in PINS.items():
        read(HERE/path,pin)
    linked=json.loads(read(HERE/'Receipt.json'))
    for p,h in linked['files'].items():
        read(HERE/p,h)
    for p,h in json.loads(read(HERE/'Publication.json'))['documents'].items():
        read(HERE/p,h)
    check(read(HERE/'Score-1.log')==read(HERE/'Repeat-1.log'))
    raw=read(HERE/'replay/Paths.json',linked['files']['Paths.json'])
    check(read(HERE/'Paths.json')==raw)
    records=json.loads(raw)
    cells=usd_files(records)
    rows=tables(records)
    links=0
    for md in ['README.md','Schema.md','Plan.md','replay/Design.md','replay/Review.md','critic/Critique.md','critic/Adverse.md']:
        path=HERE/md
        for dst in re.findall(r'\]\(([^)]+)\)',read(path).decode()):
            obj=(path.parent/dst).resolve()
            check(obj.is_relative_to(LAB) and obj.exists(),md+' '+dst)
            links+=1
    svg=ET.fromstring(read(HERE/'Months.svg'))
    dots=svg.find('.//{http://www.w3.org/2000/svg}polyline').attrib['points'].split()
    check(len(dots)==331)
    for point,leg in zip(dots,records['moving|standard']['trades'],strict=True):
        check(abs((760-float(point.split(',')[1]))/.30+3000-leg[7]/1_000_000)<.017)
    check(all(max(m['net'] for m in p['monthly'])<4_000_000_000 for p in records.values()))
    hashes=PINS.copy()
    for fn in ('README.md','SourceCheck.json','proof.py','display.py','Months.svg','MonthlyUSD.csv','AccountsUSD.csv',
               'Score-1.log','Repeat-1.log','critic/Critique.md'):
        hashes[fn]=digest(read(HERE/fn))
    return dict(monetary_conversions=cells,report_rows=rows,links=links,chart_points=len(dots),documents=hashes)


if __name__=='__main__':
    results=evaluate()
    print(write('Proof.json',results),results['documents']['README.md'],results['links'],results['monetary_conversions'])
