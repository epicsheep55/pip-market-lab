"""Post-score comparison of the two frozen PIP-190 outputs. No imports from either scorer."""
from collections import Counter
from pathlib import Path
import csv
import hashlib
import json
import struct
import sys


HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
LAB = LEAD.parent.parent
FIELDS = Counter()


def read(directory, filename):
    return json.loads((directory / filename).read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def agree(section, actual, expected):
    if type(actual) is not type(expected) or actual != expected:
        raise ValueError(section, actual, expected)
    FIELDS[section] += 1


def from_csv(filename):
    with (LEAD/filename).open(newline='',encoding='ascii') as stream:
        return list(csv.DictReader(stream))


def chart(group,symbol,t):
    tape, info = ARCHIVE[group]
    first = info['symbols'].index(symbol)*info['hours']
    step = (t-info['start']) // 3600
    return struct.unpack_from('<7d', tape, 56*(first+step))


def coverage():
    mine, other = (read(d,'Coverage.json') for d in (HERE,LEAD))
    agree('coverage', set(other), set(mine))
    labels = {'too few':'SHORT', 'incomplete':'UNRESOLVED', 'eligible':'ELIGIBLE'}
    mapping = {'source':'source_status','end':'end_exclusive','unknown':'unresolved','adverse_open':'worse_opens'}
    for key, r in mine.items():
        q = other[key]
        for k, value in r.items():
            if k == 'status':
                agree('coverage',q[k],labels[value])
            elif k == 'first_gap':
                agree('coverage',q['gaps'][0]['decision'] if q['gaps'] else None,value)
            elif k == 'absent_sol_hours':
                agree('coverage',q['sol']['intervening_gaps'],value)
            else:
                agree('coverage',q[mapping.get(k,k)],value)


def trade_rows():
    mapped = dict(principal='stake',entry_hex='entry_open',sale_open_hex='sale_open',
                  ratio_hex='ratio',base_0='b0',base_10='b10',base_20='b20',base_50='b50')
    all_rows = read(HERE,'Sales.json')
    buckets = {}
    for mine, lead in zip(all_rows,from_csv('Sales.csv'),strict=True):
        group = mine['key'].split('|')[0]
        buckets.setdefault(mine['key'],[]).append(mine)
        series = chart(group,mine['symbol'],mine['sale'])
        for field, val in lead.items():
            if field == 'worse_open':
                expected = int(mine['reason']=='stop' and series[0] < 0.85*float.fromhex(mine['entry_open']))
            elif field == 'sale_low_hex':
                expected = series[2].hex()
            else:
                expected = mine[mapped.get(field,field)]
            agree('sales', val, str(expected))
    return buckets


def grid(buckets):
    for mine, lead in zip(read(HERE,'Grid.json'),from_csv('Grid.csv'),strict=True):
        for k,v in mine.items():
            agree('grid',lead[k],str(v) if v is not None else '')
        f = mine['f']
        rows = buckets[mine['key']]
        b = 'b' + str(mine['bp'])
        cost = sum(t['b0']-t[b] for t in rows)
        active, trimmed, sol = mine['net'], mine['trim_net'], mine['sol']
        keep = rows.copy()
        if mine['best']>0:
            keep.remove(max(rows,key=lambda r:r[b]))
        cash = 8_000_000
        block = ''
        for sale in keep:
            if sale['stake'] + 2*f > min(820000,cash//10):
                block = str(sale['decision'])
                break
            cash += sale[b] - 2*f
        other = dict(arithmetic_end=8000000+active,fixed_total=2*f*len(rows),proportional_total=cost,
                     wins_both=int(active>max(0,sol)),trim_wins_both=int(trimmed>max(0,sol)),
                     trim_first_block=block,sol_end=8000000+sol)
        for k,v in other.items():
            agree('grid', lead[k], str(v))


def thresholds():
    agree('envelope bytes', (HERE/'Envelope.json').read_bytes(), (LEAD/'Envelope.json').read_bytes())
    rows = read(HERE,'Envelope.json')
    audit = read(HERE,'Boundaries.json')
    external = read(LEAD,'Boundaries.json')
    for values, mine, other in zip(rows,audit,external,strict=True):
        for k in ('key','bp','best','sol'):
            agree('boundaries',other[k],values[k])
        agree('boundaries',other['removed_decision'],mine['best_decision'])
        for prefix, branch in (('','original'), ('trim_','trim')):
            q = other[branch]
            n = mine['trim_n'] if prefix else values['n']
            base = values['base'] - (values['best'] if prefix else 0)
            agree('boundaries',q['n'],n)
            agree('boundaries',q['base'],base)
            for name,k in (('cash','cap'),('cash_and_sol','joint_cap')):
                target, actual = mine[prefix+k], q[name]
                agree('boundaries',actual['cap'],values[prefix+k])
                agree('boundaries',actual['at_cap'],target['pass_margin'])
                field = 'at_zero' if target['failed_fee']==0 else 'at_next'
                agree('boundaries',actual[field],target['fail_margin'])
            account = mine[prefix+'budget']
            budget = mine['trim_budget_cap'] if prefix else values['budget_cap']
            reference = q['funding']
            agree('boundaries',reference['cap'],budget)
            agree('boundaries',reference['first_failed_fee'],account['failed_fee'])
            agree('boundaries',reference['first_block']['decision'],account['first_block'])
            agree('boundaries',reference['first_block']['cash'],account['first_block_cash'])


def periods():
    for mine, lead in zip(read(HERE,'Joint.json'),read(LEAD,'Joint.json'),strict=True):
        for field, expected in mine.items():
            agree('joint periods',lead[field],expected)
        orig, reduced = mine['funded_joint_cap'],mine['trim_funded_joint_cap']
        together = min(orig,reduced) if None not in (orig,reduced) else None
        agree('joint periods',lead['qualifying_cap'],orig)
        agree('joint periods',lead['trim_qualifying_cap'],reduced)
        agree('joint periods',lead['with_best_test_cap'],together)


if __name__ == '__main__':
    if not (sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError('Python 3.12 -B -I -S')
    for source in (LEAD,HERE):
        for file, expected in read(source,'Receipt.json')['sha256'].items():
            agree('hashes',sha(source/file),expected)
    ARCHIVE = {grp: ((LAB/'inputs'/(grp+'.bin')).read_bytes(),read(LAB/'inputs',grp+'.json'))
               for grp in ('majors','solana')}
    coverage()
    grid(trade_rows())
    thresholds()
    periods()
    report = dict(lead_receipt=sha(LEAD/'Receipt.json'), independent_receipt=sha(HERE/'Receipt.json'),
                  comparison=sha(Path(__file__)), checks=FIELDS, differences=0)
    out = HERE/'Agreement.json'
    data = (json.dumps(report,sort_keys=True,indent=2)+'\n').encode('ascii')
    if not out.exists():
        with out.open('xb') as stream:
            stream.write(data)
    if data != out.read_bytes():
        raise RuntimeError('Saved agreement differs')
    print(report)
