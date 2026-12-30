"""Reconcile every report table, linked evidence and input/output digest."""
from pathlib import Path
from decimal import Decimal
import sys
import re
import json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from local import HERE,LAB,EXT,check,read,sha,emit
from chart import draw

FILES={
    'Receipt.json':'2c47b01df465b4a07ba00f9877d59919059ba9e21db4ab5a3fb4fd3ccd147c42',
    'Seal.json':'21cb404ea813674ad059d2a3cb6416374bbe58eb81b164b61f6f3d25a297bc08',
    'Match.json':'8defe733ec741a662bab5eec3d4a76f3f41f917edd5496f9a568fd07e9a4010c',
    'replay/Review.md':'262f6bab3c7ffc340d58dcb41162acdcca6f8b43e83c89c204b827cc82613323',
    'Publication.json':'f71f8147bc7fabf3ae76ab8b00e8d6f0208dbf01a87c4c3473040d1f51401cb2'}


def display(n,case,signed=True):
    value=Decimal(n)/1_000_000
    raw=format(value,',.6f' if case=='small' else ',.2f').replace('-','−')
    return ('+' if signed and n>0 else '')+raw


def inspect():
    for name,pin in FILES.items():
        read(HERE/name,pin)
    source=json.loads(read(EXT/'Manifest.json','d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6'))
    check(source['freeze']=='f83f1cbfdf3002b627f3c71766be379b651bc88c5a9330e6d2a8e97c19eec544')
    freeze=json.loads(read(EXT/'Freeze.json',source['freeze']))
    seen=0
    for name,pin in freeze['study_files'].items():
        if name.startswith('teams/later_prices/'):
            read(LAB/name,pin)
            seen+=1
    receipt=json.loads(read(HERE/'Receipt.json'))
    check(receipt['seal']==FILES['Seal.json'] and receipt['inputs']['rows']==source['hours']==20496)
    check(len(source['sources'])==len(receipt['inputs']['raw'])==28)
    for obj in source['sources']:
        pair=receipt['inputs']['raw'][obj['symbol']+'|'+obj['month']]
        check(pair==dict(zip=obj['sha256'],side=obj['checksum_sha256'],hours=obj['hours']))
    for name,pin in receipt['records'].items():
        read(HERE/name,pin)
    for name,pin in json.loads(read(HERE/'Publication.json'))['files'].items():
        read(HERE/name,pin)
    check(read(HERE/'Settlements.svg')==draw())
    check(read(HERE/'Extension-1.log')==read(HERE/'Extension-2.log'))
    table=json.loads(read(HERE/'Results.json'))
    report=read(HERE/'README.md').decode()
    links=0
    for doc in ['README.md','Readiness.md','Plan.md','Schema.md','replay/Design.md','replay/Review.md','critic/Critique.md']:
        path=HERE/doc
        for dst in re.findall(r'\]\(([^)]+)\)',read(path).decode()):
            joined=(path.parent/dst).resolve()
            check(joined.is_relative_to(LAB) and joined.exists(),doc+' link '+dst)
            links+=1
    rows=[[v.strip() for v in s.split('|')[1:-1]] for s in report.splitlines() if s.startswith('|') and not s.startswith('|---')]
    check(len(rows)==12)
    keys=[c+'|'+r for c in ('small','scaled') for r in ('lower','standard','higher')]
    for key,cells in zip(keys,rows[1:7],strict=True):
        row=table[key]['account']
        label='$8 / 62¢' if row['case']=='small' else '$40,000 / $3,100'
        expected=[label,row['rate'].title(),str(row['wins'])]+[display(row[k],row['case'],k!='draw') for k in
                     ('net','sol','draw','no_sale_net','no_month_net')]
        check(cells==expected,'account '+key)
    for i,month in enumerate(('August','September','October','November')):
        expected=[month,str(table[keys[0]]['monthly'][i]['n'])]
        for key in keys:
            statement=table[key]['monthly'][i]
            expected.append(display(statement['net'],statement['case']))
        check(rows[8+i]==expected,'month '+month)
    docs=FILES.copy()
    for name in ('README.md','Readiness.md','ContainerCheck.json','DisplayCheck.json','Settlements.svg',
                 'chart.py','proof.py','replay/Agreement.json','replay/Findings.json','critic/Critique.md'):
        docs[name]=sha(read(HERE/name))
    return dict(source=receipt['inputs']['manifest'],source_lock=source['freeze'],documents=docs,
                link_targets=links,checked_rows=10,operator_pins=seen,archive_pairs=28)


if __name__=='__main__':
    result=inspect()
    print(emit('Proof.json',result),result['documents']['README.md'],result['link_targets'])
