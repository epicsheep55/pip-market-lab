"""Reconcile descriptive labels, retained submissions, and one separately verified contract."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction
import json,sys,runpy
HERE=Path(__file__).resolve().parent
W=HERE.parents[1]
def check(b):
    if not b:raise ValueError("public terms mismatch")
def load(p):
    return json.loads(p.read_bytes())
def facts():
    rows=runpy.run_path(str(HERE/'history.py'))['sample']()
    org={r['cik']:r for r in rows}
    check(sum(r['warnings']['C/A']>0 for r in rows)==3)
    directory=[]
    for key,r in org.items():
        old=r['issuer']=='BH Movie LLC'
        p=HERE/('histories' if old else 'remaining')/(key+'.json')
        h=load(p)
        check(h['cik']==key and h['source']=='https://data.sec.gov/submissions/CIK'+key+'.json' and h['status']==200)
        if old:
            check(h.get('error')=='ValueError' and not h['records'])
            latest=None
        else:
            check('error' not in h and len(h['records'])>=1)
            original=[z for z in h['records'] if z['form']=='C' and z['accessionNumber']==r['accession']]
            check(len(original)==1 and original[0]['filingDate']==r['filed'])
            check(all(z['fileNumber']==original[0]['fileNumber'] and z['form']in ('C','C/A') for z in h['records']))
            check(sum(z['form']=='C/A' and z['filingDate']<='2026-09-30' for z in h['records'])==r['warnings']['C/A'])
            latest=max(z['filingDate'] for z in h['records'])
        directory.append(dict(issuer=r['issuer'],origin=r['filed'],accession=r['accession'],
                              descriptor=r['instrument'],latest_seen=latest,archive_warning=r['warnings']['C/A']>0,
                              submitted_history=h['source'],capture=sha256(p.read_bytes()).hexdigest()))
    check(sorted(v['latest_seen'] for v in directory if (v['latest_seen'] or '')>'2026-09-30')==['2026-10-26','2026-12-29'])
    check(load(HERE/'public_forms/0002054901-primary_doc.xml.json')['status']==403)
    independently=load(W/'challenge/cash_terms/Receipt.json')
    out=[]
    for net in (0,50000,120000,200000):
        allocation=min(Fraction(net*200,100000),Fraction(200*120,100))
        check(allocation.denominator==1)
        cash=int(allocation)
        out.append(dict(original_net=net,ticket_cash=cash,change_after_cost=cash-200))
    check(out==[{k:v[k] for k in out[0]}for v in independently['original']])
    return dict(forms=directory,return_scenarios=out,derivative_example=100000*2//100//500,orders=0,eligible_verified=0)
if __name__=='__main__':
    blob=(json.dumps(facts(),indent=2,sort_keys=True)+'\n').encode('utf8')
    result=HERE/'Results.json'
    if sys.argv[1:]==['seal']:
        with result.open('xb')as f:f.write(blob)
    check(result.read_bytes()==blob)
    print('Seven archival mentions. Six public histories matched. Two later amendment dates. Four independent cumulative payments. No eligible purchase established.')
