"""Verify the separate seeded table, exact report numbers and document links."""
import sys,csv,json,io,re
from decimal import Decimal as D
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bind import verified,encode,read,output,hashone
from law import require
from compare import decode
from verify import KEYS

def shown(amount,digits=2,pct=False,signed=False):
    x=amount*(100 if pct else 1)
    z=format(x,('+' if signed else '')+'.'+str(digits)+'f')
    return z.replace('-','−')+('%' if pct else '')

def run():
    primary='1e43e12a15d97e74df68c8a788f625cc1e134c7c1878408c6ffc17ad217b51c7'
    ext='699a17887c27b26df88cf6c414274a0c521ab53e18a46122625aa02ba1c80fb4'
    lead='e2bb07a727656600836ef3e6c800b18c475cffb50a515e48201929b5810a0f01'
    verified('Freeze.json',primary)
    verified('ExtensionFreeze.json',ext)
    require(hashone('../Results.json')==lead,'lead results')
    require(hashone('Comparison.json')=='9cfc9f3ceb27794e10a24b3957fa0aa305395d28d495081e068902de976be005','exact comparison')
    for f,s in json.loads(read('../Results.json'))['outputs'].items():
        require(hashone('../'+f)==s,'output change')
    cp=json.loads(read('Comparison.json'))
    require(cp['compared']==280 and not cp['mismatches'],'exact comparison')
    for f,s in cp['evidence'].items():
        require(hashone(f)==s,'comparison inputs')
    estimates=decode(read('../Seeded.csv'))
    independent=decode(read('Exact.csv'))
    limits={'probability':D('0.012'),'mean':D('1.6'),'cutoff':D(0)}
    maxima={k:D(0) for k in limits}
    checks=0
    for c in independent:
        for f in KEYS:
            group='mean' if f.endswith('_mean') else 'cutoff' if f=='cutoff' else 'probability'
            diff=abs(independent[c][f]-estimates[c][f])
            require(diff<=limits[group],'seeded error')
            maxima[group]=max(maxima[group],diff)
            checks+=1
    expected=[]
    for n in (1,10,100,1000,10000):
        row=independent[n,0,40]
        expected.append([format(n,','),shown(row['apparent_positive'],6 if n==10000 else 4,True),
                         shown(row['apparent_mean'],signed=True),shown(row['honest_mean'],signed=True),
                         shown(row['honest_positive'],4,True)])
    labels=list(csv.DictReader(io.StringIO(read('TagPrecision.csv').decode('ascii'))))
    for f in ('0','0.0001','0.001','0.01'):
        a,b=[s for s in labels if s['false_positive_rate']==f and s['cost_bp']=='40']
        expected.append([shown(D(f),{ '0':0, '0.0001':2,'0.001':1,'0.01':0}[f],True),
                         shown(D(a['precision']),2,True),shown(D(a['net_bp_across_decisions']),signed=True),
                         shown(D(b['net_bp_across_decisions']),signed=True)])
    md=read('Analysis.md').decode('utf8')
    printed=[[x.strip()for x in line.split('|')[1:-1]]for line in md.splitlines() if re.match(r'^\| \d',line)]
    require(len(printed)==len(expected),'published row count')
    for i,(a,b) in enumerate(zip(printed,expected,strict=True)):
        require(a==b,f'table {i} {a=} {b=}')
    files=['../Results.json','../Seeded.csv','Comparison.json','ExtensionFreeze.json','TagPrecision.csv',
           'Analysis.md','Precision.json','publication.py']
    links=0
    for doc in ('Analysis.md','Method.md','Extension.md'):
        for loc in re.findall(r'\]\(([^)]+)\)',read(doc).decode()):
            require(len(read(loc))>0,'empty link')
            links+=1
    record={'lead':lead,'exact_comparisons':cp['compared'],'seeded_comparisons':checks,
            'seeded_max_error':{k:str(v) for k,v in maxima.items()},'seeded_limits':{k:str(v) for k,v in limits.items()},
            'table_rows':len(expected),'links':links,'hashes':{f:hashone(f) for f in files},
            'synthetic':True}
    output('Published.json',encode(record))
    print(record['seeded_max_error'],len(expected),links)
if __name__=='__main__':run()
