"""Historical coverage only. Print 03.json. Only listing timestamps from three ZIPs."""
import csv
import hashlib
import io
import json
import sys
import zipfile
from collections import Counter
from datetime import UTC, datetime as dt, timedelta
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Use Python 3.12 -B -I -S')
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
H = timedelta(hours=1)
pins = {}


def verify(file, sha):
    path = (LAB/file).resolve()
    assert path.is_relative_to(LAB)
    with path.open('rb') as stream:
        assert hashlib.file_digest(stream,'sha256').hexdigest() == pins.setdefault(file,sha) == sha
    return path


def date(day):
    return dt.fromisoformat(day+'T00:00Z')


def stamp(t):
    return t.strftime('%Y-%m-%dT%H:%MZ')


def month(t):
    return t.strftime('%Y-%m')


def bounds(m):
    left = date(m+'-01')
    return left,(left+32*24*H).replace(day=1)


def grid(t):
    assert t.minute==t.second==0
    return t+((-t.hour)%6)*H


def contents(file):
    return verify(file,design['pip-lab-v1/'+file]).read_text('utf8')


def roster(names, kept, hours):
    assert set(names)==set(kept)
    return dict(tickers=sorted(names),also_in_majors=sorted(set(names)&majors),
                absent_from_old_roster=sorted(majors-set(names)),
                hours_per_ticker=hours,valid_asset_hours=sum(kept.values()),
                missing_asset_hours=hours*len(names)-sum(kept.values()),
                missing_by_ticker={s:hours-kept[s] for s in names})


def fresh():
    policy=json.loads(contents('fresh2/Protocol.json'))['design']
    prep=json.loads(contents('fresh2/Prepared.json'))
    manifest=json.loads(contents('fresh2/Archives.json'))
    for doc in ('Study.md','Read-note.md'):
        contents('fresh2/'+doc)
        assert policy['files'][doc]==pins['fresh2/'+doc]
    assert prep['archive']==pins['fresh2/Archives.json']
    assert manifest['pin']==prep['pin']==pins['fresh2/Protocol.json']
    names=policy['roster']
    start,first,end=map(date,('2018-01-01','2018-02-01','2020-01-01'))
    hours=(end-start)//H
    by_month={(r['symbol'],r['month']):r for r in manifest['files']}
    assert len(by_month)==len(manifest['files'])==168
    assert set(by_month)=={(s,m)for s in names for m in policy['dates']}
    valid=Counter({s:0 for s in names})
    unavailable=Counter({s:0 for s in names})
    listed={}
    for (s,m),r in sorted(by_month.items()):
        t,u=bounds(m)
        if r['status']=='unavailable':
            assert r['http']==404
            unavailable[s]+=1
            continue
        a=r['meta']
        assert r['status']=='verified' and a['kept']+a['missing']==a['hours']==(u-t)//H
        valid[s]+=a['kept']
        listed.setdefault(s,m)
    assert dict(valid)==prep['rows'] and valid['XEMUSDT']==0
    assert sum(unavailable.values())==53 and sum(valid.values())==82371
    assert prep['dates']==(end-first)//(6*H)==sum(v[1]for v in prep['months'].values())
    assert prep['full']==sum(v[0]for v in prep['months'].values())==2177
    # A monthly count alone cannot place the first valid slot within a partial month.
    # Only the first 13-byte opening timestamp of each newly listed market is needed.
    staggered={}
    for s in ('ADAUSDT','XRPUSDT','BCHUSDT'):
        m=listed[s]
        t,u=bounds(m)
        a=by_month[s,m]['meta']
        assert a['supplied']==a['kept'] and 0<a['kept']<a['hours']
        file='fresh2/archive/'+s+'-1h-'+m+'.zip'
        with zipfile.ZipFile(verify(file,a['sha256'])) as z:
            assert len(z.namelist())==1
            with z.open(z.namelist()[0]) as stream:
                prefix=stream.read(13)
        assert prefix.isdigit() and int(prefix)%3600000==0
        opened=dt.fromtimestamp(int(prefix)//1000,UTC)
        assert opened==u-a['kept']*H
        ready=grid(opened+168*H)
        if ready>u:
            following=by_month[s,month(u)]['meta']
            assert following['hours']==following['kept'] and ready<bounds(month(u))[1]
        staggered[s]=dict(first_observation=stamp(opened),first_individual_review=stamp(ready))
    four=dt.fromisoformat(staggered['ADAUSDT']['first_individual_review'])
    names4=sorted(s for s in names if listed.get(s,'9999-12')<=month(four))
    assert names4==['ADAUSDT','BTCUSDT','ETHUSDT','LTCUSDT']
    assert all(by_month[s,month(four)]['meta']['kept']==720 for s in names4[1:])
    assert all(n==0 for m,(n,_) in prep['months'].items() if m<month(four))
    assert prep['months'][month(four)][0]==(bounds(month(four))[1]-four)//(6*H)
    assert all(s in names4 for s in names if listed.get(s,'9999-12')<month(four))
    return dict(**roster(names,valid,hours),archive_start=stamp(start),end_exclusive=stamp(end),
                roster_as_of='2018-01-07',planned_start=stamp(first),scheduled_reviews=prep['dates'],
                first_verified_month={s:listed.get(s) for s in names},
                unavailable_symbol_months=sum(unavailable.values()),verified_symbol_months=168-sum(unavailable.values()),
                first_partial_months=staggered,first_four_review=stamp(four),first_four_tickers=names4,
                first_four_possible_entry=stamp(four+H),reviews_with_four_or_more=prep['full'],
                reviews_with_all_seven=0,first_seven_review=None,first_seven_possible_entry=None,
                full_roster_continuous=False,unseen=False)


def legacy():
    contents('teams/legacy/Plan.md')
    def read(file):
        return list(csv.DictReader(io.StringIO(contents('teams/legacy/results/'+file+'.csv')),strict=True))
    source,outages,months=map(read,('sources','outages','coverage'))
    start,first,end=map(date,('2020-01-01','2020-02-01','2024-02-01'))
    hours=(end-start)//H
    valid=Counter()
    sources=set()
    omitted=Counter()
    for r in source:
        s,m=Path(r['path']).stem.split('-1h-')
        a,b=bounds(m)
        assert start<=a<b<=end and (s,m)not in sources
        sources.add((s,m))
        valid[s]+=int(r['valid'])
        omitted[s,m]=sum(int(r[n]) for n in ('absent','invalid','inactive'))
        assert int(r['valid'])+omitted[s,m]==(b-a)//H
    assert len(sources)==343 and len(valid)==7
    gaps={s:set() for s in valid}
    indexed=Counter()
    for r in outages:
        s=r['symbol']
        t=dt.fromtimestamp(int(r['t']),UTC)
        assert t.strftime('%Y-%m-%d %H:%M')==r['utc'] and start<=t<end
        assert not t.minute and not t.second and t not in gaps[s]
        gaps[s].add(t)
        indexed[s,month(t)]+=1
    assert indexed==omitted and len(outages)==272
    assert all(hours-valid[s]==len(gaps[s]) for s in valid)
    bad=set.union(*gaps.values())
    assert min(bad)>first+H and len(bad)==39
    strict=[]
    for r in months:
        a,b=bounds(r['month'])
        losses=sum(a-224*H<=t<b for v in gaps.values() for t in v)
        assert (r['covered']=='True')==(losses==0)
        assert int(r['asset_hours_missing'])==losses
        if losses==0:
            strict.append(r['month'])
    assert len(months)==48 and len(strict)==28
    # Exclude review D exactly when a missing bar belongs to [D-168h,D).
    schedules=range((end-first)//(6*H))
    frequencies=Counter()
    ready=None
    for i in schedules:
        d=first+i*6*H
        n=sum(not any(d-168*H<=t<d for t in g)for g in gaps.values())
        frequencies[n]+=1
        if ready is None and n==7:
            ready=d
    assert frequencies=={0:400,1:28,7:5416} and ready==first
    return dict(**roster(valid.keys(),valid,hours),archive_start=stamp(start),end_exclusive=stamp(end),
                selection_month='2020-01',verified_symbol_months=len(sources),planned_start=stamp(first),
                data_only_168h_ready=stamp(start+168*H),first_seven_review=stamp(ready),
                first_seven_possible_entry=stamp(ready+H),scheduled_reviews=len(schedules),
                distinct_impaired_hours=len(bad),missing_reasons=dict(Counter(r['reason']for r in outages)),
                reviews_with_all_seven=frequencies[7],reviews_with_four_or_more=sum(v for n,v in frequencies.items() if n>=4),
                strict_224h_plus_month=dict(eligible=len(strict),total=len(months),threshold=36,first=strict[0]),
                full_roster_continuous=False,unseen=False)


design=json.loads(verify('teams/extension_history/Design.json',
    'e43d10fdd86c2c337bab94352c7b56a5008299a0f4cddee6741256fbcf3518ae').read_bytes())['sealed']['sha256_relative_to_work']
contents('teams/extension_history/Protocol.md')
majors=set(json.loads(verify('inputs/majors.json',
    '1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32').read_bytes())['symbols'])
record=dict(task='PIP-383',time_zone='UTC',provider='Binance spot USDT',lookback_hours=168,
            review_spacing_hours=6,first_entry_delay_hours=1,inputs=pins,fresh2=fresh(),legacy=legacy(),
            extension_history=dict(reuses=['fresh2','legacy'],new_price_sources=0,unseen_cohorts=0),
            interpretation='Historical rosters only. Keep missing names and gaps. Readiness does not establish a trade.')
assert record['fresh2']['end_exclusive']==record['legacy']['archive_start']
payload=(json.dumps(record,indent=2,sort_keys=True)+'\n').encode('utf8')
target=HERE/'03.json'
if sys.argv[1:]==['--save'] and not target.exists():
    with target.open('xb') as f:
        f.write(payload)
if target.exists():
    assert target.read_bytes()==payload
sys.stdout.buffer.write(payload)
