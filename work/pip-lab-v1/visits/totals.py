"""Read only the released aggregate receipts for the visit and route studies."""
import collections
import hashlib
import json
import re
import sys
from pathlib import Path

D = Path(__file__).resolve().parent
LAB = D.parent

def unique(pairs):
    d = dict(pairs)
    assert len(d) == len(pairs)
    return d

def data(rel, expected):
    p = LAB / rel
    assert p.resolve() == p and p.stat().st_size <= 2_000_000
    block = p.read_bytes()
    digest = hashlib.sha256(block).hexdigest()
    if expected is not None:
        assert re.fullmatch('[a-f0-9]{64}', expected) and digest == expected
    return json.loads(block, object_pairs_hook=unique), digest

def number(value):
    assert type(value) is int and value >= 0
    return value

def get(i, keys):
    w, d, g, s, e, c = keys.split(',')
    out = {}
    def read(pattern, ref):
        file = pattern + '-' + str(i) + '.json'
        doc, digest = data(file, ref)
        out[file] = digest
        return doc
    v = read('visits/window', w)['summary']
    more = read('visits/causes', d)
    risk = read('gate/window', g)
    split = read('direct_gate/Split', s)
    why = read('direct_gate/Reason', e)
    test = read('teams/direct_split/Check', None)
    chain = read('return_path/block', c) if i else None
    assert (chain and chain['source']==w) if i else c=='-'
    assert risk['source']==split['source']==test['source']==more['window']==w
    assert why['split']==test['operator']==s
    assert test['groups']==split['groups']
    assert why['index']==risk['index']==split['index']==test['index']==more['period']==i
    a = v['all']
    y = risk['counts']['all']
    z = split['groups']
    assert sum(a['histogram']) == a['rows'] == y['totals']['rows']
    assert sum(a['histogram'][7:])==v['seven']['rows']
    assert sum(o['rows'] for o in y['by_cause'].values())==a['rows']==sum(y['quote_state'].values())
    assert sum(o['reviews'] for o in z.values())==a['rows']==more['subsets']['all']['counts']['rows']
    assert sum(o['approvals'] for o in z.values())==a['stored_approvals']
    assert sum(o['both_risk'] for o in z.values())==a['both_veto_yes']
    assert sum(o['both_flow'] for o in z.values())==a['smart_and_volume']
    assert sum(o['ten'] for o in z.values())==sum(a['histogram'][10:])
    direct = why['counts']
    assert direct['rows']==z['direct']['reviews'] and direct['different']+direct['verified']<=direct['rows']
    assert direct['verified']==z['direct']['migration'] and direct['only_size']<=z['direct']['yes']['POSITION_SIZER']
    if chain: assert chain['out']['checked']==a['rows']
    result = dict(main={k:a[k] for k in ('rows','cycles','pools','history_consistent','smart_and_volume','both_veto_yes','stored_approvals','actual_pattern','waiting_all','paired_intervals','three_prices','three_audits')},
                  timing=more['subsets']['all']['counts'], reached={'seven':v['seven']['rows'],'ten':sum(a['histogram'][10:])},
                  seven=more['subsets']['seven']['counts'], waiting=a['waiting'], waiting_seven=v['seven']['waiting'],
                  risk=y['totals'], gate_reasons={k:o['rows']for k,o in y['by_cause'].items()}, decline=y['gate_no'],
                  quotes=y['quote_state'], other_roles_yes=risk['counts']['mandatory_except_gate']['gate_no'],
                  direct_reasons=direct, excluded=v['excluded'])
    for k,item in z.items():
        result['venue_'+k]={j:value for j,value in item.items() if j not in ('yes','best')}
    if chain:
        for k in ('focus','others'):result[k]=chain['out'][k]
    maxima = dict(best=a['best'],largest_absence=v['largest_absence_seconds'],**{k:o['best']for k,o in z.items()})
    return out, result, maxima

def reduce_rows(rows):
    assert rows
    merged = collections.defaultdict(collections.Counter)
    best = {}
    for _, row, maxima in rows:
        for group, values in row.items():
            for name,value in values.items():
                merged[group][name] += number(value)
        for key,value in maxima.items():
            if value is not None: best[key]=max(best.get(key,0),number(value))
    return dict(maximum=best,**merged)

def run(inputs):
    assert len(inputs) in (3,4,5)
    rows = [get(i, values) for i,values in enumerate(inputs)]
    result=dict(reader=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),sources=[r[0] for r in rows],early=reduce_rows(rows[0:1]),later=reduce_rows(rows[1:]))
    txt=(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
    if len(inputs)==5:
        p=D/'Totals.json'
        assert p.resolve()==p
        if not p.exists():
            with p.open('xb') as fp:fp.write(txt)
        assert p.read_bytes()==txt
    print('aggregate',len(inputs),hashlib.sha256(txt).hexdigest())
    x=result['later']
    for group in ('main','timing','gate_reasons','direct_reasons','focus'):
        print(group,dict(x[group]))

if __name__=='__main__':
    if not (sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__):
        raise SystemExit('Use Python 3.12 -I -B -S')
    run(sys.argv[1:])
