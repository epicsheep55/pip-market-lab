"""Run isolated reproduction and verify the owner report against exported USD records."""
from pathlib import Path
import sys, tempfile, subprocess, json, re, csv
from decimal import Decimal as D
from urllib.parse import unquote
from datetime import datetime,UTC
from xml.etree import ElementTree
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import model, plot
def read(name):return (ROOT/name).read_bytes()
def doc(name):return json.loads(read(name))
def rows(name):
    with (ROOT/name).open('r',newline='',encoding='utf8') as f:return list(csv.DictReader(f))
def run(program,*args):
    p=subprocess.run([sys.executable,'-B','-I','-S',str(ROOT/program),*args],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    txt=p.stdout.decode('utf8')
    if p.returncode: raise RuntimeError(txt)
    return txt.splitlines()
def loader_check():
    for p in ['Freeze','ReviewSeal','RankSeal','Transport','Source']: model.pins(p+'.json')
    for f,d in doc('Protocol.json')['sha256'].items():
        path='ArchivePlanOriginal.txt' if f=='../../venue_public/Plan.md' else f
        assert model.digest(ROOT/path)==d
    changed=read('../../venue_public/Plan.md')
    original=read('ArchivePlanOriginal.txt')
    addition=read('TransportChange.txt')
    assert any(changed.replace(addition+nl,b'')==original for nl in (b'\r\n',b'\n'))
    for f in ['examples','seal','study','rank_check','reconcile']:
        x=read(f+'.py').replace(b'Protocol.json',b'Transport.json',1)
        if f=='reconcile':x=x.replace(b"'Frozen.json'",b"'Transport.json'",1)
        assert read(f+'_transport.py')==x,f
    assert model.digest(ROOT/'../../venue_public/Manifest.json')=='da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e'
    assert model.digest(ROOT/'../../venue_public/Freeze.json')=='ac62ff60777cc16f5757af0a7569f19f26aa1acd0db02b35d14186493ecd8bc6'
    assert model.digest(ROOT/'../venue_archive_check/Verified-20261228T231500Z.json')=='a02c35e8359bbb53c2edc644edfd855bceef12fb49212288a8dae71ca5da39cd'
    coverage=doc('ledger/Coverage.json')
    assert len(coverage)==7 and all(x['accepted']==12504 and not x['invalid'] and not x['missing'] for x in coverage.values())
    assert run('examples_transport.py')==read('Examples.log').decode('ascii').splitlines()
    assert run('rank_check_transport.py','synthetic')==read('RankSynthetic.log').decode('ascii').splitlines()
def report():
    count=0
    for name in ['README.md','Reproduce.md','Plan.md','Descriptive.md','independent/Review.md']:
        file=ROOT/name
        for link in re.findall(r'\]\(([^)]+)\)',file.read_text('utf8')):
            if '://' in link:continue
            assert (file.parent/unquote(link.split('#')[0])).resolve().exists(),(name,link)
            count+=1
    expected=doc('review/Agreement.json')
    assert expected['total_sale_rows']==5324 and expected['checks']['exact common values']==65520
    assert doc('independent/Match.json')['first']==[]
    assert doc('RankAgreement.json')['total']==16750 and doc('RankAgreement.json')['distinct_hours']==1997
    monthly=rows('ledger/MonthlyUSD.csv')
    assert len(monthly)==204 and max(D(m['net']) for m in monthly if m['complete']=='True')<4000
    assert max(D(m['paid']) for m in monthly)<4000
    assert all(m['month']=='2026-12' and D(m['paid'])==0 for m in monthly if m['complete']=='False')
    chart=ElementTree.fromstring(read('Monthly.svg'))
    labels=[x.text for x in chart.iter() if x.tag.endswith('text')]
    assert len(labels)>50
    for key in ['1/10/retain','3/10/retain']:
        closed=[m for m in monthly if m['case']==key and m['complete']=='True']
        assert len(closed)==16
        for r in closed:
            v=D(r['net'])
            lbl=('−' if v<0 else '')+f'{abs(v):,.0f}'
            assert lbl in labels
    core=rows('ComparisonUSD.csv')
    assert len(core)==24
    report=read('README.md').decode('utf8')
    for r in core:
        if r['extra_adverse_bp_each_side']!='10':continue
        keys=['closed_gain','settled_end']
        if r['period']!='partial':keys+=['average_per_full_month','average_minus_4000','cash_end']
        if r['period']=='sixteen':keys+=['payout_case_settled_end','payout_case_distributed','payout_case_shortfall']
        for k in keys:
            v=D(r[k])
            label=('−' if v<0 else '')+'$'+format(abs(v),',.2f')
            assert label in report,(r['period'],k,label)
    sales=rows('ledger/SalesUSD.csv')
    assert len(sales)==5324
    dates=rows('FirstBlockUSD.csv')
    assert len(dates)==12 and all(x['strict_endpoint']=='unresolved' for x in dates)
    print('Verified',count,'local references, 32 plotted amounts, 24 comparison rows, all strict blocks and headline amounts')
def main():
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    loader_check()
    print('Both archive plans and five loader copies verified. Synthetic and signal tests reproduced.',flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as t:
        tmp=Path(t)
        study=tmp/'ledger'
        run('study_transport.py',str(study))
        receipt=doc('ledger/Receipt.json')['sha256']
        assert len(receipt)==10
        for f,d in receipt.items():
            assert (study/f).read_bytes()==read('ledger/'+f)
            assert model.digest(study/f)==d
        print('Ten exports reproduced byte for byte.',flush=True)
        alt=tmp/'review'
        print(run('reconcile_transport.py',str(alt))[-1],flush=True)
        assert (alt/'RollingUSD.csv').read_bytes()==read('review/RollingUSD.csv')
        for file in [alt/'Agreement.json',study/'Receipt.json']:
            expected=doc(str(file.relative_to(tmp)))
            observed=json.loads(file.read_text('ascii'))
            for row in (expected,observed):del row['utc']
            assert observed==expected
    report()
if __name__=='__main__':main()
