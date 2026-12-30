"""Independent PIP-62 challenge. Uses only invented observations and temporary count snapshots."""
import copy,hashlib,itertools,json,random,sys
from fractions import Fraction as F
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import model
import verify_aggregate as proof

HOME=Path(__file__).resolve().parent
BASE=HOME.parents[1]
sys.path.insert(0,str(BASE/'quote_lots'))
import record as operator
q=operator.lot
parser=operator.day.reader
check=proof.check
A,B=proof.WINDOWS[0]
NAMES=set(parser.NAMES)
SEVEN=parser.MINIMUM-{'DEV_WATCHER'}
counts=Counter()
subjects=[]
def test(ok,name,section='selection'):
    check(ok,name)
    counts[section]+=1
    if section!='economic': subjects.append(name)

def rejected(fn,name):
    try: fn()
    except (ValueError,KeyError,TypeError): test(True,name,'rejected_mutations')
    else: raise ValueError('accepted mutation '+name)

def enc(x):
    return json.dumps(x,allow_nan=False,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()

def raw(t,cycle=1,yes=NAMES,approval=False,amount=620000,units=100,back=620000,gas=.0031,
        rate=1.,pool='A',scale=6,lag=4,reverse_lag=2,full=True):
    e={k:None for k in parser.MAPPING.values()}
    e.update(mint='fiction'+pool,symbol='fake',pair='market'+pool,token_program='test_only',quote_mint='basis',
             dex_id='pumpswap',source='live',price=1.0,audit_at=t-7,observed_at=t-7,mint_decimals=scale,
             quote_at=t-lag,exit_quote_at=t-reverse_lag,quote_full=full,quote_status='verified' if full else 'missing',
             quote_pool='market'+pool,quote_mint_in_scope='fiction'+pool,entry_quote_raw=amount,tokens_quote_raw=units,
             return_quote_raw=back,quote_usdc_price=rate,impact_pct=1.)
    votes=[dict(agent=k,vote='YES' if k in yes else 'NO',confidence=51,reason='fixture') for k in parser.NAMES]
    return dict(mode='live',source='live',reference_only=False,event='approval' if approval else 'skip',approved=approval,
                at=t,cycle=cycle,roster=parser.VERSION,faults=[],symbol='fake',mint=e['mint'],price=1.,
                evidence=e,evidence_hash=hashlib.sha256(enc(e)).hexdigest(),votes=votes,yes=len(yes),
                vetoes=[k for k in parser.VETOES if k not in yes],market_at=t-1,market_hash='0'*64,
                plan=dict(amount=amount/1_000_000,gas_usd=gas))

def load(items):
    # Create the history document directly and hash it, without calling observe().
    mem={}
    rows=[]
    for row in sorted(items,key=lambda v:(v['at'],v['cycle'])):
        token=row['evidence']
        unique=tuple(token[k] for k in ('mint','pair','quote_mint','dex_id','token_program'))
        info={k:token[v] for k,v in parser.MAPPING.items()}
        point=dict(pool=unique,cycle=row['cycle'],at=row['market_at'],**info)
        earlier=[p for p in mem.get(unique,[]) if point['at']-3600<=p['at']<=point['at']]
        history=dict(current=point,previous=earlier,flagged=False,verified=True)
        row['market_hash']=hashlib.sha256(enc(dict(version=parser.VERSION,history=history))).hexdigest()
        item=q.item(parser.parse,row)
        rows.append(item)
        mem.setdefault(unique,[]).append(point|dict(at=row['at']))
    return rows

def view(v):
    grade,lot=q.read_view(v)
    check(grade=='usable' and lot is not None,'usable synthetic pair')
    return dict(at=v['at'],cycle=v['cycle'],lot=lot,clean=True)

def sample(v):
    e=v['evidence']
    return model.Sample(v['cycle'],e['quote_at'],e['exit_quote_at'],v['at'],e['entry_quote_raw'],e['tokens_quote_raw'],
                        e['return_quote_raw'],v['plan']['amount'],v['plan']['gas_usd'],e['quote_usdc_price'])

def economics():
    prior=[419999,420000,620000,793800,800000,800001]
    rates=[None,.995,1.005]
    costs=[(0.,0.),(.0031,.0031),(.0030645,.0062),(0.,1e-200)]
    signs=Counter()
    for principal,r0,r1,(g,h),quantity in itertools.product(prior,rates,rates,costs,[99,100,101]):
        old=raw(A+12,amount=principal,rate=r0,gas=g)
        old_q=view(old)
        old_case=sample(old)
        need=principal*max(1,F(str(r0 or 1)))+(F(str(g))+F(str(h)))*1000000
        bound=need/min(F(1),F(str(r1 or 1)))
        for back in [int(bound)-1,int(bound),int(bound)+1]:
            later=raw(A+912,cycle=2,units=quantity,back=back,rate=r1,amount=420000,gas=h)
            later_q=view(later)
            subject=q.compare([old_q,later_q],old_q,900,1800)
            expected=model.assess(old_case,sample(later))
            capacity=420000<=principal<=800000 and need<=800000
            if quantity>100:
                outcome='larger'
                check(expected['before_setup'] is None,'unknown larger lot')
            else:
                name='same' if quantity==100 else 'smaller'
                conversion='assumed' if None in (r0,r1) else 'bound'
                positive=expected['before_setup']>0
                outcome=name+'_'+conversion+('_covers' if positive else '_unproven') if capacity else name+'_outside'
                check(positive==(back>bound),'strict sign')
            test(subject['outcome']==outcome and subject['since_record']==898 and subject['since_request']==902,
                 'synthetic model match','economic')
            signs[outcome]+=1
    return dict(signs)

def selection():
    test(operator.PERIODS==[tuple(t) for t in proof.WINDOWS],'UTC start, durations and final end')
    t=A+60.25
    anchor=view(raw(t))
    def later(seconds=900,**kw): return view(raw(t+seconds,cycle=2,**kw))
    def run(follow,window=(900,1800)): return q.compare([anchor,*follow],anchor,*window)
    for limit in [(900,1800),(2700,3300)]:
        lo,hi=limit
        for value,result in [(lo-.001,False),(lo,True),(lo+.001,True),(hi-.001,True),(hi,True),(hi+.001,False)]:
            actual=run([later(value)],limit)
            test(actual['outcome']==('same_bound_unproven' if result else 'absent'),f'inclusive record boundary {value}')
    first=later()
    good=later(901,back=700000)
    for label,v,code in [('missing',dict(first,lot=None),'later_quote'),('unclean',dict(first,clean=False),'later_history'),
                         ('cycle reversal',dict(first,cycle=1),'cycle'),('incompatible scale',later(scale=9),'scale_mismatch'),
                         ('nonpositive',first,'same_bound_unproven'),('excess quantity',later(units=110),'larger')]:
        test(run([v,good])['outcome']==code,'do not prefer later gain after '+label)
    test(run([first,first,good])['outcome']=='later_tie','ambiguous earliest time')
    test(run([anchor,first])['outcome']=='anchor_tie','ambiguous anchor')
    test(run([later(scale=None)])['outcome']=='same_bound_unproven','unspecified scale')
    v=raw(t+900,cycle=2)
    del v['evidence']['mint_decimals']
    test(run([view(v)])['outcome']=='same_bound_unproven','omitted scale')
    test(run([later(back=626200)])['outcome']=='same_bound_unproven','exact tie retained without positive claim')
    test(run([later(900,lag=60,reverse_lag=60)])['since_record']==840,'earliest permitted request')
    test(run([later(900.99,lag=4,reverse_lag=2)])['since_request']==902,'elapsed floor after selection')
    for decimal in [True,False,1.5,-1,256]:
        test(q.read_view(raw(t,scale=decimal))[0]=='scale','bad denomination '+repr(decimal))
    for decimal in [0,255,None]:
        test(q.read_view(raw(t,scale=decimal))[0]=='usable','usable denomination '+repr(decimal))
    for age,sale,expected in [(60,48,'usable'),(60.001,49,'age'),(1,-1,'age'),(12.1,0,'age'),(2,3,'age')]:
        test(q.read_view(raw(t,lag=age,reverse_lag=sale))[0]==expected,f'buy and sale age {age}/{sale}')
    for name,value,expected in [('quote_usdc_price',.994,'number'),('impact_pct',1.0001,'impact'),
           ('entry_quote_raw',100,'amount'),('return_quote_raw',False,'units'),('tokens_quote_raw',2**64,'units'),
           ('quote_pool','other','binding'),('quote_mint_in_scope','other','binding'),('dex_id','raydium','binding')]:
        v=raw(t)
        v['evidence'][name]=value
        test(q.read_view(v)[0]==expected,'bad quote '+name)
    v=raw(t)
    del v['evidence']['quote_usdc_price']
    test(q.read_view(v)[0]=='invalid','absent rate different from explicit null')
    for field,obj in [('amount',.6199999),('gas_usd',.10000001)]:
        v=raw(t);v['plan'][field]=obj
        test(q.read_view(v)[1] is None,'invalid '+field)
    v=raw(t)
    v['evidence']['return_quote_raw']+=1
    rejected(lambda: parser.parse(v),'changed token evidence')
    v=raw(t,yes=SEVEN,approval=True)
    rejected(lambda: parser.parse(v),'invalid approval pattern')
    v=raw(t)
    del v['votes'][-1]
    rejected(lambda: parser.parse(v),'missing vote')
    # All dates below are artificial. No data reader is called.
    observations=[raw(A-20,cycle=1),raw(t,cycle=2,yes={'MACRO_CHIEF'}),raw(t+25,cycle=3,yes=SEVEN,full=False),
          raw(t+40,cycle=4,approval=True,full=False),raw(t+45,cycle=5,approval=True),
          raw(t+900,cycle=6,full=False),raw(t+950,cycle=7,back=700000),raw(t+2700,cycle=8,units=80,back=700000),
          raw(A+3599.999,cycle=10,pool='B',approval=True),raw(A+3600,cycle=11,pool='C',approval=True),
          raw(B-300.001,cycle=12,pool='B',units=101),raw(B,cycle=15,pool='F',approval=True)]
    items=load(observations)
    visits,_=q.prepare(parser,items,Counter(),A,B)
    main=next(rows for pool,rows in visits.items() if pool[0]=='fictionA')
    for group,cycle in [('approved',4),('risk',3),('quoted',2)]:
        test(q.choices(parser,main,group,A)['cycle']==cycle,'first distinct '+group)
    result=operator.compare(parser,list(reversed(items)),Counter(),A,B)
    proof.validate(result)
    scan,groups=result['scan'],result['groups']
    test(scan['pools']==3 and scan['rows']==10 and scan['history']==10,'roster and history incl lookback')
    test(scan['first_approved']==3 and groups['approved']['anchors']==2,'first-hour cut and approval denominator')
    test(groups['approved']['profiles'].get('missing')==1 and groups['approved']['proposed']=={'range':2,'within_62':2},
         'proposed independent of usable quote')
    test(groups['approved']['checks']['quarter']['counts']=={'anchor_quote':1,'absent':1},'no anchor replacement')
    test(groups['quoted']['checks']['quarter']['counts']=={'later_quote':1,'absent':1},'no later replacement')
    test(groups['quoted']['checks']['late']['counts']=={'smaller_bound_covers':1,'larger':1},'late quantities and open-right period')
    test(operator.compare(parser,items,Counter(),A,B)==result,'input order invariant')
    spoof=copy.deepcopy(items)
    spoof[1]['digest']='0'*64
    corrupt=operator.compare(parser,spoof,Counter(),A,B)
    test(corrupt['groups']['quoted']['checks']['quarter']['counts'].get('anchor_history')==1,'changed market history')
    dupe=load([raw(A-10,1),raw(t,1,approval=True)])
    data=operator.compare(parser,dupe,Counter(),A,B)
    test(data['scan']['rows']==0 and data['scan']['excluded']=={'duplicate':2},'lookback collision excluded both')
    empty=operator.compare(parser,[],Counter(),A,B)
    proof.validate(empty)
    test(empty['scan']['period_gap']==7200,'empty window retained')
    return result,empty


def mutations(result):
    source='groups.quoted.checks.late.'
    cases=[
        ('scan.rows',True),('scan.approved',2),('scan.history',2),
        ('scan.excluded',{'duplicate':1}),('scan.period_gap',27),
        ('scan.grades',{'usable':3,'no_full_quote':7}),
        ('scan.grades',{'usable':7,'unknown':3}),('scan.raw',[]),
        ('groups.approved.proposed',{'range':2,'within_72':2}),
        ('groups.approved.profiles',{'range':2,'within_62':2}),
        ('groups.approved.negative',{'RUG_GUARD':1}),
        ('groups.risk.negative',{'MACRO_CHIEF':1}),
        ('groups.risk.history',1),('groups.quoted.approved',0.9),
        ('groups.quoted.checks.quarter.counts',{'anchor_tie':1,'absent':1}),
        (source+'attempts',1),(source+'counts',{'unknown':2}),
        (source+'counts',{'same_bound_covers':3,'larger':-1}),
        (source+'since_record.minimum',2300),(source+'since_record.seconds',5997),
        (source+'since_record.count',1),(source+'since_request.maximum',3400),
        (source+'since_request',dict(count=2,minimum=2697,maximum=3302,seconds=5999))]
    for i,(field,value) in enumerate(cases,1):
        candidate=copy.deepcopy(result)
        *prefix,last=field.split('.')
        p=candidate
        for k in prefix: p=p[k]
        p[last]=value
        rejected(lambda:proof.validate(candidate),f'count alteration {i} {field}')
    rejected(lambda:proof.decode(b'{"index":0,"index":0}\n'),'repeated field')
    rejected(lambda:proof.decode(b'{"index": 0}\n'),'noncanonical spacing')

def slices():
    # Different pools may have the same clock time. Within-pool ties are not replaceable.
    items=[]
    for i,amount in enumerate([419999,420000,420001,620000,793800,800000,800001]):
        pool=str(i)
        items.extend([raw(A+20,i*4+1,pool=pool,amount=amount,approval=True),
                      raw(A+1000,i*4+2,pool=pool,units=99,back=900000,scale=5 if i==2 else 6),
                      raw(A+3000,i*4+3,pool=pool,units=100,back=900000,rate=None)])
    result=operator.compare(parser,load(items),Counter(),A,B)
    proof.validate(result)
    g=result['groups']['approved']
    test(g['proposed']==g['profiles']=={'small':1,'large':1,'range':5,'within_42':1,'within_62':1,
                                        'within_other':2,'within_80':1},'cent bins and irregular sizes')
    test(g['checks']['quarter']['counts']=={'smaller_outside':3,'smaller_bound_covers':3,'scale_mismatch':1},
         'incompatible explicit denominations excluded')
    test(g['checks']['late']['counts']=={'same_outside':3,'same_assumed_covers':4},'parity separated for same size')
    return result

def emitted(entries):
    copied=[copy.deepcopy(t) for t in entries]
    if copied:
        gaps=[x['scan'].pop('period_gap') for x in copied]
        combined=operator.merge(copied)
        combined['scan']['max_period_gap']=max(gaps)
        return combined

def synthetic(result,empty,other):
    # These are isolated files produced here. No existing Design/Pair/Total file is used.
    source=dict(parser=operator.day.ORIGINAL,validation=operator.day.CLASS,clock=operator.PERIODS,
                inputs={n:proof.sha(proof.DIR/n) for n in ('Plan.md','record.py','test.py','quantities.py')},
                guard=proof.sha(BASE/'day/collect.py'))
    design=dict(at=A-60,design=source)
    def save(path,body):
        data=enc(body)+b'\n'
        path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()
    def check_group(root,series):
        pin=save(root/'Design.json',design)
        periods=len(series)
        name=f'Total-{periods}.json'
        ids=[]
        missing=[]
        entries=[]
        for i,value in enumerate(series):
            if value is None:
                missing.append(i)
                ids.append('missing')
                continue
            head,tail=proof.WINDOWS[i]
            item=dict(pin=pin,index=i,start=head,end=tail,outcome=value)
            h=save(root/f'Pair-{i}.json', item)
            ids.append(h)
            test(proof.verify(root,pin,f'Pair-{i}.json',h)==value,f'window {i} of {periods}','aggregates')
            entries.append(value)
        total=dict(periods=periods,pin=pin,ids=ids,missing=missing,recorded=len(entries),available=emitted(entries))
        digest=save(root/name,total)
        test(proof.verify(root,pin,name,digest)==total['available'],f'{len(entries)} of {periods} merged','aggregates')
        if not entries:
            for changed,label in [(design|dict(at=A),'design at start'),
                                  (design|dict(design=source|dict(inputs={})),'omitted code'),
                                  (design|dict(design=source|dict(clock=proof.WINDOWS[::-1])),'reversed clock')]:
                h=save(root/'Design.json',changed)
                rewritten=save(root/name,total|dict(pin=h))
                rejected(lambda:proof.verify(root,h,name,rewritten),label)
            return
        rejected(lambda:proof.verify(root,'0'*64,name,digest),'unknown design digest')
        rejected(lambda:proof.verify(root,pin,name,'0'*64),'unknown total digest')
        rejected(lambda:proof.verify(root,pin,'Pair-01.json',digest),'unauthorized file label')
        def alter(body,label):
            digest=save(root/name,body)
            rejected(lambda:proof.verify(root,pin,name,digest),label)
        alter(total|dict(recorded=True),'boolean recorded')
        alter(total|dict(available=emitted(entries[:-1])),'forged subtotal')
        alter(total|dict(missing=None),'missing list absent')
        alter(total|dict(ids=[*ids[1:],ids[0]]),'window sequence shifted')
        alter(total|dict(ids=['0'*64,*ids[1:]]),'changed source digest')
        alter(total|dict(ids=['missing',*ids[1:]]),'present interval relabeled missing')
        broken=save(root/f'Pair-{i}.json',item|dict(end=tail+1))
        rejected(lambda:proof.verify(root,pin,f'Pair-{i}.json',broken),'incorrect end')
        broken=save(root/f'Pair-{i}.json',item|dict(pin='0'*64))
        rejected(lambda:proof.verify(root,pin,f'Pair-{i}.json',broken),'foreign design')
        broken=save(root/f'Pair-{i}.json',item|dict(index=0))
        rejected(lambda:proof.verify(root,pin,f'Pair-{i}.json',broken),'incorrect sequence index')
    for series in [[None]*5,[result,None,other,None,empty],[other,empty,result,empty,other]*2]:
        with TemporaryDirectory(dir=HOME,prefix='synthetic-') as tmp:
            check_group(Path(tmp),series)
    return source


def calendar():
    # Distinct examples at the final possible first-hour entry in every planned period.
    # A better second quote is intentionally present in each interval.
    rows=[]
    for i,(start,end) in enumerate(proof.WINDOWS):
        at=start+3599.875
        args,expected=[
            ({'units':125},'larger'),({'units':99,'back':626201},'smaller_bound_covers'),
            ({'full':False},'later_quote'),({'scale':9},'scale_mismatch'),
            ({'rate':None,'back':626200},'same_assumed_unproven'),
            ({'units':80,'back':626200},'smaller_bound_unproven'),
            ({'units':100,'back':626201},'same_bound_covers'),
            ({'units':100,'back':626199},'same_bound_unproven'),
            ({'units':90,'rate':None,'back':626205},'smaller_assumed_covers'),
            ({'units':100,'rate':None,'back':626205},'same_assumed_covers')][i]
        samples=load([raw(at,cycle=1,approval=True),raw(at+900,cycle=2,**args),
                      raw(at+901,cycle=3,back=950000),raw(at+2700,cycle=4,**args),
                      raw(at+2701,cycle=5,back=950000),raw(start+3600,cycle=6,pool='B',approval=True),
                      raw(end,cycle=7,pool='C',approval=True)])
        result=operator.compare(parser,samples[::-1],Counter(),start,end)
        proof.validate(result)
        group=result['groups']['approved']
        test(group['anchors']==1 and result['scan']['rows']==6 and
             all(step['counts']=={expected:1} for step in group['checks'].values()),
             f'period {i} both first observations {expected}','full_calendar')
        rows.append(result)
    test(proof.combine(rows)==emitted(rows),'ten independently generated windows','full_calendar')

def stress():
    """Exercise the checker against valid aggregates from overlapping and inconsistent histories."""
    rng=random.Random(6285)
    classes=Counter()
    batches=[]
    for trial in range(125):
        points=[]
        for i in range(1,51):
            t=A+rng.choice([0,100,100,200,250,1050,2000,2100,2750,3500,3912,4521,5518,6999])
            approved=rng.random()<.17
            yes=NAMES if approved else set(rng.sample(sorted(NAMES),rng.randrange(13)))
            points.append(raw(t,i,yes,approved,amount=rng.choice([410000,420001,620000,800000,800001]),
                    units=rng.randrange(2,6),back=rng.randrange(10000,1100000),full=rng.random()<.75,
                    scale=rng.choice([None,0,6]),pool=str(rng.randrange(4))))
        if trial%2:
            for i,row in enumerate(sorted(points,key=lambda t:t['at']),1):
                row['cycle']=i
        decoded=load(points)
        for point in decoded:
            if rng.random()<.1: point['digest']='0'*64
        result=operator.compare(parser,decoded,Counter(),A,B)
        proof.validate(result)
        batches.append(result)
        for group in result['groups'].values():
            for c in group['checks'].values():
                classes.update(c['counts'])
    test(len(batches)==125 and all(proof.combine(batches[i:i+5])==emitted(batches[i:i+5]) for i in range(0,125,5)),
         '125 synthetic batches, 25 recomputed five-way totals','stress')
    return dict(synthetic_batches=len(batches),synthetic_rows=len(batches)*50,categories=dict(classes))

def run():
    check(sys.version_info[:2]==(3,12),'Python 3.12 required')
    check(proof.sha(HOME/'Proof.json')=='8aaf7608217a000cf6361f88ad6dbfda9102e1f45a88acb9244c30f092428c02','prior evidence')
    check(proof.sha(HOME/'model.py')=='413e1749515a378ed954409e231ed0a3ea060a977339710b01f79a32bd342f8f','prior model')
    counts.clear()
    subjects.clear()
    cases=economics()
    trial,empty=selection()
    mutations(trial)
    calendar()
    mixed=stress()
    source=synthetic(trial,empty,slices())
    return dict(synthetic_only=True,observations_of_actual_releases=0,permission_to_trade=False,
                code={n:proof.sha(HOME/n) for n in ('preseal.py','verify_aggregate.py','model.py','Proof.json')},
                static_sources=source,counts=dict(counts),outcomes=cases,checks=subjects,mixed=mixed)

if __name__=='__main__':
    check(sys.argv[1:] in (['record'],['verify'],['check']),'use record, verify, or check')
    data=run()
    packet=(json.dumps(data,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
    path=HOME/'Preseal.json'
    if sys.argv[1]=='record':
        with path.open('xb') as f:
            f.write(packet)
    if sys.argv[1]!='check':
        check(path.read_bytes()==packet,'receipt differs')
    print('Checks',data['counts'],'SHA-256',hashlib.sha256(packet).hexdigest())

