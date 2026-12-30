"""Verify the PIP-222 publication against saved ledgers and monitor for later drift."""
from pathlib import Path
import sys,io,json,re,csv
from decimal import Decimal,ROUND_HALF_UP
sys.path.insert(0,str(Path(__file__).resolve().parent))
from market import digest,load_blob,ROOT,DOLLAR,require,validated_blobs
from replay import emit,enc
from completion import verify_original
from reportdata import PIN,rows
from chart import usd

def checked(name,pin):
    raw=load_blob(ROOT/name)
    require(digest(raw)==pin,name)
    return json.loads(raw)

def dollar(n,sign=False):
    n=int(n)
    return ('+' if n>0 and sign else '−' if n<0 else '')+usd(abs(n))

def read(name):
    return list(csv.DictReader(io.StringIO(load_blob(ROOT/name).decode('ascii'))))
def tables():
    src=(ROOT/'README.md').read_text(encoding='utf8')
    extra=(ROOT/'Timing.md').read_text(encoding='utf8')
    def body(s):
        return [[q.strip()for q in line[1:-1].split('|')]for line in s.splitlines()
            if line.startswith('|')and '$'in line and 'End cash'not in line]
    main=body(src)
    time=body(extra)
    require(len(main)==12 and len(time)==2,'wrong table row count')
    vals=0
    def checkrow(row,expect):
        nonlocal vals
        require(row==expect,'table '+str(row)+' expected '+str(expect))
        vals+=len(row)
    b=[r for r in read('Bridge.csv')if r['case']=='later/20/pay'and int(r['paid'])==4000*DOLLAR]
    require([r['month']for r in b]==['2024-12','2025-01'],'months paid')
    for row,r in zip(main[:2],b,strict=True):
        checkrow(row[1:],[dollar(r[k])for k in ('realized','change_in_value','paid','end_settled')])
    risk={r['case']:r for r in rows('Risk.csv')}
    phase={(r['case'],r['period']):r for r in rows('Checkpoints.csv')}
    for i,(w,bp)in enumerate([(w,bp)for w in ('early','later')for bp in (20,50)]):
        c=f'{w}/{bp}/liquid'
        r=risk[c]
        pct=Decimal(r['marked_pct_n'])*100/Decimal(r['marked_pct_d'])
        a=phase[c,'total']
        checkrow(main[2+i][1:],[f'{bp/100:.2f}%']+[dollar(phase[c,m]['net'],True)for m in ('year','next4','beyond')]+[
                 dollar(a['cash']),a['down']+' of '+a['months'],format(pct.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP),'.2f')+'%'])
    sums={r['case']:r for r in rows('Summary.csv')}
    for i,m in enumerate(('liquid','matched','all','mid','hold')):
        checkrow(main[6+i][1:],[dollar(sums[f'later/{bp}/{m}']['net'],True)for bp in (20,50)])
    checkrow(main[11][1:],['$0.00','$0.00'])
    timings=read('Timing.csv')
    for line,bp in zip(time,('20','50'),strict=True):
        q=[int(r['net'])for r in timings if r['bp']==bp and r['offset']!='0']
        orig=int(sums['later/'+bp+'/matched']['net'])
        ref=int(sums['later/'+bp+'/all']['net'])
        require(len(q)==151,'timing count')
        checkrow(line,[f'{int(bp)/100:.2f}%',dollar(orig,True),dollar(sorted(q)[75],True),
                    str(sum(t>=orig for t in q)),str(sum(t>ref for t in q)),str(sum(t>0 for t in q))])
    return vals

def verify():
    verify_original()
    validated_blobs()
    main=checked('Receipt.json',PIN)
    bridge=checked('Bridge.json','3a39843ed7369ebc73fa2cf16393a2445df7f1a22841df0cf4e3307b46089afe')
    shift=checked('Timing.json','d927c301f78d2cf36ba82906544494fe7dc84bc0d131bbba65fb955b5b185f03')
    match=checked('independent/Agreement.json','3ca56329d27835da28c24311c2c1aeb68cee5466e588d3643fd8e64ea95757e2')
    checked('independent/Supplement.json','d91a7dbef4ce48303b77c22b367f13c20fff08c201c3a44ad09f9e92d638b686')
    checked('independent/TimingAgreement.json','490d54b7c295449d4038ffd708c4b9bffa9cb963b1b9422aa789facb208324c2')
    checked('independent/Release.json','669e61c5fbf37e762ac8d81f9e474bfab87080abd3243266db2eb8a507695e7b')
    files={p.relative_to(ROOT).as_posix():digest(load_blob(p))for p in ROOT.rglob('*')if p.is_file()and p!=ROOT/'Published.json'}
    for k,pin in {**main['files'],**bridge['files'],'Timing.csv':shift['table']}.items():
        require(files[k]==pin,k)
    require(match['errors']==0 and match['fields']==329664,'independent agreement')
    for n in ['Sales.csv','Daily.csv','Weekly.csv','Summary.csv','Timing.csv']:
        require(files[n]==files['independent/'+n],'raw agreement '+n)
    proof=json.loads(load_blob(ROOT/'ChartProof.json'))
    require(proof['png']==files['SaleMonth.png'] and proof['svg']==files['SaleMonth.svg'] and
            not proof['collisions'] and proof['requests']==0 and proof['labels']==43,'chart')
    reports=0
    for p in ROOT.rglob('*.md'):
        for raw in re.findall(r'\[[^\]]+\]\(([^)]+)\)',p.read_text(encoding='utf8')):
            if raw.startswith('https://'):continue
            target=(p.parent/raw.split('#',1)[0]).resolve()
            require(target.is_relative_to(ROOT.parents[1])and target.exists(),'missing '+raw)
            reports+=1
    require(len(rows('Status.csv'))==36 and len(rows('Summary.csv'))==30 and len(rows('Blocks.csv'))==6,'cases')
    require(not any(r['research']=='true'or r['income']=='true'for r in rows('Decision.csv')),'decision')
    return dict(tables=tables(),local_links=reports,files=files,fields=match['fields'],decision='Retire')
if __name__=='__main__':
    require(sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)and __debug__ and sys.dont_write_bytecode,'interpreter')
    require(sys.argv[1:]in (['save'],['check']),'mode')
    x=verify()
    print('Published.json',emit('Published.json',enc(x),sys.argv[1]=='save'))
    print('links',x['local_links'],'table values',x['tables'],'files',len(x['files']))
