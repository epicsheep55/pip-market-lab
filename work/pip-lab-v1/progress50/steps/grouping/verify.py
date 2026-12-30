"""Reproduce the PIP-401 view using sealed anonymous files. Never read scanner state."""
from pathlib import Path
from hashlib import sha256
import json,sys,runpy
F=Path(__file__).resolve().parent
S=F.parents[1]/'evidence/round52'
R='a3cd687f3d5d76b4fd3b95a5d80c68ba11d0ec88521c8ffd93e2c8d1693fcd8f'
def blob(p):
    assert p.resolve()==p and p.parent in (F,S) and p.is_file() and 0<p.stat().st_size<4_000_000
    return p.read_bytes()
def h(p):return sha256(blob(p)).hexdigest()
def verify():
    assert h(F/'read.py')==R
    assert h(S/'second.py')=='fe0d64a2b0255648d3172b9a63ea26018587143006d85f26a40d3e320ce51885'
    assert h(S/'check.py')=='1bf6436729d6f4d2aa66af58c2d8ee103c59454356fd27c0ce5e4632634fc7a5'
    assert h(S/'Freeze.md')=='5d7bdb78ff41d1285ad5bdd971e1fa0775ba5f48015ee3bc6369682ce4a2b5be'
    assert not any((F/x).exists()for x in ('Unverified.json','Missing.json'))
    base=runpy.run_path(str(F/'read.py'))
    a,feed=base['readers']()
    enc=base['enc']
    def get(n):
        b=blob(F/(n+'.json'))
        j=json.loads(b)
        assert enc(j)==b
        return j
    w=get('Attempt')
    assert w==dict(when=w['when'],start=base['START'],end=base['END'],program=R,inputs=base['pins']())
    assert base['END']+30<=w['when']<base['END']+600
    rows=get('Rows')
    study=a['review'](rows)
    r=h(F/'Rows.json')
    assert enc(get('Scores'))==enc(dict(attempt=h(F/'Attempt.json'),rows=r,disarmed_before=True,
         disarmed_after=True,public_only=True,study=study,automatic_credit=False))
    payload=blob(F/'Rows.json')
    model,summary=base['check_model'](payload,feed)
    assert enc(get('Example'))==enc(dict(fictional=False,model=model))
    assert enc(get('Totals'))==enc(dict(scores=h(F/'Scores.json'),projection=h(F/'Example.json'),summary=summary))
    b=runpy.run_path(str(S/'second.py'))
    i=b['calculate'](b['decode'](payload))
    assert enc(i)==enc(json.loads(blob(S/'Result.json')))
    match=b['verify'](i,model)
    assert match['agree'] and not match['live_authority'] and match['official_credit']==match['verified_trades']==0
    q=i['qualification']
    assert q['official_credit']==q['verified_trades']==0 and not q['live_authority']
    for f in ('first','first_50','first_usable','qualified'):assert enc(study[f])==enc(q[f])
    assert study['coverage']['ok'] and i['coverage']['ok']
    for f in ('start_gap_s','end_gap_s','max_gap_s'):
        assert abs(study['coverage'][f]-i['coverage'][f])<=0.0000005
    for k,v in {'rows':'rows','pools':'markets','repeats':'repetitions','markets_verified':'verified',
                'usable':'usable','approved':'approved'}.items():
        assert study['all'][k]==q['all'][v]
    for k,t in [('guard','all'),('guard50','exact50')]:
        assert study[k]['rows']==q[t]['preliminary'] and study[k]['approved']==q[t]['approved']
    assert q['exact50']['rows']==sum(r['principal']==500000 for r in rows)
    for j,row in enumerate(rows):
        assert i['readings'][j]['both_risk']==(row['rug']and row['macro']and not row['veto'])
    def check(s,t):
        for k,v in {'rows':'rows','lines':'groups','joined':'joined','multiple':'multirow_groups',
                    'singleton':'singletons','changed':'changed','quotes':'quotes','approved':'approvals'}.items():
            assert s[k]==t[v]
        assert t['rows']==t['members']+t['singletons'] and t['members']==t['joined']+t['multirow_groups']
    views=i['views']
    check(summary['global_view'],views['global_view'])
    check(summary['combined_index'],views['selected_total'])
    assert summary['tracks']==len(views['tracks'])==len(model['tracks'])
    for s,t,u in zip(summary['individual_views'],views['tracks'],model['tracks'],strict=True):
        check(s,t)
        for key in ('asset','pool','principal'):assert t[key]==u[key]
    assert summary['lost_rows']==summary['orders']==0 and not summary['applied']and not summary['permission']
    return dict(accepted_display=True,orders=0,authority=False,official_credit=0,
        check=h(F/'verify.py'),model_hash=h(F/'Example.json'),input_hash=r,independent=h(S/'Result.json'),
        assessment=h(F/'Scores.json'),totals=h(F/'Totals.json'),independent_code=h(S/'second.py'),source=R,
        comparison=match,whole_sequence=views['global_view'],by_market_and_size=views['selected_total'],
        coverage=study['coverage'],qualification=q)
if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12)
    assert sys.argv[1:] in (['record'],['verify'])
    agreement=verify()
    packet=(json.dumps(agreement,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    p=F/'Agreement.json'
    if sys.argv[1]=='record':
        assert p.resolve()==p
        with p.open('xb')as out:out.write(packet)
    assert blob(p)==packet
    print(h(p),agreement['comparison']['rows'],agreement['whole_sequence']['joined'],agreement['by_market_and_size']['joined'])
