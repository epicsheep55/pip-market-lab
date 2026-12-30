"""One explicit local stock close-pair review. No network, saved state, positions or trades."""
from datetime import datetime, UTC
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from hashlib import sha256
from functools import lru_cache
import argparse, json, os, re, runpy, stat, sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
LIMIT = 4 * 1024 * 1024
PINS = {
    'close_pair/importer.py': '21454666bbece7d1e12e5a53efe7d49e940d1ba4e6041ed29cceb4ca0b139e3b',
    'year_turn/importer.py': '8f1073129407c6166c6c0c95f90686e97152c0f0ca7194e653f1a9c8f3ce40f7',
    'ideas/screen.py': '14110da568ccb91fcb25ba35bcc34d7da4461e1b6d3b24480d717a4ded7a0b83',
}
def check(ok):
    if not ok:
        raise ValueError('unsupported input or unconfirmed dependency')

@lru_cache(maxsize=3)
def module(name):
    path = BASE/name
    check(path.resolve()==path and path.is_file() and sha256(path.read_bytes()).hexdigest()==PINS[name])
    return runpy.run_path(str(path))

def read_export(arg):
    # No discovery, uploads, shell expansion, drive-relative, device paths or remote shares.
    check(isinstance(arg,str) and 1<=len(arg)<=1024 and arg.strip()==arg)
    check(not arg.startswith(('\\','//','~')) and not re.search(r'[\0-\x1f<>|?*"]',arg))
    check(':' not in re.sub('^[a-zA-Z]:[/\\\\]','',arg))
    path=Path(arg)
    check(path.suffix.lower()=='.csv' and '..' not in path.parts and not path.is_reserved())
    path=path.absolute()
    if os.name=='nt':
        import ctypes
        check(ctypes.windll.kernel32.GetDriveTypeW(path.anchor)==3)
    for component in [*reversed(path.parents),path]:
        meta=component.lstat()
        check(not stat.S_ISLNK(meta.st_mode) and not getattr(meta,'st_file_attributes',0)&(
            stat.FILE_ATTRIBUTE_REPARSE_POINT|stat.FILE_ATTRIBUTE_OFFLINE))
    check(path.resolve()==path and stat.S_ISREG(meta.st_mode) and 0<meta.st_size<=LIMIT)
    with path.open('rb') as stream:
        check(os.path.samestat(meta,os.fstat(stream.fileno())))
        body=stream.read(LIMIT+1)
    check(len(body)==meta.st_size)
    return body

def closed(code):
    return dict(status='rejected',research_only=True,orders=0,ranked=0,groups=[],
                errors=[dict(code=code,line=0)],error_count=1)

def analyze(batch,price_bytes,*,fictional=False):
    """Internal bridge. Production always supplies a report from a pinned reader."""
    check(type(fictional) is bool and batch['synthetic'] is fictional and batch['realtime'] is False)
    if batch['status']!='ok':
        check(not batch['rows'])
        result=closed('rejected')
        result.update(error_count=batch['error_count'],errors=batch['errors'])
        return result
    check(batch['error_count']==0 and batch['input_rows']==len(batch['rows']) and batch['rows'])
    check(batch['input_sha256']==sha256(price_bytes).hexdigest())
    lines=price_bytes.decode('ascii').splitlines()
    check(len(lines)==batch['input_rows']+1)
    groups=defaultdict(list)
    seen=set()
    for r in batch['rows']:
        key=(r['country'],r['venue'],r['symbol'])
        check(r['synthetic'] is fictional and r['source']==('synthetic' if fictional else 'user_close'))
        check(r['price_kind']=='close' and r['unit']=='major' and r['continuity']=='verified_no_actions')
        check(r['asof']==batch['latest'][r['country']] and r['prior_asof']<r['asof'])
        check(key not in seen)
        seen.add(key)
        line=lines[r['input_line']-1].split(',')
        check(tuple(line[:3])==key and line[3]==r['instrument_id'] and len(line)==18)
        # Do not compare different suppliers or different trading-day pairs.
        groups[(r['country'],r['venue'],r['currency'],r['asof'],r['prior_asof'],line[10])].append(r)
    screen=module('ideas/screen.py')['screen']
    def rank(k):
        country,venue,currency,day,prior,supplier=k
        view=screen(groups[k],asof=day)
        result=[]
        for r in view['watchlist']:
            v=r['diagnostic']
            check(v['rank']>=1 and v['representative'] and v['peer_count']>=2)
            result.append(dict(symbol=r['symbol'],kind=r['kind'],rank=v['rank'],change_pct=v['return_pct'],
                               median_pct=v['median_pct'],distance_pp=v['deviation_pp']))
        return dict(country=country,venue=venue,currency=currency,asof=day,prior_asof=prior,
                    # Neither supplier nor private record reference is exposed.
                    rows=len(groups[k]),comparable=view['summary']['comparable'],ranked=len(result),
                    withheld=len(groups[k])-len(result),reasons=view['summary']['reasons'],observations=result)
    with ThreadPoolExecutor(max_workers=2) as pool:
        sections=list(pool.map(rank,sorted(groups)))
    return dict(status='reviewed',research_only=True,orders=0,asof_utc=batch['asof_utc'],
                data='synthetic' if fictional else 'supplied_unverified',independently_verified=False,
                ranked=sum(s['ranked'] for s in sections),rows=len(seen),groups=sections,
                interpretation='Absolute move versus the local median. A decline may rank first. No buy or sell signals.')

def scan(price_bytes,cutoff,roster_bytes=None):
    if not isinstance(cutoff,str):return closed('invalid_time')
    if cutoff.startswith('2026-'):
        if roster_bytes is not None:return closed('unexpected_roster')
        batch=module('close_pair/importer.py')['import_pairs'](price_bytes,cutoff)
    elif cutoff.startswith('2027-'):
        current=module('year_turn/importer.py')
        if roster_bytes is None:
            batch=current['import_pairs'](price_bytes,cutoff)
        else:
            batch=current['import_with_roster'](price_bytes,roster_bytes,cutoff)
    else:return closed('calendar_not_covered')
    return analyze(batch,price_bytes)

def main():
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('prices',help='One local authorized CSV using close_pair/header.csv')
    parser.add_argument('--roster',help='Additional independent issue and action evidence for 2027')
    args=parser.parse_args()
    try:
        data=read_export(args.prices)
        extras=read_export(args.roster) if args.roster else None
        now=datetime.now(UTC).isoformat(timespec='seconds').replace('+00:00','Z')
        result=scan(data,now,extras)
    except (OSError,ValueError,RuntimeError,ImportError,KeyError,IndexError,TypeError,OverflowError):
        result=closed('local_file_or_dependency_invalid')
    print(json.dumps(result,ensure_ascii=True,indent=2,allow_nan=False))
    return int(result['status']!='reviewed')

if __name__=='__main__':raise SystemExit(main())
