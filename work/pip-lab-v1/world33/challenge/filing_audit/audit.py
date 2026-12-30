"""Independent count from four immutable public US SEC NPORT-P XMLs, no operator code."""
from collections import Counter, defaultdict
from datetime import timedelta
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import re
import runpy
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
# Only use the first attempt's pinned identities, not its false one-series-tag assumption.
IDS=runpy.run_path(str(HERE.parent/'filings.py'))['IDS']
e=runpy.run_path(str(HERE.parent/'evidence.py'))
get,inert,stamp,digest,spacing=[e[x] for x in ('get','inert','stamp','digest','spacing')]
WORLD=HERE.parents[1]
BASE=WORLD/'operator/filings/first'
TESTS=(('assetCat','EC'),('units','NS'),('payoffProfile','Long'),('issuerCat','CORP'),
       ('isRestrictedSec','N'),('fairValLevel',('1','2')))

def isin(s):
    if type(s) is not str or not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]',s):return False
    digits=''.join(str(int(ch,36)) for ch in s)
    doubles=(0,2,4,6,8,1,3,5,7,9)
    total=sum(map(int,digits[::-2]))+sum(doubles[int(x)] for x in digits[-2::-2])
    return total%10==0

def positive(s):
    if type(s) is not str or not re.fullmatch(r'[0-9]{1,32}(?:\.[0-9]{1,32})?',s):return None
    a=Fraction(s)
    if a>0:return a

def one(x,path):
    nodes=x.findall(path)
    if len(nodes)==1:return nodes[0].text

def identify(x):
    nodes=x.findall('{*}identifiers/{*}isin')
    return nodes[0].get('value') if len(nodes)==1 else None

def assess(x):
    cash=positive(one(x,'{*}valUSD'))
    n=positive(one(x,'{*}balance'))
    misses=[]
    if not n:misses.append('balance')
    if not cash:misses.append('valUSD')
    for k,wanted in TESTS:
        if one(x,'{*}'+k) not in ((wanted,) if type(wanted)is str else wanted):misses.append(k)
    country=one(x,'{*}invCountry')
    if not country or not re.fullmatch('[A-Z]{2}',country):misses.append('country')
    ident=identify(x)
    if not isin(ident):misses.append('isin')
    return ident,misses,country,(cash/n if not misses else None)

def fund(code,starts):
    route,series,asof,n,pin=IDS[code]
    rec=get(BASE,code+'.json')
    b=inert(BASE,code+'.xml',9600000)
    assert pin==digest(b)==rec['digest'] and rec['bytes']==len(b)
    assert rec['source']=='https://www.sec.gov/Archives/edgar/data/'+route+'/primary_doc.xml'
    assert rec['issuer']==code and rec['status']==200 and rec['format']=='text/xml'
    assert rec['series']==series and rec['report_date']==asof and rec['positions']==n
    start,end=map(stamp,(rec['requested'],rec['received']))
    assert start<=end and start.date().isoformat()>=asof
    starts.append(start)
    assert b'<!DOCTYPE' not in b.upper() and b'<!ENTITY' not in b.upper() and b'\0' not in b
    root=ET.fromstring(b)
    header=root.find('{*}headerData')
    data=root.find('{*}formData')
    assert one(header,'{*}submissionType')=='NPORT-P'
    assert one(header,'{*}filerInfo/{*}seriesClassInfo/{*}seriesId')==one(data,'{*}genInfo/{*}seriesId')==series
    assert one(data,'{*}genInfo/{*}repPdDate')==asof
    positions=data.findall('{*}invstOrSecs/{*}invstOrSec')
    assert len(positions)==n==len(root.findall('.//{*}invstOrSec'))
    frequency=Counter(identify(x) for x in positions if isin(identify(x)))
    out,alternates={},defaultdict(list)
    counts,first,any_fail,missing,levels=Counter(),Counter(),Counter(),Counter(),Counter()
    for x in positions:
        i,errors,country,unit=assess(x)
        for tag in ['balance','valUSD','invCountry',*[k for k,_ in TESTS]]:
            if one(x,'{*}'+tag) in ('','N/A','NA',None):missing[tag]+=1
        if not i or i=='N/A':missing['isin']+=1
        counts['restricted']+=int(one(x,'{*}isRestrictedSec')=='Y')
        counts['outside_fv_1_2']+=int(one(x,'{*}fairValLevel') not in ('1','2'))
        if not errors:alternates[i].append((country,unit))
        if i and frequency[i]>1:errors.append('duplicate_isin')
        if errors:
            any_fail.update(errors)
            first[errors[0]]+=1
        else:
            assert i not in out and unit>0
            out[i]=(country,unit)
            levels[one(x,'{*}fairValLevel')]+=1
    counts.update(positions=n,retained=len(out),omitted=n-len(out),duplicates_before_filter=sum(v>1 for v in frequency.values()),
                  unique_after_filter_only=sum(len(v)==1 for v in alternates.values()))
    assert counts['omitted']==sum(first.values()) and sum(levels.values())==len(out)
    countries=Counter(k for k,v in out.values())
    report=dict(counts=dict(counts),omitted_first_reason=dict(first),flags_overlapping=dict(any_fail),
                absent_blank_or_na=dict(missing),levels_retained=dict(levels),organization_country_counts=dict(sorted(countries.items())),
                report_date=asof,source_sha256=pin,receipt_sha256=e['hashfile'](BASE,code+'.json'),
                has_contact_or_signature_tags=any(re.search('postal|phone|signature|email|address',x.tag,re.I) for x in root.iter()))
    return report,out,{k:v[0] for k,v in alternates.items() if len(v)==1},end

def over(a,b):return 100*max(a,b)>101*min(a,b)
def comparison(a,b):
    both=sorted(a.keys()&b.keys())
    # Bind the entire matched arithmetic using integers. No identifying fields in the result.
    pin=sha256()
    counts=Counter()
    ratios=[]
    for i in both:
        ca,p=a[i]
        cb,q=b[i]
        assert min(p,q)>0
        gap=max(p,q)/min(p,q)-1
        assert (gap>Fraction(1,100))==over(p,q)
        ratios.append(gap)
        counts['above_one_percent']+=int(over(p,q))
        counts['exactly_one_percent']+=int(gap==Fraction(1,100))
        counts['identical_per_share']+=int(gap==0)
        counts['country_disagreements']+=int(ca!=cb)
        pin.update(f'{i}|{ca}|{cb}|{p}|{q}\n'.encode('ascii'))
    assert ratios
    ratios.sort()
    median=(ratios[(len(ratios)-1)//2]+ratios[len(ratios)//2])/2
    return dict(intersection=len(both),union=len(a.keys()|b.keys()),vt_only=len(a.keys()-b.keys()),
                max_bps_fraction=str(10000*ratios[-1]),median_bps_fraction=str(10000*median),
                above_ten_bps=sum(r>Fraction(1,1000) for r in ratios),
                acwi_only=len(b.keys()-a.keys()),arithmetic_digest=pin.hexdigest(),**counts)

def controls():
    assert isin('US0378331005') and not isin('US0378331004') and not isin('us0378331005')
    assert not isin('1S0378331005') and not isin(None)
    assert not over(Fraction('1.01'),1) and not over(1,Fraction('1.00999999999999999999'))
    assert over(1,Fraction('1.010000000000000000001')) and over(Fraction('1.010000000000000000001'),1)
    assert all(positive(x) is None for x in (None,'','0','-1','NaN','Inf','+1','1e10','0.00'))
    assert positive('10.01')==Fraction(1001,100)
    test=ET.Element('invstOrSec')
    for k,v in [*TESTS,('invCountry','US'),('balance','5'),('valUSD','10')]:
        ET.SubElement(test,k).text=v if type(v)is str else v[0]
    ET.SubElement(ET.SubElement(test,'identifiers'),'isin',value='US0378331005')
    assert assess(test)[-1]==2
    for child in list(test):
        test.remove(child)
        assert assess(test)[-1] is None
        test.append(child)
    return dict(removed_fields=len(test),number_edges=10,identifier_edges=5,one_percent_edges=4)

def replay():
    starts=[stamp(get(WORLD/'dataset/first/inputs','sec.receipt.json')['started_utc']),
            stamp(get(WORLD/'dataset/history','input.receipt.json')['started_utc'])]
    funds,unique,alternative={},{},{}
    prior_end=None
    for code in IDS:
        funds[code],unique[code],alternative[code],end=fund(code,starts)
        if prior_end: assert starts[-1]-prior_end>=timedelta(seconds=1.59)
        prior_end=end
    assert spacing(starts,10,1)
    assert funds['VT']['report_date']==funds['ACWI']['report_date']
    all_ids=set().union(*(set(x) for x in unique.values()))
    countries=defaultdict(set)
    for fund_table in unique.values():
        for ident,(code,_) in fund_table.items():countries[ident].add(code)
    return dict(funds=funds,controls=controls(),vt_acwi=comparison(unique['VT'],unique['ACWI']),
                sensitivity_unique_only_after_filter=comparison(alternative['VT'],alternative['ACWI']),
                all_funds_unique_identifiers_across_dates=len(all_ids),
                distinct_issuer_country_labels=len(set.union(*countries.values())),
                ids_multiple_country_labels=sum(len(v)>1 for v in countries.values()),
                all_funds_total_retained_positions=sum(map(len,unique.values())),
                observed_sec_request_starts=len(starts),peak_observed_sec_starts_in_second=max(sum(a<=b<a+timedelta(seconds=1) for b in starts) for a in starts),
                ticker_or_exchange_inferred=False)
if __name__=='__main__':
    a=replay()
    print(json.dumps({k:v['counts'] for k,v in a['funds'].items()},sort_keys=True))
    print(a['vt_acwi'],a['sensitivity_unique_only_after_filter'])
