"""Bind the two independently calculated historical review summaries."""
import hashlib,json,runpy,sys
from pathlib import Path
D=Path(__file__).resolve().parent
LAB=D.parent
V=LAB/'teams/visit_totals_review/verify.py'
T=D/'totals.py'
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p,d):
    assert p==p.resolve()and p.is_file() and p.stat().st_size<2_000_000 and sha(p.read_bytes())==d
read(V,'ca49ffa12b689a6fa29d07bac67a22e72066625ec6129fd776044c0c64408583')
read(T,'4af7a4db9da58c32331c55cb451b3fd5e5c89382e5ea4db4ebfba6126e485726')
ver=runpy.run_path(str(V))['run']
op=runpy.run_path(str(T))
def compare(x,y):
    a=x['main']
    for k,t in [('rows','reviews'),('history_consistent','history_consistent'),('pools','pool_periods'),
        ('both_veto_yes','both_risk_yes'),('waiting_all','all_three_wait'),('stored_approvals','stored_approvals'),('actual_pattern','actual_pattern')]:
        assert a[k]==y[t],t
    assert x['maximum']['best']==y['best'] and x['maximum']['largest_absence']==y['largest_within_window_gap_s']
    assert y['seven_plus']==x['reached']['seven'] and y['ten_plus']==x['reached']['ten']
    assert y['mandatory_eight']==x['timing']['full_mandatory']
    for k in ('additional_narrow','additional_optimistic'):assert y[k]==x['timing'][k]
    assert y['all_three_timed']==x['timing']['all_three_timed_waits']
    for a,b in [('waiting','waiting'),('waiting_seven','seven_waiting')]:
        assert {name:details['recorded']for name,details in y[b].items()}==dict(x[a])
    assert all(y['direct_migration'][k]==v for k,v in x['direct_reasons'].items())
    for k,j in y['venues'].items():
        z=x['venue_'+k]
        if z['reviews']:
            assert x['maximum'][k]==j['best']
        else:
            assert j['best']is None and x['maximum'][k]==0
        for name,total in z.items():assert j['pool_periods' if name=='pools'else name]==total
    if 'focus' in x:
        for k in ('focus','others'):
            assert y['followup'][k]=={('pool_periods' if n=='pools'else n):v for n,v in x[k].items()}
    g=y['gate']
    assert x['risk']['gate_no']==g['no'] and x['decline'].get('rug_yes',0)==g['no_with_rug_yes']
    assert x['quotes']==g['quote_states']
    assert {k:v for k,v in x['gate_reasons'].items()if k!='positive'}==g['no_causes']
    assert x['other_roles_yes'].get('rows',0)==g['no_other_seven_required_yes']
    assert x.get('excluded',{})==y['excluded']
def run(keys):
    n=len(keys)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)
    rows=[op['get'](i,z)for i,z in enumerate(keys)]
    files={k:v for item,_,_ in rows for k,v in item.items()}
    z=ver(n,None,True)
    assert z['files']==files
    h=z['manifest_sha256']
    y=ver(n,h,True)
    assert y['files']==files and y['external_manifest_checked'] is True
    early=op['reduce_rows'](rows[:1])
    later=op['reduce_rows'](rows[1:])
    compare(early,y['initial']);compare(later,y['later_descriptive'])
    print('matched',n,h,len(files))
    if n==5:
        path=D/'Totals.json'
        assert json.loads(path.read_bytes())==dict(reader=sha(T.read_bytes()),sources=[item for item,_,_ in rows],early=early,later=later)
        key=D/'Crosscheck.json'
        blob=(json.dumps(dict(verified=y,totals=sha(path.read_bytes()),operator_check=sha(Path(__file__).read_bytes()),independent=sha(V.read_bytes())),sort_keys=True,indent=2)+'\n').encode()
        assert key.resolve()==key
        if not key.exists():
            with key.open('xb')as fp:fp.write(blob)
        assert key.read_bytes()==blob
        print('receipt',sha(blob))
if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    run(sys.argv[1:])
