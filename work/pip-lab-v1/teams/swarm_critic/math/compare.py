"""Compare an operator-provided score, separately from the independent calculation."""
import csv,io,re,sys
from pathlib import Path
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bind import encode,output,hashone,read,verified
from verify import KEYS,KIND
from law import require

def decode(b):
    table=csv.DictReader(io.StringIO(b.decode('utf-8-sig'),newline=''))
    fields=table.fieldnames
    require(len(set(fields))==len(fields) and set(KIND+KEYS)<=set(fields),'columns')
    study={}
    for row in table:
        require(None not in row and all(row[k] is not None for k in KIND+KEYS),'shape')
        spec=tuple(int(row[k]) for k in KIND)
        require(spec not in study,'duplicate')
        study[spec]={k:D(row[k]) for k in KEYS}
        for key,x in study[spec].items():
            require(x.is_finite() and -400<=x<=400,'numeric value')
            if key=='cutoff':
                require(int(x)==x and 0<=x<=101,'cutoff')
            elif not key.endswith('_mean'):
                require(0<=x<=1,'probability')
    require(set(study)=={(n,p,c) for n in [1,10,100,1000,10000] for p in [0,1] for c in [40,100]},'cases')
    return study

def main(source,sourcepin,independentpin,seal):
    require(re.fullmatch(r'[A-Za-z0-9_-]+\.csv',source),'filename')
    verified('Freeze.json',seal)
    name='../'+source
    require(hashone(name)==sourcepin and hashone('Exact.csv')==independentpin,'input hash')
    a,b=map(lambda n:decode(read(n)),(name,'Exact.csv'))
    maxima={'probability':D(0),'mean':D(0),'cutoff':D(0)}
    limits={'probability':D('1e-9'),'mean':D('1e-7'),'cutoff':D(0)}
    mismatches=[]
    for case in sorted(a):
        for key in KEYS:
            diff=abs(a[case][key]-b[case][key])
            cls='mean' if key.endswith('_mean') else 'cutoff' if key=='cutoff' else 'probability'
            maxima[cls]=max(maxima[cls],diff)
            if diff>limits[cls]:
                mismatches.append((case,key,str(diff)))
    require(hashone(name)==sourcepin and hashone('Exact.csv')==independentpin,'source changed')
    record={'compared':len(a)*len(KEYS),'measures':list(KEYS),'mismatches':mismatches,
            'rows':len(a),'evidence':{i:hashone(i)for i in (name,'Exact.csv','compare.py','Freeze.json')},
            'max_abs_difference':{i:str(v)for i,v in maxima.items()},
            'limits':{i:str(v)for i,v in limits.items()},'synthetic':True}
    output('Comparison.json',encode(record))
    require(not mismatches,'observed differences')
    print(record['max_abs_difference'])

if __name__=='__main__':main(*sys.argv[1:])
