"""Count exact source strings only. The dashboard is never imported or executed."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
from html import escape, unescape
import re,unicodedata as U

BIDI=set('\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069')
def flags(s):
    if s is None:
        return {'missing'}
    assert type(s) is str
    first=next((c for c in s if not c.isspace() and U.category(c) not in ('Cc','Cf')),None)
    dirs=set(map(U.bidirectional,s))
    rtl=bool(dirs & {'R','AL'})
    tests={
        'over_search_cap':len(s)>240,'empty':not s,'non_ascii':not s.isascii(),'html_text':any(c in s for c in '&<>'),
        'ampersand':'&' in s, 'angles':'<' in s or '>' in s, 'quote':any(c in s for c in "\"'"),
        'escaped_html':escape(s,quote=True)!=s, 'embed_end':'</script' in s.lower(),
        'rtl':rtl, 'mixed_rtl':rtl and 'L' in dirs, 'hebrew':any('\u0590'<=c<='\u05ff' for c in s),
        'bidi_controls':bool(BIDI.intersection(s)), 'space':any(c.isspace() for c in s),
        'outer_space':s!=s.strip(), 'multi_space':re.search(r'\s{2,}',s),
        'other_space':any(c.isspace() and c!=' ' for c in s),
        'ctrl':any(U.category(c) in ('Cc','Cf') for c in s),
        'punct_symbol':any(U.category(c)[0] in 'PS' for c in s),
        'csv_syntax':any(c in s for c in ',"\r\n'),
        'formula':s.startswith(('\r','\n','\t')) or (first and U.normalize('NFKC',first)[0] in '=+-@'),
        'url_like':re.search(r'(?i)(?:https?://|javascript:|data:|file:|^//)',s.strip()),
        'different_nfc':U.normalize('NFC',s)!=s, 'different_nfkc':U.normalize('NFKC',s)!=s,
        'slashes':any(c in s for c in '/\\'),
    }
    return {k for k,v in tests.items() if v}


WORLD=Path(__file__).resolve().parents[2]
SEALED={
    'dataset':'98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2',
    'opportunity':'7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b',
}
INITIAL='67e4e086523b7a085b8e54e0b655381623b94073f34290fff6255a817877a350'


def normalized(text):
    # Reproduce the initial presentation rule independently for comparison only.
    value=' '.join(''.join(
        ' ' if U.category(c)=='Cc' or c in BIDI or U.category(c)=='Cs' else c for c in text).split())
    return (value if len(value)<=512 else value[:511]+'…') or None


def profile(path, digest):
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==digest
    counts={k:Counter() for k in ('name','symbol','either')}
    changed=Counter()
    distinct={key:(set(),set()) for key in ('name','symbol')}
    total=0
    for line in raw.split(b'\n'):
        if not line:
            continue
        row=json.loads(line.decode('utf8'))
        total+=1
        marks=set()
        for key in distinct:
            text=row[key]
            assert type(text) is str
            tags=flags(text)
            marks.update(tags)
            counts[key].update(tags)
            projected=normalized(text)
            changed[key]+=int(text!=projected)
            distinct[key][0].add(text)
            distinct[key][1].add(projected)
            assert unescape(escape(text,quote=True))==text
            quoted=json.dumps(text,ensure_ascii=False)
            for c in '<>&\u2028\u2029':
                quoted=quoted.replace(c,'\\u%04x'%ord(c))
            assert '<' not in quoted and json.loads(quoted)==text
        counts['either'].update(marks)
    return dict(rows=total,counts={k:dict(sorted(v.items())) for k,v in counts.items()},
                first_render_changes=dict(changed),
                distinct_lost={k:len(a)-len(b) for k,(a,b) in distinct.items()})


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    sources={k:profile(WORLD/k/'first/rows.jsonl',h) for k,h in SEALED.items()}
    union=Counter()
    for data in sources.values():
        union.update(data['counts']['either'])
    assert [s['rows'] for s in sources.values()]==[8852,537]
    assert [s['first_render_changes']['name'] for s in sources.values()]==[110,1]
    assert all(s['first_render_changes']['symbol']==0 for s in sources.values())
    assert union['escaped_html']==391 and union['html_text']==356 and union['quote']==37
    assert union['multi_space']==108 and union['outer_space']==4 and union['over_search_cap']==1
    zeros=['formula','url_like','embed_end','hebrew','rtl','non_ascii','ctrl','bidi_controls']
    assert not any(union[k] for k in zeros)
    return dict(sources=sources, total=sum(r['rows'] for r in sources.values()),
                either={k:union[k] for k in sorted(set(union)|set(zeros))},
                symbol_punctuation=sum(s['counts']['symbol']['punct_symbol'] for s in sources.values()),
                initial_renderer=INITIAL,initial_changes=111,other_sources_included=False)


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
