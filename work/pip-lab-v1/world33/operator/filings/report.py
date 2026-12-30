"""Issuer evidence only. No implied venue, ticker, present value, listing or permission."""
from collections import Counter
from pathlib import Path
from decimal import Decimal,localcontext,ROUND_HALF_EVEN
from fractions import Fraction
import hashlib,re,json,sys,runpy
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PIN={'EIS':'ce53677b8843c2a35cd5eb212234c336e8edbc910f2f59599a6bd01c439d3c40',
'ISRA':'1c5bbfac2190802b45ea5c6a9f47097d255b9ef39748fa5647893e31a3fb5cb1',
'VT':'fdc0c200cc005b5d43ca6d44fddeed6d19c29fe085c6c696a43e02adfed6b274',
'ACWI':'f2f3369f6aff5f0aaabb2e35dcad47d2e96c9c1e1a4dc5b952d4295542da634b'}
def need(value):
    if not value:raise ValueError('filing guard')
def number(s):
    if not s or not re.fullmatch(r'[0-9]{1,25}(?:\.[0-9]{1,16})?',s):return None
    x=Fraction(s)
    return x if x>0 else None
def show(x,places=6):
    with localcontext() as ctx:
        ctx.prec=55
        v=Decimal(x.numerator)/Decimal(x.denominator)
        return str(v.quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_EVEN))
def valid(s):
    if not s or not re.fullmatch('[A-Z]{2}[A-Z0-9]{9}[0-9]',s):return False
    digits=''.join(str(int(c,36)) for c in s)
    acc=0
    for j,el in enumerate(digits[::-1]):
        d=int(el)*(1+(j%2))
        acc+=d if d<=9 else d-9
    return acc%10==0
def field(row,key):
    return (row.findtext('{*}'+key) or '').strip()
def isin(row):
    k=[i.attrib.get('value') for i in row.findall('{*}identifiers/{*}isin')]
    return k[0] if len(k)==1 and valid(k[0]) else None
def build():
    src=runpy.run_path(str(HERE/'capture.py'))
    output={}
    totals={}
    exact={}
    refs={}
    for code,(cik,doc,series,date,size)in src['FILES'].items():
        receipt=json.loads((HERE/'first'/(code+'.json')).read_bytes())
        blob=(HERE/'first'/(code+'.xml')).read_bytes()
        link='https://www.sec.gov/Archives/edgar/data/'+cik+'/'+doc+'/primary_doc.xml'
        need(receipt['digest']==PIN[code]==hashlib.sha256(blob).hexdigest() and link==receipt['source'])
        need(receipt['report_date']==date and receipt['series']==series and receipt['status']==200)
        refs[code]=dict(asof=date,link=link,received=receipt['received'],sha256=PIN[code])
        items=src['ident'](blob,series,date,size).findall('.//{*}invstOrSec')
        freq=Counter(map(isin,items))
        reasons=Counter()
        values={}
        for item in items:
            i=isin(item)
            if not i:reasons['identifier']+=1;continue
            if freq[i]!=1:reasons['repeated_identifier']+=1;continue
            expected={'assetCat':'EC','units':'NS','payoffProfile':'Long','issuerCat':'CORP','isRestrictedSec':'N'}
            flag=next((k for k,z in expected.items() if field(item,k)!=z),None)
            if flag:reasons[flag]+=1;continue
            level=field(item,'fairValLevel')
            if level not in ('1','2'):reasons['other_level']+=1;continue
            n=number(field(item,'balance'))
            value=number(field(item,'valUSD'))
            country=field(item,'invCountry')
            if not n or not value or not re.fullmatch('[A-Z]{2}',country):
                reasons['invalid']+=1;continue
            name=field(item,'name')
            need(name and len(name)<300 and not re.search(r'[\x00-\x1f]',name))
            unit=value/n
            values[i]=(unit,country)
            output.setdefault(i,[]).append([code,name,country,int(level),show(unit)])
        totals[code]=dict(total=len(items),included=len(values),removed=dict(reasons))
        need(sum(reasons.values())+len(values)==len(items)==receipt['positions'])
        exact[code]=values
    a,b=exact['VT'],exact['ACWI']
    need(refs['VT']['asof']==refs['ACWI']['asof'])
    gaps={k:10000*(max(a[k][0],b[k][0])/min(a[k][0],b[k][0])-1) for k in a.keys()&b.keys()}
    counts=Counter()
    dataset=[]
    for k,obs in sorted(output.items()):
        labels={r[2] for r in obs}
        counts.update(labels)
        dataset.append([k,obs,show(gaps[k],4) if k in gaps else None])
    summary=dict(per_fund=totals,issuer_groups=len(counts),identifier_count=len(output),
        records=sum(map(len,output.values())),identifier_country_conflicts=sum(len({r[2]for r in o})>1 for o in output.values()),
        by_country=dict(counts),funding_clearance=False,executed=0,
        paired=dict(intersection=len(gaps),union=len(set(a)|set(b)),country_disagreements=sum(a[k][1]!=b[k][1]for k in gaps),
            above_ten_bps=sum(x>10 for x in gaps.values()),above_one_percent=sum(x>100 for x in gaps.values()),
            identical_per_share=sum(x==0 for x in gaps.values()),max_bps_fraction=str(max(gaps.values()))))
    return summary,dict(funds=refs,summary=summary,rows=dataset)
def independent(summary):
    proof=(ROOT/'challenge/filing_audit/Receipt.json').read_bytes()
    need(hashlib.sha256(proof).hexdigest()=='d01d3867a9ab74baf6a6b602636cb43c955b7c042970d2bdc650716d9aa59d36')
    x=json.loads(proof)
    need(all(x['funds'][k]['counts']['retained']==v['included'] for k,v in summary['per_fund'].items()))
    need(x['all_funds_total_retained_positions']==summary['records'] and
         x['all_funds_unique_identifiers_across_dates']==summary['identifier_count'] and
         x['distinct_issuer_country_labels']==summary['issuer_groups'] and
         x['ids_multiple_country_labels']==summary['identifier_country_conflicts'])
    need(all(x['vt_acwi'][k]==v for k,v in summary['paired'].items()))
def canonical(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True)+'\n').encode('ascii')
if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    summary,report=build()
    print(summary['records'],summary['identifier_count'],{k:v['included']for k,v in summary['per_fund'].items()},
        summary['paired'],{k:summary['by_country'].get(k)for k in ['IL','US']})
    independent(summary)
    for name,value in [('Metrics',summary),('Shares',report)]:
        p=HERE/(name+'.json')
        raw=canonical(value)
        if sys.argv[1:]==['seal']:
            with p.open('xb')as f:f.write(raw)
        need(p.read_bytes()==raw)
        print(name,hashlib.sha256(raw).hexdigest())
