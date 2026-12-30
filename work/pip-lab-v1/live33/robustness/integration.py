"""Insert a synthetic retry at _inspect's single full-report read, never around inspection."""
from contextlib import nullcontext
from email.utils import formatdate
from types import SimpleNamespace as NS
from critic import outages as mock
from recovery import Gate,retry
from reserve import begin


def one(ns,gate,first,second=None,latency=.25,*,age=0):
    # The same fake transport instance sees both calls; it asserts the exact same URL.
    calls=dict(tape=0,enrich=0,fetch=0)
    now=mock.Clock()
    ns['time']=now
    def tape(*args):
        calls['tape']+=1
        return nullcontext('same-tape')
    async def enrich(client,c,data,pair,pending):
        assert pending=='same-tape' and pair==mock.PAIR
        calls['enrich']+=1
        return c
    ns.update(prefetch_tape=tape,enrich=enrich)
    client=mock.Fake([first,second])
    owner=NS(client=client,cooldown={})
    candidate=mock.Candidate(observed_at=mock.BASE-age)
    cohort=begin(gate,(0,),{0:candidate.observed_at},now.time(),now.monotonic(),135.,watch_screen=True)

    async def read_report(url,max_age):
        assert max_age==600 and url==f'https://{mock.HOST}/v1/tokens/{mock.MINT}/report'
        now.elapsed+=4.
        result=await ns['_fetch'](owner,url,max_age)
        async def again():
            assert second is not None
            now.elapsed+=latency
            value,at,status=await ns['_fetch'](owner,url,max_age)
            # A staged integration would retain get_list('date') and get_list('age')
            # on the very same transport response, before returning a reduced triple.
            headers=getattr(second,'headers',{})
            return (value,at,status,*([headers[k]] if k in headers else [] for k in ('date','age')))
        return await retry(cohort,0,mock.MINT,result,again,
            cooldown=lambda:owner.cooldown.get(mock.HOST,0),wall_time=now.time,
            clock=now.monotonic,timeout_at=lambda _:nullcontext())
    owner._fetch=read_report
    try:
        c=mock.run_now(ns['_inspect'](owner,candidate))
    finally:
        cohort.finish()
    calls['fetch']=client.calls
    ballot=mock.run_now(ns['rug_guard'](NS(token=c,now=now.time())))
    assert calls['tape']==calls['enrich']==1 and client.calls in (1,2)
    return dict(calls=calls,audit=c.audit_at is not None,rug=ballot['vote'],
                stamped_age=None if c.audit_at is None else now.time()-c.audit_at,
                note=c.notes[0] if c.notes else '',blocked=gate.blocked)


def run():
    ns=mock.extract()
    timeout=type('ConnectTimeout',(ns['httpx'].HTTPError,),{})
    headers={'date':formatdate(mock.BASE+4,usegmt=True)}
    good=mock.Reply(data=mock.complete(),headers=headers)
    out={}
    for label,second,duration,expected,ballot in [
        ('recovery',good,.25,True,'YES'),
        ('deadline',good,1.,False,'NO'),
        ('same_mint_flagged',mock.Reply(data={**mock.complete(),'rugged':True},headers=headers),.25,True,'NO'),
        ('missing_headers',mock.Reply(data=mock.complete()),.25,False,'NO'),
        ('future',mock.Reply(data=mock.complete(),headers={'date':formatdate(mock.BASE+5,usegmt=True)}),.25,False,'NO'),
        ('old',mock.Reply(data=mock.complete(),headers={**headers,'age':'601'}),.25,False,'NO'),
        ('wrong_mint',mock.Reply(data={'mint':'other'},headers=headers),.25,False,'NO'),
        ('malformed',mock.Reply(data=b'{',headers=headers),.25,False,'NO'),
        ('duplicate',mock.Reply(data=b'{"mint":"Ftoken001","mint":"Ftoken001"}',headers=headers),.25,False,'NO'),
        ('throttled_again',mock.Reply(429,headers=headers),.25,False,'NO'),
        ('still_offline',timeout(),.25,False,'NO')]:
        row=one(ns,Gate(),timeout(),second,duration)
        assert row['calls']['fetch']==2 and row['audit']==expected and row['rug']==ballot,label
        out[label]=row
    for code in (403,418,429,451,500,503):
        row=one(ns,Gate(),mock.Reply(code))
        assert row['calls']['fetch']==1 and not row['audit'] and row['rug']=='NO',code
        out['first_'+str(code)]=row
    for name,bad in [('malformed',mock.Reply(data=b'{')),('stale',mock.Reply(data=mock.complete(),headers={'age':'601'}))]:
        row=one(ns,Gate(),bad)
        assert row['calls']['fetch']==1 and not row['audit'] and row['rug']=='NO',name
        out['first_'+name]=row
    # A recovered report does not bypass adverse evidence or re-enable another retry.
    for age,attempts in ((92.,2),(93.,1),(93.75,1),(107.25,1)):
        row=one(ns,Gate(),timeout(),good,age=age)
        assert row['calls']['fetch']==attempts and row['audit']==(attempts==2)
        out['quote_age_'+str(age)]=row
    g=Gate()
    rows=[one(ns,g,timeout(),timeout()),one(ns,g,timeout()),one(ns,g,good),one(ns,g,timeout(),good)]
    persistent=[x['calls']['fetch'] for x in rows]
    assert persistent==[2,1,1,2] and [x['audit'] for x in rows]==[False,False,True,True]
    return dict(outcomes=out,persistent_calls=persistent,market_credit=0)
