"""Verify the frozen independent receipts. No source imports or provider requests."""
import hashlib,json,sys
from pathlib import Path
assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
assert sys.argv[1:] in ([],['--record'])
HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
pin='8c082d379df5df84b4b1b87acc8637693164fd759bdfce02d8f2b0d850b7a43e'
assert sha((HERE.parent/'revision4'/'Manifest.json').read_bytes())==pin
files={f.name:sha(f.read_bytes()) for f in HERE.iterdir() if f.name!='Final.json' and f.is_file() and f.suffix in ('.md','.json','.py')}
def read(label):
    return json.loads((HERE/(label+'.json')).read_bytes())
assert files['FourthTally.json']=='49187b4806f17a9763a99e69f22b28f59371e87ab99e6ac45fe6fdc8bfa790ed'
tally=read('FourthTally')
assert tally['manifest']==pin
for name,h in tally['pins'].items():
    assert files[name if name.endswith('.py') else name+'.json']==h
s=tally['summary']
assert (s['frames'],s['before'],s['after'],s['max_batch'])==(1209,2129,2083,30)
assert all(not s[n] for n in ('added_calls','more_ids','capacity_breach','panel_delta','duplicate'))
assert read('FirstQueue')['additional_calls']==['jup_stale','ray_stale','overflow_stale']
assert not read('FourthQueue')['additional_calls']
assert len(read('SecondSimultaneous')['only_a_removed_delta'])==3
assert not read('FourthSimultaneous')['only_a_removed_delta']
assert len(read('SecondTiming')['differences'])==50
assert read('FourthTiming')['cases']==480 and not read('FourthTiming')['differences']
assert read('ThirdMixed')['summary']['outside_all']==174
assert read('FourthMixed')['summary']=={'frames':1152,'different_from_live':294}
assert len(read('ThirdIndirect')['accepted_outside_selection'])==18
assert not read('FourthIndirect')['accepted_outside_selection']
assert sum(bool(x['added']) for x in read('ThirdQuiet')['frames'].values())==6
quiet_reordered=[]
for key,x in read('FourthQuiet')['frames'].items():
    assert not x['added'] and not x['omitted']
    previous=read('ThirdQuiet')['frames'][key]['actual']
    kept=[id for id in previous if id in x['expected']]
    restored=[id for id in x['expected'] if id not in previous]
    assert x['actual']==kept+restored
    if x['actual']!=x['expected']:quiet_reordered.append(key)
assert len(quiet_reordered)==6
assert read('Fourth')['fractional']=={'min_inclusive':1000,'max_inclusive':1000,'min_outside':1000,'max_outside':1000,
                                      'cached_beyond_max':0,'cached_at_exact_max':1000}
for filename in files:
    if filename.startswith('Fourth') and filename.endswith('.json') and filename!='FourthDiff.json':
        doc=read(filename[:-5])
        assert doc.get('manifest',doc.get('candidate_manifest'))==pin,filename
record={'review':'scoped_offline_pass','candidate_manifest':pin,'paired_scans':s,
        'mixed_frames':1152,'outside_current_and_ordinary_ownership':0,'different_from_fully_reranked':294,
        'synthetic_time_probes':480,'quiet_with_recovered_ids_appended':quiet_reordered,'files':files}
blob=(json.dumps(record,sort_keys=True,indent=2)+'\n').encode()
dest=HERE/'Final.json'
if sys.argv[1:]:
    with dest.open('xb') as f:f.write(blob)
assert dest.read_bytes()==blob
print(record['review'],len(files),sha(blob))
