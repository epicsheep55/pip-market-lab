"""Second pass over published aggregate and label rows using exact integer rounding."""
from collections import Counter
from fractions import Fraction
from pathlib import Path
from hashlib import sha256
import json
import runpy
import xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parent
audit=runpy.run_path(str(HERE/'audit.py'))
B=audit['BASE']
def units(q,places):
    n,left=divmod(q.numerator*10**places,q.denominator)
    if left*2>q.denominator or (left*2==q.denominator and n%2):n+=1
    return str(n//10**places)+'.'+str(n%(10**places)).zfill(places)

def check():
    receipt=json.loads((HERE/'Receipt.json').read_bytes())
    s=(B.parent/'Shares.json').read_bytes()
    m=(B.parent/'Metrics.json').read_bytes()
    report=audit['e']['obj'](s,6400000)
    summary=audit['e']['obj'](m)
    assert set(report)=={'summary','funds','rows'} and report['summary']==summary
    assert summary['funding_clearance'] is False and type(summary['executed']) is int and summary['executed']==0
    assert all(v==receipt['vt_acwi'][k] for k,v in summary['paired'].items())
    assert summary['identifier_country_conflicts']==receipt['ids_multiple_country_labels']
    assert summary['issuer_groups']==receipt['distinct_issuer_country_labels']
    assert summary['records']==receipt['all_funds_total_retained_positions']
    assert summary['identifier_count']==receipt['all_funds_unique_identifiers_across_dates']
    expected={}
    for code,(route,series,asof,n,pin) in audit['IDS'].items():
        b=(B/(code+'.xml')).read_bytes()
        assert sha256(b).hexdigest()==pin
        rows=ET.fromstring(b).findall('.//{*}invstOrSec')
        counts=Counter(map(audit['identify'],rows))
        for x in rows:
            i,fail,country,q=audit['assess'](x)
            if fail or counts[i]!=1:continue
            name=audit['one'](x,'{*}name').strip()
            level=int(audit['one'](x,'{*}fairValLevel'))
            expected.setdefault(i,{})[code]=(name,country,level,q)
        info=report['funds'][code]
        assert set(info)=={'asof','link','received','sha256'}
        assert info['asof']==asof and info['link']=='https://www.sec.gov/Archives/edgar/data/'+route+'/primary_doc.xml'
        assert info['received']==audit['get'](B,code+'.json')['received'] and info['sha256']==pin
    assert len(expected)==len(report['rows'])==summary['identifier_count']
    per_code=Counter()
    country_frequency=Counter()
    overwritten=zeroes=angles=0
    for i,observations,gap in report['rows']:
        values=expected.pop(i)
        assert len(observations)==len(values) and {obs[0] for obs in observations}==set(values)
        country_frequency.update({x[1] for x in values.values()})
        for code,name,country,level,q in observations:
            nm,co,lv,f=values[code]
            assert nm==name and co==country and type(level)is int and lv==level and q==units(f,6)
            per_code[code]+=1
            zeroes+=Fraction(q)==0
            angles+=bool(set(nm)&set('<>&"'))
        if 'VT' in values and 'ACWI' in values:
            p,r=[values[k][3] for k in ('VT','ACWI')]
            assert gap==units((max(p,r)-min(p,r))*10000/min(p,r),4)
            overwritten+=p!=r and Fraction(gap)==0
        else:assert gap is None
    assert not expected and dict(country_frequency)==summary['by_country']
    assert all(summary['per_fund'][k]['included']==v for k,v in per_code.items())
    return dict(shares_digest=sha256(s).hexdigest(),metrics_digest=sha256(m).hexdigest(),
                exact_label_and_rounded_values=sum(per_code.values()),nonzero_gaps_displayed_as_zero=overwritten,
                escaped_name_candidates=angles,positive_unit_values_displayed_as_zero=zeroes)
if __name__=='__main__':print(json.dumps(check(),sort_keys=True))
