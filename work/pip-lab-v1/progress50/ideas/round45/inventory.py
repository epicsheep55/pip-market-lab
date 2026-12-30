"""PIP-383. Read previous public provenance and presence flags only, with no price decoding."""
from collections import Counter
from datetime import datetime, UTC
from hashlib import file_digest
from itertools import groupby
from math import isfinite
from pathlib import Path
import json
import struct
import sys

assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
pins={}


def bound(name):
    path=ROOT/name
    assert path.is_relative_to(ROOT) and path.resolve()==path and path.is_file()
    with path.open('rb') as f:
        pins[name]=file_digest(f,'sha256').hexdigest()
    return path


def data(name):
    return json.loads(bound(name).read_bytes())


def activity():
    plan=data('protocol.json')['data']
    assert len(plan['arms'])==12
    expected=plan['sources']['solana']
    tape=data('inputs/solana.json')
    path=bound('inputs/solana.bin')
    assert pins['inputs/solana.bin']==expected['bin']==tape['sha']
    assert pins['inputs/solana.json']==expected['json']
    layout=bound('engine/tape.py').read_text('utf-8')
    assert "ST=struct.Struct('<7d')" in layout
    assert 'ST.pack(o,h,l,c,q,n,buy)' in layout
    assert tape['bar'].split()[5]=='count'
    n=tape['hours']
    names=tape['symbols']
    assert len(names)==7 and n==17520
    def utc(h):
        return datetime.fromtimestamp(tape['start']+3600*h,UTC).strftime('%Y-%m-%dT%H:%MZ')
    # Decode only the 6th field of each 56-byte previously used record.
    # All other bytes, including prices and dollar volume, are skipped.
    flag=struct.Struct('<40xd8x')
    rows={}
    with path.open('rb') as source:
        for s in names:
            present=[isfinite(q) and q>0 for (q,) in flag.iter_unpack(source.read(n*flag.size))]
            assert len(present)==n and s.endswith('USDC')
            rows[s]=present
        assert not source.read(1)
    ids=list(map(all,zip(*rows.values(),strict=True)))
    start=0
    runs=[]
    for active,slots in groupby(ids):
        duration=sum(1 for _ in slots)
        if active:
            runs.append((duration,start,start+duration))
        start+=duration
    length,begin,end=max(runs)
    ready=[i for i in range(168,n,6) if all(ids[i-168:i])]
    expiry=[i for i in ready if i+25<n and all(ids[i:i+26])]
    assert len(ready)==1829 and len(expiry)==1763
    assert len(ids)-sum(ids)==418 and length==2781
    return dict(start=utc(0),exclusive_end=utc(n),per_pair_hours=n,
                absent_by_pair={s:n-sum(mask) for s,mask in rows.items()},
                missing_pair_hours=n*7-sum(sum(v) for v in rows.values()),
                missing_clock_hours=n-sum(ids),shared_activity_hours=sum(ids),
                longest_complete_hours=length,longest_from=utc(begin),longest_end_exclusive=utc(end),
                scheduled_reviews=len(range(168,n,6)),warmed_reviews=len(ready),
                first_ready=utc(ready[0]),first_possible_entry=utc(ready[0]+1),
                complete_through_expiry=len(expiry),first_continuous_window=utc(expiry[0]),
                limits='Only the count-presence mask. Complete through expiry is a coverage diagnostic, never an entry filter.')


def overlap():
    lookup=data('progress50/lookup/Catalog.json')
    assert lookup['schedules']==len(lookup['registry'])==98
    assert lookup['accounts']==dict(daily=244,continuation=40,new=0)
    original=set(data('inputs/majors.json')['symbols'])
    kucoin={s[:-4]+'USDT' for s in data('venue_public/Manifest.json')['files']}
    assert original==kucoin and len(original)==7
    sectors=data('sectors/Prepared.json')['groups']
    early=data('sectors/Source-design.json')['data']['groups']
    wider=data('teams/breadth_premium/Source.json')['symbols']
    assert len(wider)==26
    complete=set()
    results={}
    for group in ('upper','next'):
        covered=sectors[group]['coverage']
        assert sorted(covered)==sorted(early[group]) and len(covered)==7
        good={s for s,r in covered.items() if r['active']==r['hours']==25560}
        complete.update(good)
        results[group]=dict(scheduled=len(covered),complete=len(good),
                            baseline_overlap=sorted(set(covered)&original),
                            absent_from_second_feed=sorted(set(covered)-kucoin))
    assert len(complete-original)==7
    assert all(s[:-4] in wider for s in complete-original)
    assert len(complete&original)==5
    # The upper group predated this review and already has one complete source.
    # Filling its two gaps on the second source cannot make the first source unseen.
    missing=results['upper']['absent_from_second_feed']
    assert missing==['ADAUSDT','AVAXUSDT']
    return dict(lookup=dict(schedules=lookup['schedules'],references=lookup['accounts']),
                original=sorted(original),prior_sector_groups=results,
                complete_outside_baseline=7,already_represented_in_wider_studies=7,
                extra_rows_to_corroborate_prior_upper_only=2*(168+487*24),
                fresh_seven_rows_both_sources=2*7*(168+487*24),
                prior_wider_cadences=dict(Counter(v['interval'] for v in wider.values())),
                limit='Combining names after checking availability would condition on survivors. No such basket was proposed or scored.')


def main():
    result=dict(task='PIP-383',owner='ideas',prior_USDC_mask=activity(),catalogue_check=overlap(),
                inputs=pins,new_eligible_cohorts=0,new_protocols=0,scores=0,new_observations=0)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=='__main__':
    main()
