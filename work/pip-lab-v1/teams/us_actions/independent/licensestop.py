"""Additional public metadata validation. No request functionality."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from receipts import check,verify,digest,decode,encode,iso,write_or_check,PINS,PREFIX,REV,RAW,parse_qsl,urlsplit

SOURCE=HERE.parent/'required_fields'
CERT={'license.record':'95bd4350f9625c82ee638e675c2ad002a01a91336ef0e99e9fe20ada5ba15aae',
      'license.start':'72e037d15b1ebbb1ee6204f492ee0684abf18aa31796d485463e4a0f8314fb22'}

def diagnosis(a,b,prior):
    check(a['host']==b['host']=='www.dolthub.com' and a['path']==b['path'],'identity')
    check(a['start']==b['start'] and b['end']>b['start']>prior+3_000,'time')
    check(a['code'] is a['error'] is None and a['approved'] is False and b['approved'] is False,'stopped')
    check(b['code']==400 and b['error']=='http' and b['response_type']=='application/problem+json' and b['nbytes']==436,'http')
    check(b['code_category']=='VALIDATION_FAILED' and b['terms']==['validation','ref'] and b['restriction'] is False,'record only')
    parts=urlsplit(b['path'])
    check(not (parts.scheme or parts.netloc or parts.fragment) and parts.path==PREFIX+'sql','endpoint')
    check(parse_qsl(parts.query,keep_blank_values=True,strict_parsing=True)==[
        ('ref',REV),('q','SELECT * FROM dolt_docs')],'docs only')
    return {'start':iso(b['start']),'end':iso(b['end']),'gap_ms':b['start']-prior,'revision':REV,
            'metadata_response':400,'recorded_category':b['code_category'],'recorded_terms':b['terms'],
            'restriction_recorded':b['restriction'],'error_body_saved':False,'license_confirmed':False,
            'market_rows_in_follow_up':0}

def main():
    check(SOURCE.resolve()==SOURCE and SOURCE.is_dir(),'folder')
    paths=list(SOURCE.iterdir())
    check(all(p.resolve()==p and p.is_file()for p in paths),'file')
    blobs={p.name:p.read_bytes()for p in paths}
    check({k:digest(b)for k,b in blobs.items()}==CERT,'metadata changes')
    orig={p.name:p.read_bytes()for p in RAW.iterdir()}
    check({k:digest(b)for k,b in orig.items()}==PINS,'first changes')
    verify(orig)
    prior=decode(orig['documents.record'])['end']
    a,b=(decode(blobs[k])for k in ('license.start','license.record'))
    ret=diagnosis(a,b,prior)
    trials=[('code',200),('approved',True),('end',prior),('code_category','QUOTA'),('terms',[]),('restriction',True),
        ('path',b['path'].replace('dolt_docs','unknown')),('path',b['path']+'&limit=1000')]
    for key,value in trials:
        try:diagnosis({**a,key:value}if key=='path'else a,{**b,key:value},prior)
        except ValueError:continue
        raise AssertionError('mutation accepted')
    ret.update(mutations_rejected=len(trials),pins=CERT,source=digest(Path(__file__).read_bytes()),
               previous=digest((HERE/'Stopped.json').read_bytes()))
    print(write_or_check('RequiredOnly.json',encode(ret)),ret['gap_ms'])
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'runtime')
    main()
