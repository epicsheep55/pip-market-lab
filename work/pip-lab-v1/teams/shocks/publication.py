"""PIP-210 | verify the public tables and local evidence links, never overwrite study files."""
from pathlib import Path
from urllib.parse import unquote
from decimal import Decimal
from datetime import datetime, UTC
import re
import json
import sys
import hashlib

D = Path(__file__).resolve().parent


def require(yes, reason):
    if not yes:
        raise ValueError(reason)


def read(name):
    return (D/name).read_bytes()


def obj(name):
    return json.loads(read(name))


def sha(name):
    return hashlib.sha256(read(name)).hexdigest()


def audit():
    text = read('README.md').decode('utf-8')
    docs = ('README.md','Plan.md','Revision.md','Schema.md','independent/Review.md')
    links = {}
    for f in docs:
        doc = read(f).decode('utf-8')
        local = [s for s in re.findall(r'\]\(([^)\n]+)\)', doc) if not s.startswith('https://')]
        require(all(((D/f).parent / unquote(v.split('#')[0])).is_file() for v in local), 'missing link ' + f)
        links[f] = len(local)
    tables = [[line.strip('|').split(' | ') for line in block.splitlines()[2:]]
              for block in text.split('\n\n') if block.startswith('| ')]
    tables = [[[value.strip() for value in row] for row in table] for table in tables]
    require(list(map(len,tables)) == [3,5,3,3], 'table shapes')
    a, b, c, e = tables
    diag = obj('Diagnostics.json')
    core = obj('Core.json')
    unit = Decimal(1000000)
    def amount(value):
        return Decimal(value.replace('−','-').replace('$',''))*unit
    def get(window, fee='standard', rule='recovery'):
        return diag['|'.join([window, fee, rule])]
    for row, fee in zip(a,['lower','standard','higher'],strict=True):
        d = get('full',fee)
        require([amount(v) for v in row[1:3]] == [d['sales']*unit,d['wins']*unit], 'sales')
        require([amount(v) for v in row[3:7]] == [d[k] for k in ('gross','fixed','proportional','end')], 'costs')
        require([amount(v) for v in row[7].split(' / ')] ==
                [d['settled_fall']['maximum'],d['marked_fall']['maximum']], 'draws')
    for row, w in zip(b,['full','explore','validation','later','extension'],strict=True):
        require(int(row[1]) == get(w)['sales'], 'standard count')
        comparison = [get(w, rule=k)['end'] for k in ('recovery','adaptive','first','three','sol')]
        comparison.append(get(w, 'higher')['end'])
        for value, truth in zip(row[2:], comparison, strict=True):
            require(abs(amount(value) - truth)<=50, 'end balance '+w+' '+value)
    for pair, cut, w in zip(c,e,['validation','later','extension'],strict=True):
        d, lo = get(w), get(w, 'lower')
        p = d['paired']
        require(pair[1] == str(p['n']) + ' / ' + str(d['sales']), 'pair count')
        require(int(pair[2])==p['distinct_decisions'], 'paired decision count')
        require([amount(v) for v in pair[3:]]==[p['recovery'], p['peer'], p['net_gap']], 'pair value')
        require(d['omissions']['sale']['funded'] and all(q['funded'] for q in lo['omissions'].values()),
                'displayed omissions need funding')
        remaining = [d['omissions']['sale']['remaining_net'],lo['closed_net']]
        remaining.extend(lo['omissions'][k]['remaining_net'] for k in ('sale','month','asset'))
        require([amount(v) for v in cut[1:]]==remaining, 'cuts '+w)
    cases = ['validation', 'later', 'extension']
    m = [x[2] for w in cases for x in core[w+'|standard|recovery']['months']]
    require(len(m)==16 and sum(v<0 for v in m)==15, 'months in red')
    require(get('full')['counts']=={'budget':898,'full':44,'held':67,'order':179}
            and get('full')['distinct_entry_hours']==127 and get('full')['distinct_entry_days']==97, 'funnel')
    require(get('full','lower')['omissions']['sale']['end']==7786634
            and get('full','lower')['omissions']['asset']['end']==6916370
            and get('full','lower')['omissions']['month']['end']==7393207, 'concentration')
    require(sum(not v['funded'] for r in diag.values() for v in r['omissions'].values())==17, 'unfunded')
    require(sha('Recovery.png') == '409c8afc469dc236219b61fa4c9fb1b46fbaac25bfa463e3ccf344115fe10d38',
            'chart')
    for path, pin in obj('independent/ReviewReceipt.json')['evidence'].items():
        require(sha('independent/'+path)==pin,'review evidence')
    for path, pin in obj('Receipt2.json')['outputs'].items():
        require(sha(path)==pin,'scored evidence')
    require(sha('After.csv')==obj('Match.json')['post_score_table'], 'post-score checks')
    require(sha('Receipt2.json') == obj('Match.json')['primary_receipt']
            ==obj('independent/Match.json')['lead_receipt'], 'lead receipt')
    files = list(docs) + ['Recovery.png',
        'Protocol.json','Seal.json','Started.json','Score.log','Seal2.json','Started2.json',
        'Receipt2.json','Score2.log','Repeat2.log','verify.py','Check1.log','verify2.py','Check2.log',
        'After.csv','Match.json','independent/Match.json','independent/ReviewReceipt.json',
        'chart.py','publication.py']
    return {'verified_markdown_rows': sum(map(len,tables)), 'local_links':links,
            'hashes': {k: sha(k) for k in files}}


if __name__ == '__main__':
    require(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'Python 3.12 -B')
    result = audit()
    if sys.argv[1:]==['write'] and not (D/'Publication.json').exists():
        with (D/'Publication.json').open('x', encoding='ascii', newline='') as stream:
            json.dump(dict(utc=datetime.now(UTC).isoformat(), **result),stream,sort_keys=True,indent=2)
            stream.write('\n')
    old = obj('Publication.json')
    require(all(old[k] == result[k] for k in result), 'publication receipt')
    print(result['verified_markdown_rows'],'rows and',sum(result['local_links'].values()),'links verified.')
