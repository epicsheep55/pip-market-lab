"""PIP-66 independent earlier-day accounting with PIP-64 mathematics."""
import sys
import csv
import io
import json
from collections import namedtuple,Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
TRIAL = LAB/'opening_trial'
ORIG = HERE.parent/'pump_replica'
START,STOP = 1792022700,1792025400
FROZEN = {
    'opening_trial/Plan.md':'04f44da23726c82905aa30a5e90444fef857bbba12e7fe1242ff3b35fabea76c',
    'opening_trial/projection.py':'0d62ed4e682b281f4aeec7ccae8adb43d85099cf32f13831d402df62729082ed',
    'opening_trial/Projection.json':'19b901149ec7ecbcfe3c766fbccca870a607882860785a1e92e885a43a883d19',
    'opening_trial/Input.json':'174360d63e239133f83bda057cd7cefc765d3f1466e688cd3a35e8d8a6dcc862',
    'teams/pump_replica/lock.py':'294ae051457934a1269502cbea0eb0c0b8aeecc3315c44bbde7d137735fc59d5',
    'teams/pump_replica/math64.py':'113b1e2630247189bc5a6b36bf53d99e58922381c82b3e57005158ad8ded362c',
    'teams/pump_replica/rebuild.py':'dd72ac7529d2efb9039c14b288a763ada22e58b1238afc69b5cff35e240abf4c',
    'teams/pump_replica/replay_check.py':'295325590b6f633bfa4d0763b4d2a736414a78fea7d5189a0096018807ca0855',
    'teams/pump_replica/verify_marks.py':'c3a9595d6182f6ef8e828255e32b2ba393026fdc14d59fc5cba7f4aea94653e6',
    'teams/pump_replica/synthetic.py':'e1303e908f96f168c741180be76624075e75b1d74e9a755170785e34b2304cb8',
    'teams/pump_replica/marks_check.json':'088daaaca381b1661af286f3df8bb90fee7b3bbe878177feabc6df095e5d31be',
    'teams/pump_replica/seal.json':'0103a4b49962dd394d44f2fcaa9b9e18f3a89fa5620b2ba37ac62ee256b68350',
    'pump_trial/Plan.md':'b9ee4bc66ad4e20dfd16136130da38894fc7a4028b0b2d1fe5e0af1d61ffa9d2',
    'pump_trial/Design.json':'207e9380a5bf8ea2ad1096084509679a2fcbd940b827bc3d784b305786fe6ce1',
    'pump_sample/Projection.json':'5ccd4e710462e7fccdbd6fe618f2c01ad0f1b08a80064295038fe1df7d31859b',
    'pump_sample/events.py':'875786c5d7ea870a80c533e8530e0ee213e1ed51fa721e23ca68b27190ace9d4',
}


def verify_files():
    if sys.version_info[:2]!=(3,12) or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError('use Python 3.12 -I -B -S')
    for k,v in FROZEN.items():
        if sha256((LAB/k).read_bytes()).hexdigest()!=v:
            raise ValueError('changed source '+k)


def offline(event,args):
    if event in ('socket.connect','urllib.Request','socket.getaddrinfo'):
        raise PermissionError('offline reconstruction')


sys.addaudithook(offline)
verify_files()
sys.path.insert(0,str(ORIG))
from lock import keep,sha,check
import math64 as model
import rebuild as previous
from replay_check import convert,setup_summary
sys.path.insert(0,str(TRIAL))
import projection as proj
from events import SOL


def input_receipt():
    verify_files()
    manifest = sha(TRIAL/'Projection.json')
    record = proj.chunks(manifest,False)
    blob = proj.encode(record)
    check(sha256(blob).hexdigest()==FROZEN['opening_trial/Input.json']
          and blob==(TRIAL/'Input.json').read_bytes(),'offline byte ranges')
    check((proj.START,proj.END)==(START,STOP),'time bounds')
    return dict(ranges=len(record['ranges']),size=record['bytes'])


def prices():
    archive = LAB.parents[1]/'tmp'/'pip63-sample'/'SOLUSDC-1m-2026-10-15.zip'
    receipt = json.loads((ORIG/'marks_check.json').read_bytes())['details']
    checksum = archive.with_suffix('.zip.CHECKSUM')
    check(sha(checksum)==receipt['checksum_file'] and sha(archive)==receipt['archive'],'verified marks')
    with ZipFile(archive) as z:
        item, = z.namelist()
        check(z.getinfo(item).file_size<600000,'archive size')
        content = z.read(item)
    check(sha256(content).hexdigest()==receipt['contents'],'price file')
    clocks = {}
    count = 0
    for minute,r in enumerate(csv.reader(io.StringIO(content.decode('ascii')),strict=True)):
        begin = (START-300+60*minute)*1000000
        check(len(r)==12 and int(r[0])==begin and int(r[6])==begin+59999999,'minute ordering')
        o,h,l,c = [Fraction(v) for v in r[1:5]]
        check(0<l<=min(o,c)<=max(o,c)<=h,'candle')
        if minute in (9,24):
            check(int(r[8])>0 and Fraction(r[5])>0,'inactive mark')
            clocks['buy' if minute==9 else 'sell'] = dict(minute=minute,price=r[4],
                                                         end_us=int(r[6]),trades=int(r[8]))
        count += 1
    check(count==1440 and len(clocks)==2,'day')
    return clocks


def seal(tests=None):
    ranges = input_receipt()
    path = HERE/'seal.json'
    if tests is None:
        tests = json.loads(path.read_bytes())['details']['synthetic']
    check(len(tests)>=32,'tests')
    return keep(path,dict(inputs=FROZEN,projection=ranges,marks=prices(),synthetic=tests,
                 sources={k:sha(HERE/k) for k in ('Design.md','replica.py','preflight.py')}),True)


def read(kind):
    record = namedtuple('observation',proj.table.COLUMNS[kind])
    for block in proj.table.read(kind):
        for packet in block.to_batches(max_chunksize=2048):
            yield from map(record._make,zip(*(c.to_pylist() for c in packet.columns),strict=True))


def key(row):
    return row.slot,row.idx,row.seq


def ordered(rows,counter,kind):
    last = None
    for row in rows:
        rank = key(row) if kind=='d' else (row.ts,row.slot,row.idx,row.failed,row.seq)
        check(last is None or rank>last,'stream order '+kind)
        last = rank
        counter['read_'+kind]+=1
        yield row


def join(trades,details,counts):
    rows = ordered(details,counts,'d')
    d = next(rows)
    first = final = None
    for t in ordered(trades,counts,'o'):
        if t.ts<START:
            counts['before']+=1
            continue
        if t.ts>=STOP:
            counts['after']+=1
            continue
        if first is None:
            first = t.slot
            check(d.slot<first,'left coverage')
            while d is not None and d.slot<first:
                counts['prior_details']+=1
                d = next(rows,None)
        check(final is None or t.slot>=final,'slot order')
        final = t.slot
        check(t.venue in ('curve','pumpswap') and type(t.failed)is bool,'event label')
        counts['attempts']+=1
        counts[t.venue+('_failed' if t.failed else '_landed')]+=1
        if t.failed:
            check(t.pool is None and t.migration_pool is None,'failed pool')
            yield t,None
        else:
            check(d is not None and key(t)==key(d) and t.venue==d.venue,'one-to-one detail')
            counts['matches']+=1
            yield t,d
            d = next(rows,None)
    check(counts['before'] and counts['after'] and final is not None,'trade margins')
    check(d is not None and d.slot>final,'right coverage')
    counts['later_details']=1+sum(1 for _ in rows)
    check(counts['read_d']==counts['prior_details']+counts['later_details']+counts['matches'],'details')
    check(counts['read_o']==counts['before']+counts['after']+counts['attempts'],'trades')
    check(counts['attempts']==counts['matches']+counts['curve_failed']+counts['pumpswap_failed'],'failures')


def grade(t,d):
    try:
        why = model.validate(t,d)
    except (TypeError,ValueError):
        return 'unknown'
    if why=='total' and t.side=='buy' and d.instruction.startswith('buy_exact_quote_in'):
        if d.quote_amount_exact-d.user_quote_amount-sum((d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback))==1:
            return 'remainder'
    return {'':'none','component':'formula','nonpositive':'zero','routed':'multi'}.get(why,'unknown')


def inspect(stream,counts):
    for t,d in stream:
        if previous.eligible(t,d,SOL):
            check(type(t.token_2022) is bool,'token extension flag')
            counts[grade(t,d)]+=1
        yield t,d


def guarded_reference(before,now):
    try:
        return model.reference(before,now)
    except (TypeError,ValueError):
        if before is not None and grade(*before)=='unknown':
            return model.Reference('prior_unknown')
        if grade(*now)=='unknown':
            return model.Reference('current_unknown')
        raise


def choices(stream):
    # Only local module bindings change. No file in the earlier study is modified.
    first,ref = previous.BASE,previous.reference
    try:
        previous.BASE,previous.reference = START,guarded_reference
        return previous.identify(stream,SOL)
    finally:
        previous.BASE,previous.reference = first,ref


def run():
    frozen = seal()
    marks = prices()
    rates = tuple(Fraction(marks[k]['price']) for k in ('buy','sell'))
    counts,labels = Counter(),Counter()
    source = join(read('o'),read('d'),counts)
    markets,top,n = choices(inspect(source,labels))
    check(n==sum(labels.values()),'quality denominator')
    activity = setup_summary(markets,top,labels)
    results,details = [],[]
    for face in model.ORDERS:
        for bps,gas in model.INTERVALS:
            config = model.Assumptions(face,bps,gas,*rates)
            part = previous.scenario(config,markets,top)
            details.append(part)
            rows = [(m.flag,m is top,model.trade(config,m.buy,m.sell)) for m in markets]
            for mode in range(3):
                outcome = convert(config,rows,mode)
                item = part['cases'][mode]
                check(outcome['coverage']['outcomes']['priced']==item['priced']
                      and outcome['coverage']['outcomes']['capacity']==item['blocked']
                      and outcome['coverage']['outcomes']['unpriced']==item['unsold'],'crosswalk')
                results.append(outcome)
    check(len(results)==18 and seal()==frozen,'design')
    memory = previous.peak_bytes()
    check(memory<650000000,'memory')
    original_dir = previous.HERE
    try:
        previous.HERE = HERE
        exports = dict(previous.tables(details))
    finally:
        previous.HERE = original_dir
    evidence = dict(seal=frozen,marks=marks,coverage=dict(counts),summary=activity,
                    migration_events=n,scenarios=results,details=details,tables=exports)
    receipt = keep(HERE/'reconstruction.json',json.loads(json.dumps(evidence)),True)
    if not (HERE/'memory.json').exists():
        keep(HERE/'memory.json',dict(peak_working_set=memory,receipt=receipt),True)
    print(receipt,'peak bytes',memory)


if __name__=='__main__':
    run()
