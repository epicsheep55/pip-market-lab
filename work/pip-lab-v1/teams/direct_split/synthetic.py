"""Fixtures only. No decision files are opened by this program."""
import sys
from pathlib import Path
from copy import deepcopy
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as c
import logic as m

ASSETS={'d':'direct','w':'wrapped'}


def fake(reader,offset,cycle,token='a',den='d',place='pumpswap',support=(),approve=False,prior=()):
    at=m.INTERVALS[1][0]+offset
    votes=[dict(agent=k,vote='YES' if k in support else 'NO',reason='synthetic',confidence=1)
           for k in m.ROLES]
    e=dict(mint=token,pair='same',quote_mint=den,dex_id=place,token_program='test',
           symbol='S',price=1,source='live',observed_at=at,liquidity_usd=2,audit_at=at,
           top10_pct=1,largest_pct=1,mint_disabled=True,freeze_disabled=True,contract_safe=True,
           quote_full=True,quote_status='verified',quote_pool='same',quote_mint_in_scope=token,
           quote_at=at-60,exit_quote_at=at-48,entry_quote_raw=620000,tokens_quote_raw=1,
           return_quote_raw=1,impact_pct=1,quote_usdc_price=.995,mint_decimals=0)
    raw=dict(source='live',mode='live',reference_only=False,event='approval' if approve else 'skip',
             approved=approve,roster=reader.VERSION,cycle=cycle,at=at,faults=[],evidence=e,
             evidence_hash=reader.sha(reader.enc(e)),symbol='S',mint=token,price=1,votes=votes,
             yes=len(support),vetoes=[k for k in reader.VETOES if k not in support],market_at=at,
             plan=dict(amount=.62,gas_usd=.1),amount=.62)
    history=dict(previous=list(prior),current=reader.point(raw,at),verified=True,flagged=False)
    raw['market_hash']=reader.sha(reader.enc(dict(history=history,version=reader.VERSION)))
    return raw


def parse(reader,raw):
    q=reader.parse(raw)
    q['category']=m.category(q['pool'],ASSETS)
    q['bound']=m.bound(raw,q['category'])
    return q


def rejected(func):
    try:
        func()
    except ValueError:
        return
    raise ValueError('accepted mutation')


def test_binding(reader):
    lot=c.load_module(c.LAB/'quote_lots/quantities.py',c.QUOTES)
    price=c.load_module(c.LAB/'screen_size/prices.py','258c82f6d3990ba2ea7710b84f93680feef3b4a5e1f1f73ad4c6fcb13286f799')
    base=fake(reader,0,1)
    def compare(raw):
        raw['evidence_hash']=reader.sha(reader.enc(raw['evidence']))
        item=price.decorate(raw,lambda x:lot.item(reader.parse,x),ASSETS)
        answer=parse(reader,raw)['bound']
        assert answer==(item['quote_kind']=='bound')
        return answer
    assert compare(base)
    tests=[('quote_full',1),('quote_status','unknown'),('quote_pool','different'),
           ('quote_mint_in_scope','different'),('dex_id','unrelated'),('quote_mint','other'),
           ('quote_at',base['at']-61),('exit_quote_at',base['at']-47),('entry_quote_raw',620001),
           ('tokens_quote_raw',True),('return_quote_raw',2**64),('return_quote_raw',0),('impact_pct',1.0001),
           ('impact_pct',True),('quote_usdc_price',None),('quote_usdc_price',1.005001),
           ('quote_usdc_price',.994999),('mint_decimals',True),('mint_decimals',256)]
    for key,value in tests:
        raw=deepcopy(base)
        raw['evidence'][key]=value
        assert not compare(raw)
    for part,key,value in [('plan','amount',.620001),('plan','gas_usd',.10001),('plan','gas_usd',False),
                           ('','amount',0),('','amount',True)]:
        raw=deepcopy(base)
        (raw[part] if part else raw)[key]=value
        assert not compare(raw)
    upper=deepcopy(base)
    del upper['amount']
    upper['evidence'].update(quote_usdc_price=1.005,mint_decimals=255,tokens_quote_raw=2**64-1)
    assert compare(upper)
    return len(tests)+7


def fixtures(reader):
    old=parse(reader,fake(reader,-600,1))
    prior=parse(reader,fake(reader,-300,2))
    yes=set(m.ROLES)
    good=parse(reader,fake(reader,0,3,support=yes,approve=True,prior=[old['observed'],prior['observed']]))
    stale=parse(reader,fake(reader,1,4,support=m.MANDATORY))
    other=parse(reader,fake(reader,2,5,place='elsewhere',support=m.RISK|m.FLOW))
    wrapped=parse(reader,fake(reader,3,6,den='w',support=yes-{'MIGRATION','DEV_WATCHER'}))
    unknown=parse(reader,fake(reader,4,7,den='u',support={'MIGRATION'}))
    dup1=parse(reader,fake(reader,5,8,den='d'))
    dup2=parse(reader,fake(reader,6,8,den='w'))
    different=parse(reader,fake(reader,7,9,token='other'))
    different['market']=False
    return [dup1,old,different,good,other,stale,prior,wrapped,unknown,dup2]


def challenge(reader):
    examples=fixtures(reader)
    summary,groups,more=m.aggregate(examples,Counter(),1)
    fields=m.equal(summary,reader.aggregate(examples,Counter(),*m.INTERVALS[1]))
    assert summary['excluded']=={'duplicate':2,'other_roster':1}
    assert [groups[z]['reviews'] for z in m.LABELS]==[2,1,1,1]
    assert groups['direct']['clean']==1 and groups['direct']['bound']==2
    assert groups['direct']['approvals']==more['direct']['first_approved']==1
    assert groups['direct']['mandatory']==2 and groups['direct']['ten']==1
    assert groups['wrapped']['ten']==1 and groups['wrapped']['mandatory']==0
    assert groups['other_venue']['both_flow']==groups['other_venue']['both_risk']==1
    assert groups['other_venue']['bound']==groups['other_pump']['bound']==0
    assert more['direct']['repeats']==1 and groups['direct']['pools']==1
    assert summary['all']['three_prices']==summary['all']['times_present']==1
    for i in range(5):
        blank,s,e=m.aggregate([],Counter(),i)
        m.equal(blank,reader.aggregate([],Counter(),*m.INTERVALS[i]))
        assert all(x['best']==0 and len(x['yes'])==12 and sum(x['yes'].values())==0 for x in s.values())
    for delta,expected in [(3600,False),(3601,True)]:
        old=parse(reader,fake(reader,-delta,1))
        curr=parse(reader,fake(reader,0,2))
        diag=m.observe(curr,[old['observed']])
        m.equal(diag,reader.observe(curr,[old['observed']]))
        assert diag['history_consistent']==expected
    arrived=parse(reader,fake(reader,0,3))
    collision=parse(reader,fake(reader,0,4,prior=[arrived['observed']]))
    assert not m.observe(collision,[arrived['observed']])['history_consistent']
    for key,val in [('yes',11),('approved',True),('evidence_hash','invalid')]:
        raw=fake(reader,1,2)
        raw[key]=val
        rejected(lambda:reader.parse(raw))
    raw=fake(reader,1,2,support=set(m.ROLES)-{'DEV_WATCHER'},approve=True)
    rejected(lambda:reader.parse(raw))
    for key in ['best','clean','reviews','approvals','bound','migration','both_risk','both_flow','pools',
                'ten','mandatory']:
        changed=deepcopy(groups)
        changed['direct'][key]+=1
        rejected(lambda:m.equal(groups,changed))
    changed=deepcopy(groups)
    changed['direct']['yes']['DEV_WATCHER']=True
    rejected(lambda:m.equal(groups,changed))
    changed=deepcopy(groups)
    del changed['direct']['yes']['MIGRATION']
    rejected(lambda:m.equal(groups,changed))
    return dict(public_fields=fields,split_fields=m.equal(groups,groups),empty_windows=5,
                malformed_ballots=4,changed_outputs=13,history_edges=3,quote_checks=test_binding(reader),
                fixture_reviews=summary['all']['rows'],fixture_pools=summary['all']['pools'],
                duplicate_rows=summary['excluded']['duplicate'],tests='synthetic only')


if __name__=='__main__':
    c.initialize()
    pins=c.sources()
    result=challenge(c.load_reader())
    m.equal(pins,c.sources())
    print(c.store('Synthetic.json',dict(sources=pins,checks=result)))
    print(result)
