"""PIP-90 post-release verification from pinned, local, canonical public artifacts."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import report as r
from oracle import equal,ensure

COMPARISON='f02adec8d3496a0569eecf0628b458b2fb106aa90ddfeb86b7c5ff84b3d4bfa1'
TARGETS=('JUP','RAY','PYTH','WSOL')


def guard(event,args):
    if event in ('socket.connect','socket.getaddrinfo','urllib.Request','subprocess.Popen'):
        raise PermissionError('offline only')
    if event=='open' and type(args[0]) is str:
        location=Path(args[0]).resolve()
        if location.is_relative_to(r.LAB.parents[1]/'outputs'):
            raise PermissionError('no application or runtime')
        if args[2] & (os.O_RDWR|os.O_CREAT|os.O_WRONLY|os.O_APPEND|os.O_TRUNC) and location.parent!=r.HERE:
            raise PermissionError('audit folder only')


def setup():
    ensure(sys.version_info[:2]==(3,12) and __debug__ and sys.flags.isolated and sys.dont_write_bytecode
           and sys.flags.no_site,'Python 3.12 -I -B -S')
    sys.addaudithook(guard)


def pincheck():
    pins=r.source_pins()
    ensure(r.sha(r.HERE/'Comparison.json')==COMPARISON,'comparison evidence')
    earlier=json.loads((r.HERE/'Comparison.json').read_bytes())
    equal(pins,earlier['pins'])
    ensure(earlier['method']==r.sha(r.HERE/'compare.py'),'comparison method')
    old=json.loads((r.HOUR/'Design.json').read_bytes())
    ensure(old['clock']<r.START_MS,'parent timeline')
    for name,digest in old['study']['sources'].items():
        ensure(r.sha(r.HOUR/name)==digest,'parent source')
    return dict(**pins,comparison=COMPARISON,reader=r.sha(r.HERE/'verify.py'))


def validator():
    path=r.HERE.parent/'direct_hour_audit/audit.py'
    raw=path.read_bytes()
    ensure(sha256(raw).hexdigest()==r.AUDIT,'independent one-hour validator')
    module=importlib.util.module_from_spec(importlib.util.spec_from_file_location('hour_controls',path))
    exec(compile(raw,str(path),'exec'),module.__dict__)
    return module


def canonical(data):
    return (json.dumps(data,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n').encode('ascii')


def read(path,digest):
    ensure(type(digest) is str and re.fullmatch('[0-9a-f]{64}',digest),'file pin')
    ensure(path.resolve()==path and path.parent in (r.HOUR,r.OP) and path.is_file()
           and 0<path.stat().st_size<4_000_000,'published artifact')
    raw=path.read_bytes()
    ensure(sha256(raw).hexdigest()==digest,'artifact bytes')
    out=json.loads(raw)
    ensure(canonical(out)==raw,'unique canonical fields')
    return out


def released(count,now):
    ensure(type(count) is int and count in (5,10),'inventory')
    ensure(now>r.START_MS+(2*count-1)*3600000+71000,'before release')


def phase(part,marker,idx,ids,prior,now,audit):
    ensure(set(part)=={'pin','previous','token','index','start','end','halt','observations'},'part schema')
    ensure(type(part['halt']) is bool and type(part['index']) is int and part['index']==idx,'sequence')
    ensure(part['pin']==r.PARENT and part['previous']==(ids[idx-1] if idx%2 else None),'link')
    ensure(set(marker)=={'index','pin','at'} and marker['pin']==r.PARENT
           and type(marker['index']) is int and marker['index']==idx,'opening marker')
    when=r.START_MS+idx*3600000
    ensure(all(audit.positive(k) for k in (part['start'],part['end'],marker['at'])),'times')
    ensure(when<=marker['at']<=part['start']<=part['end']<=now+3000 and part['start']<when+70000,'clock')
    assets=part['observations']
    ensure(set(assets)==set(TARGETS),'asset roster')
    order=idx//2%4
    prior_send=None
    stopped=None
    for label in TARGETS[order:]+TARGETS[:order]:
        row=assets[label]
        keys=('later',) if idx%2 else ('buy','immediate')
        ensure(set(row)==set(keys),'legs')
        purchase=((prior or {}).get(label,{}).get('buy',{}) if idx%2 else row['buy'])
        for key in keys:
            q=row[key]
            passing=audit.quote_valid(q)
            offered=620000 if key=='buy' else purchase.get('minimum')
            if not offered:
                equal({'status':'unpriced'},q)
                continue
            if stopped:
                equal({'status':stopped},q)
                continue
            if q['status']=='overrun':
                ensure(part['end']>=when+64000,'overrun')
                stopped='overrun'
                continue
            ensure(q.get('in_qty')==offered and part['start']<=q['sent']<=q['got']<=part['end'],'request')
            ensure(q['sent']<=when+64000,'last start')
            if prior_send:
                ensure(q['sent']>=max(prior_send['got'],prior_send['sent']+1250),'sequential requests')
            prior_send=q
            if passing:
                ensure(q['got']<=when+70000 and (label!='WSOL' or q['path']=='direct'),'late receipt or control')
            if q['status']=='denied':
                stopped='stopped'
    ensure(part['halt']==(stopped=='stopped'),'service stop')
    ensure(part['end']-part['start']<=70000 or prior_send and prior_send['got']>when+70000,'duration')
    return assets


def flatten(ids,now,audit,get=read,exists=Path.exists):
    ensure(type(ids) is list and len(ids) in (10,20),'source periods')
    released(len(ids)//2,now)
    done=False
    stages=[]
    for idx,digest in enumerate(ids):
        data=r.HOUR/f'Part-{idx:02d}.json'
        marker=r.HOUR/f'Opened-{idx:02d}.json'
        if digest=='missing':
            ensure(not exists(data),'present marked absent')
            done=done or exists(marker)
            stages.append({})
            continue
        ensure(not done,'post-denial data')
        part=get(data,digest)
        started=get(marker,part['token'])
        stages.append(phase(part,started,idx,ids,stages[-1] if idx%2 else None,now,audit))
        done=part['halt']
    return [dict(block=i,asset=a,buy=stages[2*i].get(a,{}).get('buy'),
                 immediate=stages[2*i].get(a,{}).get('immediate'),
                 later=stages[2*i+1].get(a,{}).get('later')) for i in range(len(ids)//2) for a in TARGETS]


def convert_cell(cell):
    vals=cell['margins']
    def dist(k):
        x=vals[k]
        return dict(total=x['total'],lowest=x['minimum'],highest=x['maximum'],positive=x['positive'],
                    flat=x['zero'],negative=x['negative'],after_best_positive=x['remaining_total'],
                    remaining=x['remaining'])
    flags={key:cell['transitions'][alt] for key,alt in
           [('initial','immediate_only'),('later','later_only'),('both','both'),('neither','neither')]
           if cell['transitions'][alt]}
    return dict(observations=cell['paired'],limits={k:v for k,v in cell['passes'].items() if k!='illustrative82'},
                threshold=cell['thresholds']['threshold'] if cell['paired'] else None,initial=dist('initial'),
                later=dist('later'),change=dist('difference'),flags=flags,
                later_positive_and_initial_checks=cell['illustrative_later']['positive'])


def parent_record(flat,ids,audit):
    raw=audit.project_all(flat)
    breakdown=audit.summarize(flat)
    result={}
    checks=0
    for group in (*TARGETS,'three'):
        bins={}
        for cut in ('first_five','last_five','all'):
            k=cut if cut!='all' else ('first_five' if len(flat)==20 else 'all_ten')
            if k not in breakdown:
                bins[cut]=None
                continue
            info=breakdown[k]
            stats=info['main'] if group=='three' else info['by_asset'][group]
            paths={}
            for mode in ('direct','bridge'):
                part=stats['paths'].get(mode)
                if not part:
                    ensure(group=='WSOL' and mode=='bridge','control path')
                    examples={f'{case}_{n}':audit.cell_summary([]) for case,n in audit.names(mode)}
                    count=0
                else:
                    examples=part['costs']
                    count=part['paired']
                    checks+=len(examples)
                paths[mode]=dict(n=count,cases={name:convert_cell(row) for name,row in examples.items()})
            bins[cut]=dict(intended=stats['planned'],ordered_evidence=stats['authenticated_chain_observations'],
                           tally=stats['receipt_codes'],paths=paths)
        result[group]=bins
    return dict(pin=r.PARENT,inputs=ids,per_start=raw,summary=result,scale=10**11),checks


def verify_public(count,source,proof,now,audit,get=read,exists=Path.exists):
    released(count,now)
    doc=get(r.HOUR/f'Summary-{count:02d}.json',source)
    check=get(r.HOUR/f'Verified-{count:02d}.json',proof)
    ensure(len(doc['inputs'])==count*2,'complete inventory')
    flat=flatten(doc['inputs'],now,audit,get,exists)
    trial,checks=parent_record(flat,doc['inputs'],audit)
    n=equal(trial,doc)
    n+=equal(dict(source=source,method=r.PARENT,validator=r.AUDIT,script=r.VALIDATOR,count=count*4,
                  summary_profiles_checked=checks,controls=[176,264]),check)
    blocks=[{row['asset']:row for row in flat if row['block']==i} for i in range(count)]
    return blocks,n


def through(blocks,source,proof,get=read):
    result,excluded=r.reconstruct(blocks)
    prefix=0
    if len(blocks)==10:
        first,_=r.reconstruct(blocks[:5])
        for key,policies in first['plans'].items():
            for group,terms in policies.items():
                for policy,row in terms.items():
                    full=result['plans'][key][group][policy]
                    equal(row['paths'],full['paths'][:5])
                    equal(row['halves'],full['halves'][:1])
                    equal(row['selected'],full['selected'][:5])
                    prefix+=1
    return dict(pin=r.DESIGN,parent=source,proof=proof,result=result),excluded,prefix


def compare(count,replay,source,proof,now,get=read,exists=Path.exists):
    released(count,now)
    audit=validator()
    blocks,verified=verify_public(count,source,proof,now,audit,get,exists)
    expected,excluded,prefix=through(blocks,source,proof)
    output=get(r.OP/f'Replay-{count:02d}.json',replay)
    checked=equal(expected,output)
    repeat,n=verify_public(count,source,proof,now,audit,get,exists)
    equal(blocks,repeat)
    ensure(verified==n,'source changed')
    return dict(blocks=count,accounts=48,paired_paths=48,first_five_prefix_checks=prefix,
                source=source,source_verification=proof,replay=replay,checked_public_fields=verified,
                checked_replay_fields=checked,first_failure_count=len(excluded),
                excluded_arithmetic=excluded,eligible_trades=0,
                limitation='Any amount at or after a rejected forced choice is explanatory arithmetic only. '
                           'It lies outside a feasible account. No cash or sale at that point is credited.')


if __name__=='__main__':
    setup()
    ensure(len(sys.argv)==5 and sys.argv[1] in ('5','10'),'count, replay, summary and verified pins')
    n=int(sys.argv[1])
    now=time.time_ns()//1_000_000
    released(n,now)
    ensure(all(re.fullmatch('[0-9a-f]{64}',v) for v in sys.argv[2:]),'pins')
    before=pincheck()
    readiness=json.loads((r.HERE/'Ready.json').read_bytes())
    equal(before,readiness['inputs'])
    ensure(readiness['test']==r.sha(r.HERE/'dry.py'),'synthetic test changed')
    evidence=compare(n,*sys.argv[2:],now)
    equal(before,pincheck())
    print(r.keep(f'Check-{n:02d}.json',dict(ready=r.sha(r.HERE/'Ready.json'),**evidence)))
