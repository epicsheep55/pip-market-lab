"""PIP-401. One attempt, public review statuses only. All replay modes use sealed inputs."""
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
import json,runpy,sys,time
F=Path(__file__).resolve().parent
P=F.parents[1]
MODEL=P/'evidence/round49'
BASE=F.parent/'revisit/collect.py'
START=int(datetime(2026,12,30,0,35,tzinfo=timezone.utc).timestamp())
END=START+600
def blob(p):
    assert p.resolve()==p and p.is_file() and 0<p.stat().st_size<3_000_000
    return p.read_bytes()
def enc(o):
    return (json.dumps(o,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def h(p):return sha256(blob(p)).hexdigest()
def store(name,data):
    p=F/name
    assert p.resolve()==p and p.parent==F
    with p.open('xb')as out:out.write(enc(data))
    return h(p)
def pins():
    expected={F/'Plan.md':'9310d443321db0f97a2f7b3445500954641e1edb1c730cdaf73b06e864e8fe88',
              MODEL/'Pin.json':'afbe5d7d3d06678738986080186bbccaa8033b84c5ce481552cd0163327d57f0',
              BASE:'ffc75c783aec63226906553af2db9ba8dbaadd6a38357e66cd217a7b74ecf829'}
    assert all(h(k)==v for k,v in expected.items())
    known=json.loads(blob(MODEL/'Pin.json'))
    assert known['feed.py']=='f1972358812eef85cfe38b629d68283d2ac5af38b6ab47fef170000de604778c'
    assert all((MODEL/k).is_relative_to(MODEL) and '..'not in Path(k).parts and h(MODEL/k)==v for k,v in known.items())
    return {k.relative_to(P).as_posix():v for k,v in expected.items()}
def readers():
    pins()
    a=runpy.run_path(str(BASE))
    a['review'].__globals__.update(START=START,END=END)
    a['f'].A,a['f'].B=START,END
    feed=runpy.run_path(str(MODEL/'feed.py'))
    assert a['review'].__globals__ is a['project'].__globals__
    return a,feed
def validate(model):
    rows=model['rows']
    def key(q):return q['asset'],q['pool'],q['principal']
    def counts(groups,idx):
        assert [i for g in groups for i in g['indices']]==idx
        assert all(len(t['indices'])==t['count'] and t['indices'][0]==t['first'] and t['indices'][-1]==t['last'] for t in groups)
        assert all(g['count']==1 or (g['state']=='veto'and not g['changed']and
                  all(rows[i]['veto']and not rows[i]['quote'] for i in g['indices']))for g in groups)
        return dict(rows=len(idx),lines=len(groups),joined=len(idx)-len(groups),
            multiple=sum(g['count']>1 for g in groups),singleton=sum(g['count']==1 for g in groups),
            changed=sum(bool(g['changed'])for g in groups),quotes=sum(rows[i]['quote']for i in idx),
            approved=sum(g['state']=='approved'for g in groups))
    original=counts(model['groups'],list(range(len(rows))))
    assert model['totals']==dict(rows=len(rows),groups=original['lines'],joined=original['joined'])
    assert [key(t) for t in model['tracks']]==list(dict.fromkeys(map(key,rows)))
    views=[counts(t['groups'],[i for i,r in enumerate(rows)if key(r)==key(t)])for t in model['tracks']]
    alt={k:sum(leg[k]for leg in views) for k in original}
    assert all(alt[k]==original[k]for k in ('rows','quotes','approved','changed'))
    return dict(global_view=original,individual_views=views,combined_index=alt,tracks=len(views),
                lost_rows=0,applied=False,orders=0,permission=False)
def check_model(raw,feed):
    model=feed['from_bytes'](raw)
    assert enc(model['rows'])==raw
    return model,validate(model)
def execute(pin):
    assert END+30<=time.time()<END+600 and h(Path(__file__).resolve())==pin
    assert not any((F/k).exists()for k in ('Attempt.json','Rows.json','Scores.json','Example.json','Totals.json','Missing.json','Unverified.json'))
    attempt=store('Attempt.json',dict(when=time.time(),program=pin,inputs=pins(),start=START,end=END))
    try:
        a,feed=readers()
        f=a['f']
        f.disarmed()
        rows,scores=a['project'](f.public_lines())
        f.disarmed()
        assert pins() and a['seals']() and a['d'].inputs()==a['d'].PINS
        assert h(Path(__file__).resolve())==pin
        assert all(r.keys()==feed['FIELDS'] for r in rows)
        # Validate anonymity and known fields before retaining a projection.
        assert all(all(type(v)in (int,float,bool,str,type(None))and (type(v)is not str or len(v)<=64) for v in r.values())for r in rows)
    except Exception as ex:
        print('missing',store('Missing.json',dict(attempt=attempt,reason=type(ex).__name__,missing=True,authority=False)))
        return
    r=store('Rows.json',rows)
    s=store('Scores.json',dict(attempt=attempt,rows=r,disarmed_before=True,disarmed_after=True,public_only=True,study=scores,automatic_credit=False))
    try:model,counts=check_model(blob(F/'Rows.json'),feed)
    except Exception as ex:
        print('model withheld',store('Unverified.json',dict(scores=s,reason=type(ex).__name__,unverified=True,authority=False)))
        return
    e=store('Example.json',dict(fictional=False,model=model))
    print('receipt',store('Totals.json',dict(scores=s,projection=e,summary=counts)),counts['global_view'],len(scores['qualified']))
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
    if sys.argv[1:]==['prepare']:
        a,feed=readers()
        fake=json.loads(blob(MODEL/'syntheticExample.json'))
        out,counts=check_model(enc(fake['model']['rows']),feed)
        assert fake['fictional'] and enc(out)==enc(fake['model']) and counts['global_view']['rows']==30
        print(h(Path(__file__).resolve()),START,END,counts['global_view']['lines'])
    elif len(sys.argv)==3 and sys.argv[1]=='observe':execute(sys.argv[2])
    else:raise SystemExit('Invalid operation')
