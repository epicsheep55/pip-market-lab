"""Verify frozen public-review receipts and document links. Does not fetch or write shop data."""
import argparse
import csv
from fractions import Fraction as Q
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
receipt = HERE/'Verification.json'


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def check():
    assert sys.version_info[:2] == (3,12)
    files = sorted(p for p in HERE.rglob('*') if p.is_file() and
                   p!=receipt and p.suffix in {'.md','.html','.js','.py','.json','.csv','.png'})
    links = 0
    sources = set()
    for p in files:
        if p.suffix not in ('.html','.md'):
            continue
        content = p.read_text(encoding='utf-8')
        raw = re.findall(r'\]\(([^)]+)\)', content) if p.suffix=='.md' else re.findall(r'href="([^"]+)"',content)
        for target in raw:
            if target.startswith('https://'):
                sources.add(target)
                continue
            location = (p.parent/unquote(target.split('#')[0])).resolve()
            assert location.is_file() or location == receipt,(p,target)
            links += 1
        if p.suffix == '.html':
            assert not re.search(r'<script\b[^>]*\bsrc=|<iframe|<img|fetch\(|XMLHttpRequest|localStorage',content)
    cross = json.loads((HERE/'independent'/'Match.json').read_text())
    for f, value in cross['sha256'].items():
        assert digest(HERE/'independent'/f) == value
    assert cross['total']==777
    trial = json.loads((HERE/'trial'/'Arithmetic.json').read_text())
    primary = json.loads((HERE/'Results.json').read_text())
    assert abs(trial['screen_required_share_of_full_refunds'] - 73/120)<1e-12
    extra = json.loads((HERE/'Cancellation.json').read_text())
    assert extra['gridSHA256'] == digest(HERE/'CancellationGrid.csv')
    assert extra['originalSHA256'] == digest(HERE/'Results.json')
    # Separately evaluate the reviewer's closed forms on every row.
    seen = set()
    display_change = {'year1':0,'eachLaterMonth':0}
    with (HERE/'first_export'/'CancellationGrid.csv').open(encoding='utf-8') as f:
        old_rows = list(csv.DictReader(f))
    assert len(old_rows)==7381
    counts = {'both':0,'laterOnly':0,'neither':0}
    with (HERE/'CancellationGrid.csv').open(encoding='utf-8') as f:
        for i,line in enumerate(csv.DictReader(f)):
            x, y = int(line['kept']),int(line['declined'])
            assert (x,y) not in seen and 0<=x<=x+y<=120 and int(line['refunded'])==120-x-y
            seen.add((x,y))
            d = Q(27)+Q(2359,3000)
            year = Q(22439,3)+560*(x+y)-11*d*y
            later = Q(3151,3)+Q(274,5)*(x+y)-d*y
            assert Q(line['year1']) == round(year,2)
            assert Q(line['eachLaterMonth']) == round(later,2)
            before = old_rows[i]
            for k,v in line.items():
                if before[k]!=v:
                    assert k in display_change
                    correct = year if k=='year1' else later
                    assert abs(correct-Q(before[k])) == Q(1,200)
                    assert abs(Q(v)-Q(before[k])) == Q(1,100)
                    display_change[k] += 1
            assert Q(line['peakHours']) == 26
            assert int(line['reachesBoth']) == int(year>=48000 and later>=4000)
            assert year<48000 or later>=4000
            counts['both' if year>=48000 else 'laterOnly' if later>=4000 else 'neither'] += 1
    assert len(seen)==7381
    assert display_change == {'year1':107,'eachLaterMonth':100}
    assert counts == {'both':2146,'laterOnly':2216,'neither':3019}
    assert counts['both']==extra['passing']
    assert primary['sample']['lookup'][8]['upperCount']==70
    assert primary['sample']['lookup'][2]['upperCount']==32
    assert {r['firstTarget']['avoidedIfFull'] for r in primary['alternative']['scenarios'][:3]}=={78,79}
    payload = dict(dateUTC='2026-12-29',task='PIP-280',localLinks=links,
                   distinctExternalLinksCited=len(sources),independentMatchedFields=cross['total'],
                   cancellationGrid=counts, correctedHalfCentDisplays=display_change,
                   pageCheck=dict(widths=[320,375,740,768,1024,1440],sample=42,census=242,
                                  economic=39,invalid=8,errors=[],
                                  note='Recorded local Chrome run. Reproduce separately with node check_page.js.'),
                   sha256={p.relative_to(HERE).as_posix():digest(p) for p in files})
    return (json.dumps(payload, indent=2)+'\n').encode()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--create',action='store_true')
    args=parser.parse_args()
    payload=check()
    if args.create:
        with receipt.open('xb') as f:
            f.write(payload)
    assert receipt.read_bytes()==payload
    result=json.loads(payload)
    print(f"Verified {len(result['sha256'])} file hashes, {result['localLinks']} local references and 7,381 cancellation cases.")
