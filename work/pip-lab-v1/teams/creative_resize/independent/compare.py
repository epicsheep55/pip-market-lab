"""Full cross-check of released reports and dated position histories."""
from collections import Counter
import json
from controls import reproduce,validate_original,diagnostics,paired
from panel import TEAM,HERE,rows,encode,emit,require,digest,as_csv
from replay import KEYS
from reports import details


def results():
    r = (TEAM/'Results.json').read_bytes()
    data = json.loads(r)['sealed']
    attrib = json.loads((TEAM/'Attribution.json').read_bytes())['sealed']
    require(digest(r)==attrib['inputs'],'unsealed attribution input')
    code = (TEAM/'Code.json').read_bytes()
    require(digest(code)==data['code'],'unsealed source code')
    sealed = json.loads(code)['sealed']
    require(digest((TEAM/'Freeze.json').read_bytes())==sealed['freeze'],'changed source freeze')
    for name,expected in sealed['files'].items():
        require(digest((TEAM/name).read_bytes()) == expected, 'changed lead script')
    outputs = {**data['files'],'Effects':attrib['comparison'],'Screens':attrib['gates']}
    actual = {}
    for name,stamp in outputs.items():
        raw = (TEAM/(name+'.csv')).read_bytes()
        require(digest(raw)==stamp['sha256'], 'output hash mismatch')
        records = rows(raw)
        require(len(records)==stamp['rows'],'incorrect row count')
        actual[name.lower()] = records
    return actual


def check(rows_expected,rows_found,keys,partial):
    failures = []
    fields = tuple(rows_expected[0])
    def normalize(value):
        return '' if value is None else str(value)
    def key(row):
        return tuple(normalize(row[k]) for k in keys)
    require((set(fields) <= set(rows_found[0])) if partial else (set(fields) == set(rows_found[0])),
            'field mismatch')
    require(Counter(map(key,rows_expected)) == Counter(map(key,rows_found)), 'inconsistent identifiers')
    # Stable group order preserves every within-account event sequence.
    for a,b in zip(sorted(rows_expected,key=key),sorted(rows_found,key=key),strict=True):
        for field in fields:
            if normalize(a[field]) != b[field]:
                failures.append(dict(key=key(b),field=field,ours=a[field],lead=b[field]))
    report = dict(rows=len(rows_expected),columns=len(fields),
                  checked=len(fields)*len(rows_expected),differences=len(failures))
    return report,failures


def main():
    own = reproduce()
    expected = validate_original(own)
    require(all(json.loads((HERE/'Original.json').read_bytes())[k]==v for k,v in expected.items()),'source check')
    require(as_csv(paired(own))==(HERE/'Pairs.csv').read_bytes(),'pair check')
    require(as_csv(diagnostics(own))==(HERE/'Diagnostics.csv').read_bytes(),'diagnostics check')
    lead = results()
    basic,all_fields,failures = {},{},{}
    for name in ['accounts','sales','daily','decisions','declined']:
        basic[name],bad = check(own[name],lead[name],KEYS,True)
        if bad:
            failures[name+'_core'] = bad
    own.update(details(own))
    for name,table in lead.items():
        id_fields = {'assets':('window','cost','mode','haircut','ticker'),
                     'years':('window','cost','mode','haircut','year'),
                     'holds':('window','cost','haircut','stake'),
                     'screens':('window','cost','mode'),
                     'effects':('family','window','from_cost','to_cost','from_mode','to_mode',
                                'from_haircut','to_haircut')}.get(name,KEYS)
        all_fields[name],bad = check(own[name],table,id_fields,False)
        if bad:
            failures[name] = bad
    if failures:
        emit('Differences.json',encode(failures))
        print({k:(len(v),v[:2]) for k,v in failures.items()})
        raise ValueError('differences saved')
    files = ['compare.py','reports.py','Original.json','Sealed.json','controls.py','Diagnostics.csv','Pairs.csv']
    receipt = dict(original_fields=expected['checked_fields'],primary=basic,all_fields=all_fields,
                   sealed_cells=sum(v['checked'] for v in basic.values()),
                   total_lead_cells=sum(v['checked'] for v in all_fields.values()),
                   differences=0,live_trades=0,hashes={f:digest((HERE/f).read_bytes()) for f in files},
                   lead={f:digest((TEAM/f).read_bytes()) for f in ['Results.json','Attribution.json']})
    emit('Receipt.json',encode(receipt))
    print({k:v for k,v in receipt.items() if isinstance(v,int)})


if __name__ == '__main__':
    main()
