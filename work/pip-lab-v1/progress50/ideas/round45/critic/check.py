"""PIP-383. Read only the named research plans and public source metadata."""
from collections import Counter
from datetime import datetime,UTC
from fractions import Fraction
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv,json,re,sys,math,mmap,struct

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
INPUTS="""
Study.md
inputs/majors.json
inputs/solana.json
engine/tape.py
venue_public/Plan.md
venue_public/Manifest.json
later_archive/Plan.md
later_archive/Manifest.json
teams/quantity_hold/Plan.md
teams/quantity_hold/Rules.json
teams/spot_fit_213/Plan.md
teams/breadth_premium/Plan.md
teams/breadth_premium/Source.json
three_places/Plan.md
three_places/Source.json
sectors/Sources.md
sectors/Downloads.json
solana_history/Sources.md
solana_history/Downloads.json
fresh/Study.md
fresh2/Study.md
fresh2/Archives.json
fresh2/Reuse.json
teams/legacy/Plan.md
teams/legacy/results/sources.csv
""".split()


def check_activity(meta,pins):
    # The only numeric field unpacked is the presence test at offset 40.
    # Archive hashing includes every byte without decoding other fields.
    path=ROOT/'inputs/solana.bin'
    assert path==path.resolve() and meta['bar'].split()[5]=='count'
    syms=meta['symbols']
    n=meta['hours']
    assert len(syms)==7 and path.stat().st_size==7*n*56
    def utc(i):
        return datetime.fromtimestamp(meta['start']+3600*i,UTC).strftime('%Y-%m-%dT%H:00Z')
    def present(data,start):
        flag=struct.unpack_from('<d',data,start+40)[0]
        return math.isfinite(flag) and flag>0
    with path.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        pins['inputs/solana.bin']=sha256(data).hexdigest()
        assert pins['inputs/solana.bin']==meta['sha']
        masks={s:[present(data,(j*n+h)*56) for h in range(n)] for j,s in enumerate(syms)}
    common=[all(x) for x in zip(*masks.values(),strict=True)]
    active=[]
    begin=None
    for t,on in enumerate(common+[False]):
        if on and begin is None:
            begin=t
        if not on and begin is not None:
            active.append((begin,t))
            begin=None
    assert sum(end-start for start,end in active)==sum(common)
    first=next(((start,start+168) for start,end in active if end-start>=168),None)
    longest=max(active,key=lambda p:p[1]-p[0]) if active else None
    grid=[d for d in range(168,n,6) if all(common[d-168:d])]
    whole_day=next((d for d in grid if d%24==0),None)
    dates={}
    for label,stamp in (('study_start','2025-01-01'),('full','2025-08-01'),('restart','2026-08-01')):
        d=(int(datetime.fromisoformat(stamp).replace(tzinfo=UTC).timestamp())-meta['start'])//3600
        dates[label]=dict(at=utc(d),missing_warmup_hours=168-sum(common[d-168:d]),
            missing_shared_hours_including_warmup=common[d-168:].count(False),
            reviews_with_complete_warmup=sum(t>=d for t in grid),reviews=(n-d)//6)
    return dict(missing_by_symbol={s:v.count(False) for s,v in masks.items()},
        calendar_hours=n,missing_symbol_hours=sum(v.count(False) for v in masks.values()),
        hours_missing_at_least_one=n-sum(common),hours_all_active=sum(common),
        earliest_168_hour_window=[utc(i) for i in first] if first else None,
        earliest_six_hour_review=utc(grid[0]) if grid else None,
        earliest_midnight_review=utc(whole_day) if whole_day is not None else None,
        longest_active_hours=longest[1]-longest[0] if longest else 0,
        longest_start_until_exclusive=[utc(i) for i in longest] if longest else None,
        fixed_starts=dates,
        limitation='Boolean count field only. Activity does not validate prices, size, liquidity, continuity of fills or execution.')


def check():
    raw={}
    pins={}
    for name in INPUTS:
        path=ROOT/name
        assert path==path.resolve() and ROOT in path.parents
        raw[name]=path.read_bytes()
        pins[name]=sha256(raw[name]).hexdigest()
    def source(name):
        assert name in INPUTS and name.endswith('.json')
        return json.loads(raw[name])
    def plan(name):
        assert name in INPUTS and name.endswith('.md')
        return raw[name].decode('utf8')
    def check_bases(names,text):
        assert all(re.search(r'\b'+name+r'(?:USDT|USDC)?\b',text) for name in names)
    def compiled(name,quote):
        b=source(name)
        assert all(s.endswith(quote) for s in b['symbols'])
        assert b['end']-b['start']==3600*b['hours']
        dates=[datetime.fromtimestamp(b[k],UTC).date().isoformat() for k in ('start','end')]
        bases=sorted(s.removesuffix(quote) for s in b['symbols'])
        check_bases(bases,plan('Study.md'))
        return dict(bases=bases,quote=quote,from_utc=dates[0],until_exclusive=dates[1],
                    calendar_hours=b['hours'],active_per_hour_verified_here=False)
    broad=compiled('inputs/majors.json','USDT')
    sol=compiled('inputs/solana.json','USDC')
    activity=check_activity(source('inputs/solana.json'),pins)
    sol['active_per_hour_verified_here']=True
    main=set(broad['bases'])
    kucoin=source('venue_public/Manifest.json')
    rules=source('teams/quantity_hold/Rules.json')
    assert main==set(kucoin['missing'])==set(rules)
    assert not any(kucoin['missing'].values()) and not kucoin['stopped']
    for name in ('teams/quantity_hold/Plan.md','teams/spot_fit_213/Plan.md','venue_public/Plan.md'):
        check_bases(main,plan(name))
    assert 'hypothetical' in plan('teams/quantity_hold/Plan.md')
    sector=source('sectors/Downloads.json')
    three=source('three_places/Source.json')
    wider=source('teams/breadth_premium/Source.json')
    later=source('later_archive/Manifest.json')
    alternate=source('solana_history/Downloads.json')
    assert later['complete'] and len(later['sources'])==28
    refs=['three_places/Source.json','sectors/Downloads.json','solana_history/Downloads.json','later_archive/Manifest.json']
    assert all(wider['pins'][n]==pins[n] for n in refs)
    assert '5m' in {v['interval'] for v in wider['symbols'].values()}
    assert 'daily' in plan('teams/breadth_premium/Plan.md') and 'daily' in plan('three_places/Plan.md')
    assert 'No claim' in plan('later_archive/Plan.md')

    def archive(meta,start,end,expected):
        rows=meta['files']
        assert meta['count']==len(rows)==len({(r['symbol'],r['month']) for r in rows})
        result={}
        for symbol in sorted({r['symbol'] for r in rows}):
            assert symbol.endswith('USDT')
            subset=[r for r in rows if r['symbol']==symbol]
            months=sorted(r['month'] for r in subset)
            assert len(months)==expected and months[0]==start and months[-1]==end
            ok=[r for r in subset if r['status']=='verified']
            assert all(r['status'] in ('verified','missing') for r in subset)
            assert all(r['info']['file']==symbol+'-1h-'+r['month']+'.zip' for r in ok)
            n=sum(r['info']['expected'] for r in ok)
            valid=sum(r['info']['usable'] for r in ok)
            result[symbol[:-4]]=dict(verified_months=len(ok),absent_months=expected-len(ok),
                unavailable_hours_inside_files=n-valid,usable_hours=valid,
                full_coverage=len(ok)==expected and n==valid)
        return result
    sectors=archive(sector,'2024-01','2026-11',35)
    trio=archive(alternate,'2024-03','2026-11',33)
    check_bases(sectors,plan('sectors/Sources.md'))
    check_bases(trio,plan('solana_history/Sources.md'))
    check_bases(set(sectors)|set(trio),plan('teams/breadth_premium/Plan.md'))
    assert set(trio)<=set(sol['bases']) and set(trio).isdisjoint(main)
    assert all(s in wider['symbols'] for s in set(sectors)|set(trio))
    cap=Fraction('.62')
    for panel in (sectors,trio):
        for name,r in panel.items():
            summary=wider['symbols'][name]
            ref=summary['reference_min_usd']
            if name+'USDT' in three['minimum']:
                assert Fraction(ref)==Fraction(three['minimum'][name+'USDT'])
            r.update(breadth_input=summary['interval'],modeled_quantity_rule_present=name in rules,
                     recorded_reference_min_usd=ref,
                     reference_exceeds_cap=None if ref is None else Fraction(ref)>cap,
                     in_original_seven=name in main)
    other=Counter()
    for name,r in sectors.items():
        if r['full_coverage'] and not r['in_original_seven']:
            other['previously_named']+=1
            other['recorded_min_above_cap' if r['reference_exceeds_cap'] else 'no_min_recorded']+=1
            other['with_quantity_rule']+=int(r['modeled_quantity_rule_present'])
            assert r['usable_hours']==25560 and r['reference_exceeds_cap'] is not False
    assert other==dict(previously_named=7,recorded_min_above_cap=4,no_min_recorded=3,with_quantity_rule=0)
    assert all(Fraction(v)>cap for v in three['minimum'].values())
    assert three['count_over_ticket']==len(three['minimum'])==12
    mixed=Counter(v['interval'] for v in wider['symbols'].values())
    assert mixed=={'1h':11,'1d':12,'5m':3}

    legacy=list(csv.DictReader(StringIO(raw['teams/legacy/results/sources.csv'].decode('ascii'))))
    assert len(legacy)==343
    bad=set()
    names=set()
    for r in legacy:
        k=r['path'].split('/')[-1]
        s,_,date=k.removesuffix('.zip').split('-',2)
        assert s.endswith('USDT') and '-1h-' in k
        names.add(s[:-4])
        if any(int(r[key]) for key in ('invalid','inactive','absent')):
            bad.add(date)
    check_bases(names,plan('teams/legacy/Plan.md'))
    assert len(names)==7
    original={r['path'].split('/')[-1]:r['archive_sha256'] for r in legacy}
    current={r['info']['file']:r['info']['sha256'] for r in sector['files'] if r['status']=='verified'}
    extra={r['file']:r['sha256'] for r in later['sources']}
    def aliases(left,right):
        same=left.keys()&right.keys()
        assert all(left[k]==right[k] for k in same)
        return dict(sorted(Counter(k.split('-')[0] for k in same).items()))
    tail=aliases(current,extra)
    old=aliases(current,original)
    assert sum(tail.values())==20 and sum(old.values())==4
    assert raw['fresh/Study.md']==raw['fresh2/Study.md']
    fresh=source('fresh2/Archives.json')['files']
    reuse=dict(source('fresh2/Reuse.json')['previous'])
    prior={r['symbol']+'-1h-'+r['month']+'.zip.meta':r['original_meta_hash'] for r in fresh if 'original_meta_hash' in r}
    assert prior==reuse
    counts=Counter(r['status'] for r in fresh)
    assert len(fresh)==168 and counts=={'verified':115,'unavailable':53}
    assert all(r['status']=='unavailable' for r in fresh if r['symbol']=='XEMUSDT')
    assert len([r for r in fresh if r['symbol']=='XEMUSDT'])==24
    check_bases({r['symbol'][:-4] for r in fresh},plan('fresh2/Study.md'))
    return dict(
        task='PIP-383',inputs=pins,
        scope='Named public manifests, plans and prior USDC activity mask only. No price fields, simulated returns or off-lab sources.',
        conclusion='No reviewed alternative documents prior non-use, a separate price source and matching small-order rules together.',
        majors_binance=broad,kucoin=dict(bases=sorted(main),calls=kucoin['calls'],missing=sum(kucoin['missing'].values()),
            sizing='Seven modeled KuCoin USDT rule records. No proof of lot rules in force historically.'),
        solana_binance=sol,solana_activity=activity,solana_history_usdt=trio,
        quote_overlap='The three USDT bases also appear in the prior USDC study. A different quote on Binance is not an independent venue.',
        sectors_usdt_by_symbol=sectors,sector_inventory_outside_main=other,
        interpretation='Counts describe individual records in already named universes. No claim that the exact intersection was tested or designated in advance.',
        breadth_premium=dict(input_intervals=mixed,linked_manifests=refs,
            limitation='A mixed-frequency panel aggregated by day. Sector hourly records for some same names are separate from the daily inputs.'),
        three_places=dict(interval='1d',reference_minima_over_62c=three['count_over_ticket'],daily_rows=three['price_rows']),
        legacy=dict(archive_month_slots=len(legacy),calendar_months_with_gaps=sorted(bad),
            limitation='Local sources.csv gives digest and gap metadata only. Its referenced original archive is outside this lab.'),
        fresh=dict(identical_study_bytes=True,reused_metadata=len(reuse),source_month_slots=counts,
            XEMUSDT_slots_unavailable=24,limitation='No separate fresh/Archives.json in the named source inventory. fresh2 records earlier metadata reuse.'),
        repeated_zip_digests=dict(later_against_sectors=tail,legacy_against_sectors=old),
        limitations=['Different quote assets and tickers do not establish equivalent order books or assets.',
                     'Compiled USDC metadata gives a calendar and hashes, without an hourly activity ledger.',
                     'An unlisted minimum is unknown. Price files do not establish liquidity or executable size.',
                     'The reviewed materials have no matched second hourly venue manifest for the alternative assets.'])


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    content=(json.dumps(check(),indent=2,sort_keys=True)+'\n').encode('ascii')
    if sys.argv[1:]==['verify']:
        assert (HERE/'09.json').read_bytes()==content
    else:
        assert len(sys.argv)==1
    sys.stdout.buffer.write(content)
