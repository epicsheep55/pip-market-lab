"""Reconcile the new matched diagnostic and the prior era and boundary checks."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from engine import HERE,sha,load_json
from verify import audit

def check():
    assert audit()==load_json('Agreement.json')
    assert all(sha((HERE/p).read_bytes())==v for p,v in load_json('MatchedSeal.json')['files'].items())
    folder=HERE/'independent/match_287'
    assert all(sha((folder/p).read_bytes())==v for p,v in load_json('independent/match_287/Seal.json')['hashes'].items())
    lead=load_json('Matched.json')
    second=load_json('independent/match_287/Result.json')
    counts=0
    maxerr=0
    def compare(a,b,mode='exact'):
        nonlocal counts,maxerr
        counts+=1
        if mode=='exact':
            assert a==b,(a,b)
        else:
            err=abs(a-b)
            assert err < (1e-8 if mode=='drag' else 1e-5)
            maxerr=max(maxerr,err)
    for style in ('VW','EW'):
        for rule in ('top','blend'):
            a=lead[style][rule]
            b=second['cases'][style+'/base/'+rule]
            for n in ('12','16'):
                for field,val in b[n].items():
                    key=field.replace('min','low').replace('max','high')
                    compare(a[n][key],val,'cash' if key in ('median','low','high') else 'exact')
            compare(a['12']['both'],b['paired_hits'])
            compare(a['12']['pairs'],b['paired_n'])
            compare(a['16']['march_2025'],b['march_2025'],'cash')
        for field,val in second['drag'][style].items():
            compare(lead[style]['cost']['drag' if field=='recent' else field],val,'drag' if field=='recent' else 'exact')
    return dict(matched_fields=counts,largest_error=maxerr,
                original_extra=lead['checks'],lead_sha256=sha((HERE/'Matched.json').read_bytes()),
                second_sha256=sha((folder/'Result.json').read_bytes()),check_sha256=sha(Path(__file__).read_bytes()))

if __name__=='__main__':
    record=check()
    path=HERE/'MatchedAgreement.json'
    if path.exists():
        assert record==load_json('MatchedAgreement.json')
    else:
        with path.open('x',encoding='utf8') as f:
            json.dump(record,f,indent=2)
    print(record)
