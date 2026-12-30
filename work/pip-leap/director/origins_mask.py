"""Read only incomplete historical months to audit missing interval positions.
No market-price, performance or strategy inputs. Complete months trusted as attested.
"""
from datetime import datetime,timezone,timedelta
from pathlib import Path
from hashlib import sha256
from calendar import monthrange
import json,zipfile,io,csv,collections

HERE=Path(__file__).resolve().parent
PUB=HERE.parent/'architecture'/'origins'
MACRO=HERE.parents[1]/'pip-eight-evidence'/'macro-archive'
NAMES=('BCH','BNB','BTC','EOS','ETH','LTC','XRP')
MONTHS=[f'{y}-{m:02}' for y in range(2020,2025) for m in range(1,13) if (y,m)<=(2024,1)]
def start(m):return int(datetime.strptime(m,'%Y-%m').replace(tzinfo=timezone.utc).timestamp())//3600
def fmt(h):return datetime.fromtimestamp(3600*h,timezone.utc).strftime('%Y-%m-%d %H:%M')
def length(m):return 24*monthrange(*map(int,m.split('-')))[1]
def audit():
    manifest=json.loads((PUB/'manifest.json').read_text(encoding='utf-8-sig'))
    assert len(manifest)==343
    flat={(r['symbol'],r['month']):r for r in manifest}
    assert len(flat)==343
    absent=collections.defaultdict(list)
    annotations=collections.Counter()
    for m in MONTHS:
        for a in NAMES:
            r=flat[a+'USDT',m]
            assert r['hours']==length(m)
            if r['bars']==length(m):
                assert not r['inactive'] and not r.get('invalid_intervals_ms')
                continue
            name=a+'USDT-1h-'+m+'.zip'
            assert name==r['file']
            roots=[PUB/'quarantine',PUB/'archive']+([MACRO] if a=='BTC' else [])
            p=next(root/name for root in roots if (root/name).is_file())
            raw=p.read_bytes()
            checksum=p.with_suffix('.zip.CHECKSUM').read_text(encoding='ascii').split()
            assert checksum==[sha256(raw).hexdigest(),name] and checksum[0]==r['sha256']
            with zipfile.ZipFile(io.BytesIO(raw)) as ar:
                assert ar.namelist()==[p.stem+'.csv']
                data=ar.read(ar.namelist()[0]).decode('ascii')
            active=set()
            bad=[]
            lost=[]
            last=-1
            lo=start(m)
            hi=lo+length(m)
            for row in csv.reader(io.StringIO(data)):
                assert len(row)==12
                h,rem=divmod(int(row[0]),3600_000)
                assert rem==0 and lo<=h<hi and h>last
                last=h
                if int(row[6])!=(h+1)*3600_000-1:
                    bad.append([int(row[0]),int(row[6])])
                elif not (int(row[8])>0 and float(row[5])>0 and float(row[7])>0):
                    lost.append(h*3600)
                else:
                    active.add(h)
            assert bad==r.get('invalid_intervals_ms',[]) and lost==r['inactive']
            assert len(active)==r['bars']
            annotations['inspected_zips']+=1
            annotations['truncated']+=len(bad)
            annotations['inactive']+=len(lost)
            annotations['unrecorded']+=length(m)-len(active)-len(bad)-len(lost)
            for h in sorted(set(range(lo,hi))-active):
                absent[h].append(a)
    windows=[]
    for m in MONTHS[1:]:
        s=start(m)
        e=s+length(m)
        prior=[h for h in absent if s-224<=h<s]
        during=[h for h in absent if s<=h<e]
        state=('both' if prior and during else 'prior' if prior else 'during' if during else 'covered')
        windows.append(dict(month=m,status=state,incomplete_prior_hours=len(prior),incomplete_month_hours=len(during),
                            hours=length(m),first_missing=fmt(min(prior+during)) if prior or during else None))
    counts=collections.Counter(z['status'] for z in windows)
    halves=[sum(z['status']=='covered' for z in windows[i:i+24]) for i in (0,24)]
    total=sum(z['hours'] for z in windows)
    excluded=sum(z['hours'] for z in windows if z['status']!='covered')
    assert total==35064 and sum(counts.values())==48
    assert sum(map(len,absent.values()))==sum(x['hours']-x['bars'] for x in manifest)
    by_multiplicity=collections.Counter(len(a) for a in absent.values())
    assert len(absent)>0 and start('2020-02')+24<=min(absent)<start('2024-01')+31*24
    clean=[z['month'] for z in windows if z['status']=='covered']
    frac=[n/sum(halves) for n in halves]
    return dict(archive_scope='Only manifests plus checksum-verified deficient archive members. No price outcomes.',
                measured=dict(annotations),month_status=counts,covered_by_fixed_half=halves,share_of_sample=frac,
                target_months=48,required_months=36,attained=counts['covered']>=36,
                tested_span_hours=total,distinct_incomplete_hours=len(absent),
                missing_hours_by_number_of_coins=by_multiplicity,
                missing_symbol_hours=sum(map(len,absent.values())),
                hours_excluded_with_strict_rule=excluded,
                monthly_status=windows,
                missing_coins_by_utc_hour={fmt(h):a for h,a in sorted(absent.items())},
                available_months=clean)
if __name__=='__main__':
    result=audit()
    (HERE/'origins-mask.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print({k:v for k,v in result.items() if k not in ('monthly_status','missing_coins_by_utc_hour')})
