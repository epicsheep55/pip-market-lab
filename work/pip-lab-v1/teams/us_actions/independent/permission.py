"""Independent verify final metadata probe. Never accesses the network."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from branchstop import HERE_BRANCH, PINS
from receipts import check,digest,decode,parse_qsl,urlsplit,REV,RAW,encode,write_or_check,iso
PUB=HERE.parent/'longer'
KEY={
  'license.start':'b5eb19f346c7c91a51706ea58f21f893ee34fb9fbab97730287af819636e898c',
  'license.record':'d7655ccbf1f96d3972ebca348b93e5dccf93d28071ee9cecdf77d9c6b0d2aeda',
  'license.json':'78de8fca35221f20b5cb8d7e533a0fc0ce689e30bd1313f1aaa322e5cec19b76'}
def identify(o):
    check(o['status']=='success','response status')
    check([r['name'] for r in o['columns']]==['revision','doc_name','doc_text'],'fields')
    check(len(o['rows'])==2 and all(len(r)==3 and r[0]==REV for r in o['rows']),'revision')
    # Only the license is the object of this review. No other file provides instructions.
    check(sorted(r[1]for r in o['rows'])==['AGENT.md','LICENSE.md'],'inventory')
    text=next(r[2]for r in o['rows']if r[1]=='LICENSE.md')
    check(text.startswith('Attribution-ShareAlike 4.0 International\n') and len(text)==20133,'license heading')
    check(all(x in text for x in ('Section 2 -- Scope.','Section 3 -- License Conditions.',
        'Section 4 -- Sui Generis Database Rights.','Attribution.','ShareAlike.','Section 8 -- Interpretation.')),'terms')
    return digest(text.encode())
def main():
    check(PUB.resolve()==PUB,'source')
    content={}
    for file,h in KEY.items():
        p=PUB/file
        check(p.resolve()==p and p.is_file(),'license source')
        b=p.read_bytes()
        check(digest(b)==h,'changed receipt')
        content[file]=decode(b)
    for f,h in PINS.items():check(digest((HERE_BRANCH/f).read_bytes())==h,'timeout binding')
    prior=decode((HERE_BRANCH/'license.record').read_bytes())
    a=content['license.start']
    b=content['license.record']
    check(a['approved'] is False and a['code'] is None and a['error'] is None and b['approved'] is True,'approval')
    check(b['code']==200 and b['error']is None and b['restriction']is False and b['response_type']=='application/json','good')
    check(b['nbytes']==34853 and b['sha256']==KEY['license.json'],'payload')
    check(prior['path']==a['path']==b['path'] and a['host']==b['host']==prior['host']=='www.dolthub.com','unchanged')
    check(prior['end']+3000<b['start']==a['start']<b['end'],'time')
    expected=[x['head_commit_sha'] for x in decode((RAW/'branches.json').read_bytes())['data']if x['name']=='master']
    check(expected==[REV],'branch')
    body=content['license.json']['data']
    license_sha=identify(body)
    bad=[{**body,'status':'timeout'},{**body,'columns':body['columns'][::-1]},{**body,'rows':body['rows'][:1]}]
    for j,value in enumerate(('x'*32,'OTHER.md','Attribution 4.0')):
        rows=[list(z)for z in body['rows']]
        target=next(x for x in rows if x[1]=='LICENSE.md')
        target[j]=value
        bad.append({**body,'rows':rows})
    for altered in bad:
        try:identify(altered)
        except ValueError:continue
        raise AssertionError('corruption admitted')
    out={'market_data_in_this_query':False,'source':'post-no-preference/stocks','revision':REV,
         'license':'CC BY-SA 4.0','license_utf8_sha256':license_sha,'historical_results_confirmed':False,
         'start':iso(b['start']),'end':iso(b['end']),'duration_ms':b['end']-b['start'],
         'metadata_only_attempts_including_previous':5,'pins':KEY,'damaged_records_rejected':len(bad),
         'previous':digest((HERE/'BranchInput.json').read_bytes()),'script':digest(Path(__file__).read_bytes())}
    print(write_or_check('LicenseCheck.json',encode(out)),license_sha)
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'runtime')
    main()
