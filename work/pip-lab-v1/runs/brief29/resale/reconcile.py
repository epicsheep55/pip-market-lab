"""Cross-check historical aggregates without reading running application files."""
import json,hashlib,sys
from pathlib import Path
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
assert sys.version_info[:2]==(3,12) and sys.argv[1:] in (['save'],['verify'])
here=Path(__file__).resolve().parent
peer=here.parents[2]/'teams/independent_resale'
files=(here/'Coverage.json',here/'Unavailable.json',peer/'Independent.json',peer/'Reasons.json')
dig=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
own,why,ref,details=[json.loads(f.read_bytes())for f in files]
assert ref['source_sha256']==own['prefix_sha'] and ref['combined_sha256']==own['retained_sha']
assert ref['coverage']['total']==own['rows'] and ref['coverage']['coincident_pool_groups']==0
assert ref['coverage']['missing_cycles']==0 and ref['coverage']['gaps_over_one_minute_including_edges']==0
assert all(dig(here/name)==d for name,d in ref['protocol_sha256'].items())
assert why['coverage']==dig(files[0]) and details['independent_receipt_sha256']==dig(files[2])
assert dig(peer/'count.py')==ref['reader_sha256'] and dig(peer/'reasons.py')==details['detail_reader_sha256']
assert dig(here/'bound.py')==own['code'] and dig(here/'why.py')==why['code']
for a,b in (('outside','outside'),('within','inside')):
    c=own['counts'][a];d=ref['anchors'][b]
    assert (c['count'],c['assets'],c['joint'])==(d['reviews'],d['assets'],d['joint_votes'])
for k,m in ref['windows'].items():
    tally=own['counts']['within']['periods'][k]
    translated={('unusable' if a=='later_quote' else a):v for a,v in tally.items()}
    translated['outside_budget']=own['counts']['outside']['periods'][k]['outside']
    assert translated==m['results'] and sum(translated.values())==12
    reasons=details['first_quote_issues'][k]
    assert sum(reasons.values())==tally['later_quote']==sum(why['detail'][k].values())
    assert reasons.get('impact_above_one_percent',0)==why['detail'][k].get('impact',0)
assert set(ref['windows'])=={'15-30','45-55'}
result=dict(match=True,reader=dig(Path(__file__).resolve()),sources={f.name:dig(f) for f in files},
  rows=own['rows'],cycles=ref['coverage']['continuous_cycles'],unique_time_and_pool=True)
out=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
dest=here/'Agreement.json'
if sys.argv[1]=='save':
    with dest.open('xb')as w:w.write(out)
assert out==dest.read_bytes()
print('Confirmed independent counts and unavailable outcomes',dig(dest))
