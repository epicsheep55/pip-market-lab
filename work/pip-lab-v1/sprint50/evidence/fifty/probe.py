"""PIP-622. Synthetic, memory-only independent checks of the receipt handoff."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as Box
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
SPRINT = HERE.parents[1]
OP = SPRINT / 'operator/fifty'
START = 1_800_000_000_000
END = START + 30_000
MS = 1_000_000


def sha(data):
    return sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False)+'\n').encode()


class Memory:
    def __init__(self):
        self.files = {}
        self.parent=self

    def __truediv__(self, name):
        return Box(name=name, read_bytes=lambda:self.files[name],exists=lambda:name in self.files)

    def store(self, path, obj):
        assert path.name not in self.files
        self.files[path.name]=encode(obj)
        return sha(self.files[path.name])


class Clock:
    def __init__(self, after, lag):
        self.now=END*MS
        self.after=after
        self.lag=lag
        self.drift=0

    def sample(self):
        return (self.now,self.now-START*MS+self.drift)

    def time_ns(self):
        return self.now

    def digest(self,path):
        if path.name==self.after:
            self.now+=self.lag
        return sha(path.read_bytes())


def trial(mod,chrono,native,case):
    folder=Memory()
    delay={'last_digest':6*MS,'after_exact':5*MS+1,'at_boundary':5*MS}.get(case,0)
    clock=Clock('Reviewed.json',delay)
    if case in ('skew','boundary_skew'):
        clock.drift=5*MS+int(case=='skew')
    if case=='late_stop':
        folder.files['STOP']=b'synthetic'
    review=mod['final_review']
    review.__globals__['time']=clock
    v=dict(chronology=chrono, exercise_timing=native, obj=encode,
           exact_clock=clock.sample,disarmed=lambda:True,store=folder.store,sha=clock.digest)
    slots=3
    health=dict(state='partial' if case=='partial' else 'selected',ranked=slots,slots='1,2,3',
                invalid=0,selected=3,expired=0)
    if case=='rank_gap':
        health['ranked']=4
    s=Box(open_disarmed=True,halt=None,info=[dict(position=1,health=health)],binding=[],
          source_rows=[(2*i+1,2*i+2) for i in range(slots)])
    rows=[]
    for i in range(slots):
        at=START+1000+i
        source=at-1
        migrate=END-90_000+5 if i==1 else at-1
        if i==1:
            if case=='expired':migrate=END-90_001
            if case=='future_scan':migrate=at+1
            if case=='old_scan':migrate=at-90_001
            if case=='old_market':source=END-90_001
            if case=='missing':source=None
        affirmative=i!=0
        votes=[dict(agent=k,vote='YES' if affirmative else 'NO') for k in ('MIGRATION','RUG_GUARD','MACRO_CHIEF')]
        token=Box(observed_at=None if source is None else source/1000,migration_at=migrate/1000)
        s.binding.append(dict(at=(at*MS,(at-START)*MS),token=token,slot=i+1,
                              decision=Box(vetoes=[] if affirmative else ['MACRO_CHIEF','RUG_GUARD'])))
        rows.append(dict(i=i,cycle=1,asset=2*i+1,pool=2*i+2,at_ms=at,market_ms=source,migration_ms=migrate,
                         dex='pumpswap',confirmed=True,source=True,same_mint=True,same_pool=True,
                         covered=True,votes=votes,veto=not affirmative))
    if case=='reordered':rows[0],rows[1]=rows[1],rows[0]
    if case=='duplicate_identity':rows[2]['pool']=rows[0]['asset']
    if case=='omitted':rows.pop(0)
    if case=='future_same_ms':s.binding[1]['token'].observed_at=(START+1001)/1000+0.0005
    try:
        answer,pin=review(v,s,rows,folder,START*1000,END*1000,clock.sample(),'synthetic')
    except ValueError:
        return 'held'
    assert answer['kind']=='synthetic'
    if answer['expired']:
        assert answer['first']==1 and answer['accepted_index'] is None
        return 'expired_first'
    return answer['accepted_index']


def evaluate(src):
    mod=runpy.run_path(str(src))
    checker=SPRINT/'market/fifty/independent.py'
    chrono=Box(**runpy.run_path(str(checker)))
    native=runpy.run_path(str(SPRINT.parent/'progress50/evidence/round29/discovery.py'))['exercise']
    expected={'ordinary':1,'expired':'expired_first','old_market':'expired_first',
              'missing':2,'future_scan':2,'old_scan':2,'partial':'held','rank_gap':'held',
              'omitted':'held','reordered':'held','duplicate_identity':'held','future_same_ms':'held',
              'last_digest':'held','after_exact':'held','at_boundary':1,
              'skew':'held','boundary_skew':1,'late_stop':'held'}
    got={case:trial(mod,chrono,native,case) for case in expected}
    return dict(receipt=sha(src.read_bytes()),chronology=sha(checker.read_bytes()),
                cases=len(got),mismatches=[k for k in got if got[k]!=expected[k]],actual=got)


def handoff(src):
    """Only synthetic refusals. Stub out ballots to isolate the provenance boundary."""
    chain=runpy.run_path(str(src))['chain']

    def one(change):
        store=Memory()
        lo=START*1000
        f=Box(stop=False,position=1,folder=store,start_us=lo,until_us=END*1000,
              enrolled_slots=(),requests=[],cuts=[])
        health=dict(state='selected',position=1,ranked=3,slots='1,2,3',selected=3,expired=0,invalid=0)
        s=Box(f=f,open_disarmed=True,halt=None,source_rows=[],binding=[],details=[],names={},
              diagnostics=[],info=[dict(position=1,health=health)])
        rec=dict(position=1,rows=[],assigned_slots=[],screen_us=lo,screen_ns=0,
                 enrolled_us=lo+1000,enrolled_ns=MS,review_us=lo+2000,review_ns=2*MS,
                 batch_publish=[(START+20)*MS,20*MS])
        prior=store.store(store/'Research.json',dict(synthetic=True))
        cut=dict(original=[],previous=prior,position=1,assigned_slots=[],screen_us=lo,
                 enrolled_us=lo+1000,screen_ns=0,enrolled_ns=MS)
        check=dict(amount=500000,yes=0,migration=False,rug=False,macro=False)
        roles=['MIGRATION','RUG_GUARD','MACRO_CHIEF']+['ROLE_'+k for k in 'ABCDEFGHI']
        v=dict(disarmed=lambda:True,sha=lambda p:sha(p.read_bytes()),REFERENCE={},
               checks=Box(mint_address=lambda x:x.startswith('fake')),
               ballot_reader=Box(validate=lambda *args:check),make_plan=lambda *args:'fixture',
               migration=Box(_SOURCE='fiction'))
        for i in range(3):
            slot=i+1
            a,p='fake_asset_'+str(i),'fake_pool_'+str(i)
            s.source_rows.append((a,p))
            s.names.update({a:2*i+1,p:2*i+2})
            t=(START+2)/1000
            c=Box(mint=a,pair=p,observed_at=t,price=1.,source='live',dex_id='pumpswap',migration_verified=False,
                  migration_at=None,migration_source='',migration_mint='',migration_pool='',
                  quote_full=False,quote_at=None,exit_quote_at=None)
            decision=Box(binding=(c,'fixture'),approved=False,faults=[],yes=0,
                         votes=[dict(agent=k,vote='NO',reason='synthetic refusal',confidence=50) for k in roles],
                         vetoes=['RUG_GUARD','MACRO_CHIEF'])
            at=START+3+i*2
            s.binding.append(dict(slot=slot,previous=Box(mint=a,pair=p,observed_at=t,price=1.,dex_id='pumpswap',source='live'),
                                 token=c,plan='fixture',decision=decision,review=check,admission='refused',
                                 at=((at)*MS,(at-START)*MS),done=((at+1)*MS,(at+1-START)*MS)))
            rec['rows'].append(dict(slot=slot,coin=2*i+1,pool=2*i+2,amount=500000,started=False))
            cut['original'].append(dict(original=dict(rec['rows'][-1]),inputs=dict(reason='refused')))
            s.details.append(dict(slot=slot,dispatches=0,fresh_all=False))
            s.diagnostics.append(dict(slot=slot,target_10=500000,target_8=400000,reason='refused',
                                      yes=0,votes={r:False for r in roles},flags={}))
        s.cut_cache=cut['original']
        f.cuts.append(dict(position=1,digest=store.store(store/'Cut01.json',cut)))
        if change=='short_source':s.source_rows.pop()
        if change=='swapped_source':s.source_rows.reverse()
        if change=='swapped_binding':s.binding.reverse()
        if change=='swapped_trace':rec['rows'].reverse()
        if change=='incomplete_slots':health['slots']='1,3'
        if change=='changed_rank':health['ranked']=2
        if change=='unknown_origin':health['state']='unknown'
        if change=='corrupt_cut':store.files['Cut01.json']+=b' '
        if change=='missing_vote':s.binding[0]['decision'].votes.pop()
        if change=='selected_count':health['selected']=2
        if change=='expired_feed':health['expired']=1
        if change=='changed_market_time':s.binding[0]['previous'].observed_at-=100
        if change=='changed_market_price':s.binding[0]['previous'].price+=1
        try:
            projection,proofs=chain(v,s,rec)
        except ValueError:
            return 'held'
        assert len(projection)==len(proofs)==3 and not any(p['approved'] for p in proofs)
        return 'diagnostic_only'
    cases=('ordinary','short_source','swapped_source','swapped_binding','swapped_trace','incomplete_slots',
           'changed_rank','unknown_origin','corrupt_cut','missing_vote','selected_count','expired_feed','changed_market_time',
           'changed_market_price')
    result={k:one(k) for k in cases}
    return dict(cases=len(cases),actual=result,mismatches=[k for k,x in result.items()
               if x!=('diagnostic_only' if k=='ordinary' else 'held')])


if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    pinned={
        OP/'Plan.md':'c68af28787bb04e7dbba69e9bebdb12e16c200cb4b2e6b3124ce37a79aa8192f',
        OP/'receipt.py':'0397eaca2f3143a3310b2d9587e3fe5d5a4665a82991db4b468648a45508748e',
        OP/'scanner.py':'9fa369d53a457a46949a7984e93fc125725266f01e050b3af2aa97de05cfe784',
        HERE/'receipt-c5561ff0.txt':'c5561ff01ed58f41070313953d513bec55bcad444d5b5f0cc8fc58ef77c1aaa8',
        HERE/'receipt-65f80244.txt':'65f8024493d1374697260cecf299d5ae8173ad8576156995d89eed0ef4c880fe',
        SPRINT/'market/fifty/independent.py':'feec2dfc10a17d68eb0eabf208066f871c1503d0d6748fcc670690d0ee3d94b0',
        SPRINT.parent/'progress50/evidence/round29/discovery.py':'6aa03c9515c6da5c14274839a19399369657e429110c1f67f81244387e519f22',
        SPRINT.parent/'live33/fixed/opportunity/discovery/discover.py':'97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c'
    }
    for name,pin in pinned.items():
        assert sha(name.read_bytes())==pin, f'Review new input separately: {name.name}'
    bad=evaluate(HERE/'receipt-c5561ff0.txt')
    new=evaluate(OP/'receipt.py')
    before=handoff(HERE/'receipt-65f80244.txt')
    current=handoff(OP/'receipt.py')
    assert bad['mismatches']==['last_digest','after_exact','skew','late_stop']
    assert before['mismatches']==['selected_count','expired_feed','changed_market_time','changed_market_price']
    assert not new['mismatches'] and not current['mismatches']
    print(json.dumps(dict(inputs={x.name:h for x,h in pinned.items()},probe=sha(Path(__file__).read_bytes()),
        original=bad,current=new,handoff_prior=before,handoff_current=current,
        synthetic_only=True,external_requests=0,orders=0,earned_credit=0),indent=2))
