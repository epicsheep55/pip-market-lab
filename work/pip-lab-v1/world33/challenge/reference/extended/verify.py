"""Read five pinned local inputs only. Return aggregate counts, never source labels."""
from hashlib import sha256
from html import escape,unescape
from pathlib import Path
from urllib.parse import unquote,urlsplit
import csv,io,json,re,unicodedata as ud

ROOT=Path(__file__).resolve().parents[3]
PINS={
    'opportunity/regions/first/rows.jsonl':'4a89a8f7d0b6c9a0cbc11793efefc0fd5f2835da6b9ea4b02da99e2cb4f3f027',
    'operator/filings/Shares.json':'75d83f647ea27f4b220d0a22d0a4830632ad416ba4660322c74ac3ec6f5dba4f',
    'sector/facts.csv':'da35c6fdb2089df981c1aeec78d62426dd1e9b20942d6a3c12a2bbb4c29020c3',
    'sector/lines.csv':'339e915075a58fad9fe317406f3e3d1c3062a3ee445e3a0ca0ffcc8d7f007d94',
    'sector/sub.csv':'fadeff141e635208e13de3357bfb8549b91ebd5df1b7204268f30d7bfac89580',
}


def strings(x):
    if isinstance(x,str):
        yield x
    elif isinstance(x,list):
        for v in x:
            yield from strings(v)
    elif isinstance(x,dict):
        for k,v in x.items():
            yield k
            yield from strings(v)


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    data=[]
    for name,digest in PINS.items():
        content=(ROOT/name).read_bytes()
        assert sha256(content).hexdigest()==digest,name
        data.append(content.decode('utf8'))
    rows=[json.loads(line) for line in data[0].split('\n') if line]
    filing=json.loads(data[1])
    tables=[list(csv.reader(io.StringIO(t,newline=''),strict=True)) for t in data[2:]]
    for table,width in zip(tables,(9,5,9),strict=True):
        assert all(len(row)==width for row in table)
    assert [len(table)-1 for table in tables]==[115,123,4978]
    assert len(rows)==829 and len(filing['rows'])==9815
    nested=[v for row in filing['rows'] for v in row[1]]
    assert len(nested)==12037 and all(len(x)==5 and type(x[1]) is str for x in nested)
    links=[]
    sensitive=formula=controls=truncation=angles=0
    for s in strings([rows,filing,tables]):
        t=ud.normalize('NFKC',s)
        first=next((c for c in t if not c.isspace() and ud.category(c) not in ('Cc','Cf')),None)
        formula+=int(first in {'=','+','-','@'} or s.startswith(('\r','\n','\t')))
        controls+=int(any(ud.category(c) in ('Cc','Cf','Cs') for c in s))
        truncation+=int(len(s)>512)
        angles+=int('<' in s or '>' in s)
        sensitive+=int(escape(s,quote=True)!=s)
        assert unescape(escape(s,quote=True))==s
        if re.match(r'(?i)^(?:[a-z][a-z0-9+.-]*:|//)',t.strip()):
            links.append(s)
    assert formula==controls==truncation==angles==0
    assert sorted(links)==sorted(v['link'] for v in filing['funds'].values()) and len(links)==4
    for link in links:
        u=urlsplit(link)
        assert u.scheme=='https' and u.netloc=='www.sec.gov' and u.path.startswith('/Archives/')
        assert not u.query and not u.fragment and '\\' not in unquote(u.path)
        assert not any(ud.category(c) in ('Cc','Cf') for c in unquote(u.path))
    special=lambda s: escape(s,quote=True)!=s
    regional=sum(special(r['name']) for r in rows)
    filings=sum(special(x[1]) for x in nested)
    assert (regional,filings,sensitive)==(22,498,520)
    return dict(regions=len(rows),regional_sensitive=regional,
                regional_multiple_spaces=sum('  ' in r['name'] for r in rows),
                regional_leading_zero=sum(r['symbol'].startswith('0') for r in rows),
                csv_rows=[len(t)-1 for t in tables],
                csv_sub_zero_codes=[sum(row[k].startswith('0') and row[k].isdecimal() and len(row[k])>1
                                        for row in tables[2][1:]) for k in (2,8)],
                filing_groups=len(filing['rows']),nested_records=len(nested),filing_sensitive=filings,
                affected_groups=sum(any(special(x[1]) for x in r[1]) for r in filing['rows']),
                provenance_only_links=len(links),formula_like=formula,controls=controls,
                over_512=truncation,angle_brackets=angles)


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
