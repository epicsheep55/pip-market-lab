"""Read the final retained document-request attempt. No network calls."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from licensestop import check,decode,encode,iso,digest,SOURCE,CERT,diagnosis,parse_qsl,urlsplit,write_or_check,RAW,PREFIX,REV
HERE_BRANCH=HERE.parent/'branch_format'
PINS={'license.record':'fd632baa8d6bb75cec54c8761442feb1dce6141ef9f7d5bf7d578ea462c6aa7b',
      'license.start':'39176e4d9d49510faf37fb8bb5f9405d746114f9802593bb1d73b217ea153264'}
def status(a,b,prior):
    check(a['start']==b['start'] and b['start']>=prior+3000,'timing')
    check(30000<=b['end']-b['start']<60000,'observed timeout')
    check(a['host']==b['host']=='www.dolthub.com' and a['path']==b['path'],'host, path')
    path=urlsplit(a['path'])
    check(not(path.netloc or path.fragment or path.scheme) and path.path==PREFIX+'sql','route')
    check(parse_qsl(path.query,keep_blank_values=True,strict_parsing=True)==[
         ('ref','master'),('q',"SELECT DOLT_HASHOF('master') AS revision, doc_name, doc_text FROM dolt_docs")],'docs only')
    check(a['approved'] is b['approved'] is False and a['error'] is None and b['error']=='TimeoutError','stop')
    check(a['code'] is b['code'] is None and b['nbytes']==0 and b['sha256']==digest(b''),'no response')
    return dict(start=iso(a['start']),end=iso(b['end']),gap_ms=b['start']-prior,duration_ms=b['end']-b['start'],
                error=b['error'],http=b['code'],license_confirmed=False,last_master_hash_verified=False,
                saved_market_observations=0,observations_available_for_replay=False)

def main():
    check(HERE_BRANCH.resolve()==HERE_BRANCH and HERE_BRANCH.is_dir(),'folder')
    files=list(HERE_BRANCH.iterdir())
    check(all(f==f.resolve() and f.is_file() for f in files),'source')
    blobs={p.name:p.read_bytes()for p in files}
    check({n:digest(b)for n,b in blobs.items()}==PINS,"pin")
    for name,h in CERT.items():
        check(digest((SOURCE/name).read_bytes())==h,'earlier receipt')
    prior=decode((SOURCE/'license.record').read_bytes())['end']
    a,b=(decode(blobs[k])for k in ('license.start','license.record'))
    res=status(a,b,prior)
    tamper=[('nbytes',1),('error',None),('code',200),('approved',True),('end',b['start']),
            ('path',a['path'].replace('dolt_docs','prices')),('path',a['path']+'&limit=1000')]
    for key,value in tamper:
        try:status({**a,key:value}if key=='path'else a,{**b,key:value},prior)
        except ValueError:continue
        raise AssertionError('mutation accepted')
    res.update(pins=PINS,mutations_rejected=len(tamper),script=digest(Path(__file__).read_bytes()),
               previous=digest((HERE/'RequiredOnly.json').read_bytes()))
    print(write_or_check('BranchInput.json',encode(res)),res['duration_ms'],res['gap_ms'])
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'runtime')
    main()
