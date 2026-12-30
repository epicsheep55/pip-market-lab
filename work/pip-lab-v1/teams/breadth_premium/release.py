"""PIP-249. Read-only review of evidence links and reconciled study receipts."""
from pathlib import Path
import re
import struct
import sys
from urllib.parse import unquote,urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replay import ROOT,digest,pack,require,write_or_check
from report import get_json


def pin(f):
    return digest((ROOT/f).read_bytes())


def main(mode):
    require(mode in ('release','check') and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'mode')
    audits={}
    links=0
    for s in ('','cadence/'):
        check=get_json('independent/'+s+'Supplement.json')
        require(check['agreement'] and check['lead_receipt']==pin(s+'Receipt.json')
                and check['peer_receipt']==pin('independent/'+s+'Receipt.json'),'receipt')
        require(all(r['sha256']==pin(s+name+'.csv') for name,r in check['records'].items()),'field proof')
        require(sum(x['rows'] for x in check['records'].values())==check['rows']==7676,'rows')
        require(sum(x['cells'] for x in check['records'].values())==check['fields']==86438,'fields')
        audits[s.rstrip('/') or 'original']={k:check[k] for k in ('fields','rows','agreement','mark_gaps')}
    source=get_json('source_check/Agreement.json')
    require(source['source_sha256']==pin('Source.json') and source['symbol_fields']==318,'archive checks')
    for f in ROOT.rglob('*.md'):
        for href in re.findall(r'\]\(([^)]+)\)',f.read_text(encoding='utf-8')):
            u=urlsplit(href)
            if u.scheme:
                continue
            dest=(f.parent/unquote(u.path)).resolve()
            require(dest.exists() or (mode=='release' and dest==ROOT/'Release.json'),f'{f.name} {href}')
            links+=1
    png=(ROOT/'Gap.png').read_bytes()
    require(png.startswith(b'\x89PNG\r\n\x1a\n') and struct.unpack('>II',png[16:24])==(1100,490),'image')
    hashes={f.relative_to(ROOT).as_posix():digest(f.read_bytes()) for f in ROOT.rglob('*')
            if f.is_file() and f!=ROOT/'Release.json' and '__pycache__' not in f.parts}
    report=dict(sha256=hashes,independent_reconciliation=audits,source_fields=source['symbol_fields'],
                links=links,rendered_chart=[1100,490])
    write_or_check('Release.json',pack(report),mode=='release')
    print(mode,len(hashes),'files',links,'links',audits)


if __name__=='__main__':
    main(*sys.argv[1:])
