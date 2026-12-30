"""Fictional offline integration. Never send these rows to an actual scanner."""
from pathlib import Path
import runpy, sys, json, tempfile, os
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
def run(p):return runpy.run_path(str(p))
cli=run(HERE/'scan.py')
before=run(BASE/'close_pair/verify.py')
after=run(BASE/'year_turn/verify.py')
def no(fn,*args):
    try:fn(*args)
    except (ValueError,OSError):return True
    raise AssertionError('accepted invalid input')
def check():
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    test=before['example']()
    body=before['example_bytes']()
    rejected=cli['scan'](body,before['AT'])
    assert rejected['status']=='rejected' and rejected['error_count']==6 and rejected['orders']==0
    result=cli['analyze'](test,body,fictional=True)
    assert result['ranked']==6 and result['data']=='synthetic'
    a,b=result['groups']
    assert (a['country'],b['country'])==('IL','US')
    assert (a['asof'],b['asof'])==('2026-12-30','2026-12-29')
    assert [v['symbol'] for v in a['observations']]==['PPIL','PLRM','KRUR']
    assert a['observations'][0]['change_pct']=='-1.50000000'
    assert a['observations'][1]['change_pct']=='1.25000000'
    assert [v['symbol'] for v in b['observations']]==['AAPL','AMZN','MSFT']
    assert all(v.get('median_pct')=='0.00000000' for s in (a,b) for v in s['observations'])
    assert 'test_case' not in json.dumps(result)
    # Preserve a logged issue for comparability whenever a peer is missing.
    fragment=b'\n'.join(body.splitlines()[:-1])+b'\n'
    small=cli['analyze'](before['fictional_pairs'](fragment,before['AT']),fragment,fictional=True)
    assert small['ranked']==3 and small['groups'][0]['withheld']==2
    assert no(cli['analyze'],test,body) and no(cli['analyze'],test,fragment)
    assert cli['scan'](b'',None)['status']=='rejected'
    assert cli['scan'](body,'2028-01-01T15:32:08Z')['status']=='rejected'
    assert cli['scan'](body,before['AT'],b'extra')['status']=='rejected'
    p,r,t=after['inputs']()
    assert all(cli['scan'](p,t,roster)['status']=='rejected' for roster in (None,r))
    new=cli['analyze'](after['fictional'](p,r,t),p,fictional=True)
    assert new['ranked']==0 and len(new['groups'])==2 and new['rows']==2 and new['orders']==0
    file=cli['read_export']
    assert file(str(BASE/'close_pair/header.csv')).startswith(b'country,venue,')
    for name in ('',r'\\server\csv\x.csv','//host/remote.csv','file://local/file.csv','https://test/data.csv','COM1.csv','x.csv:x','../sensitive.csv','test.key','x.csv '):
        assert no(file,name)
    print('PASS. Fictional markers rejected by both importers. Six 2026 and two 2027 synthetic observations. Supplier and venue boundaries, price units, sparse groups, chronology and local-only paths checked.')
if __name__=='__main__':check()
