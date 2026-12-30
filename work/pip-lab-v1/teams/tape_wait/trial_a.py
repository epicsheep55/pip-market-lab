"""First timing hypothesis. A demonstrated loss is a rejection, never a deployment gate."""
from pathlib import Path
import runpy,sys

BASE=Path(__file__).resolve().parent
X=runpy.run_path(str(BASE/'harness.py'))
Tape=X['Tape']
OWNER,ALIAS=X['CREATOR'],X['ALIAS']


def cases():
    adverse=dict(owner=OWNER,size=3)
    entries={
        'fresh':dict(age=1),
        'exact_boundary':dict(age=120,issuer=0),
        'fractionally_old':dict(age=120,phase=.001),
        'stale_ten_then_sale':{},
        'stale_ten_then_buy':dict(events=[(.75,'buy')]),
        'nine_then_sale':dict(n=9),
        'sparse_at_timeout':dict(n=6,age=10,events=[]),
        'silent':dict(events=[]),
        'tail_at_limit':dict(events=[(2.7,'sell')]),
        'small_remaining':dict(elapsed=6.75,events=[(.5,'sell')]),
        'no_remaining':dict(elapsed=7),
        'issuer_timeout':dict(elapsed=5,issuer=2,events=[(1.75,'sell')],prior_warning=True),
        'expired_creator':dict(**adverse,age_first=300),
        'expired_fee_alias':dict(alias=True,owner=ALIAS,size=3,age_first=300),
        'expired_split':dict(owner=OWNER,size=1.25,past=[(OWNER,'Shrine',300,125)]),
        'expired_alias_split':dict(alias=True,owner=ALIAS,size=1.25,past=[(ALIAS,'Shrine',300,125)]),
        'other_provider_warning':dict(past=[(OWNER,'GeckoTerminal',300,250)]),
        'do_not_mix_providers':dict(owner=OWNER,size=1.25,past=[(OWNER,'GeckoTerminal',300,125)]),
        'do_not_mix_aliases':dict(alias=True,owner=ALIAS,size=1.25,past=[(OWNER,'Shrine',150,125)]),
        'expired_flag':dict(flag=300),
        'creator_evicted':dict(**adverse,n=300),
        'issuer_conflict':dict(**adverse,events=[(.15,'conflict'),(.75,'sell')]),
        'newer_incompatible_mark':dict(**adverse,age=120,phase=.25,initial_mark_age=2,
                                       events=[(.2,'reprice'),(.6,'sell')]),
        'switch_creator':dict(alias=True,events=[(.1,'owner_change'),(.5,'issuer_sale')]),
        'marks_aged':dict(**adverse,age_quote=119,events=[(1.25,'sell')]),
        'direct_ineligible':dict(direct=True),
        'ray_ineligible':dict(ray=True),
        'non_triggering_primary':dict(primary='ok'),
        'extra_after_zero':dict(events=[(.25,'buy'),(.75,'sell')]),
        'deadline_after_stage':dict(elapsed=6.5,events=[(.49,'sell')]),
        'freshness_after_issuer':dict(issuer=2,age_quote=118),
        'bulky_page':dict(**adverse,events=[(.25,'burst')]),
    }
    for event in ('task','rotate','epoch','cooldown','close','expired','lost_ack','jump'):
        entries[event]=dict(**adverse,events=[(.1,event),(.75,'sell')])
    for event in ('bad','outlier','failed','late_rate','rate_edge','mark_edge','late_mark','no_mark',
                  'trade_only','bad_usd','issuer_sale','alias_sale'):
        entries[event]=dict(alias=True,events=[(.75,event)])
    return entries


def result(case,branch):
    sec=Tape(case,branch)
    c=sec.evaluate()
    result=sec.metrics(c)
    result['sale_when_tape_scored']=c.sale_at is not None and bool(c.seller_wallets)
    result['initial_rows_unchanged']=sec.i.initial is not None and all(
        row in sec.i.initial for row in sec.before)
    return result


def run():
    paired={key:{b:result(v,b) for b in ('base','A')} for key,v in cases().items()}
    def get(k,b='A'):return paired[k][b]
    for name in ('fresh','exact_boundary','nine_then_sale','sparse_at_timeout',
                 'direct_ineligible','ray_ineligible','non_triggering_primary','no_remaining'):
        assert get(name)==get(name,'base'),name
    for name in ('stale_ten_then_sale','fractionally_old','rate_edge','mark_edge','deadline_after_stage'):
        assert get(name)['sale'] and not get(name,'base')['sale'],name
    for name in ('stale_ten_then_buy','extra_after_zero','bad','failed','outlier','late_rate',
                 'late_mark','no_mark','trade_only','bad_usd','issuer_sale','alias_sale',
                 'task','rotate','epoch','cooldown','close','lost_ack','expired','marks_aged','jump'):
        assert not get(name)['sale'],name
    assert get('stale_ten_then_buy')['returned_at']==.75 and get('extra_after_zero')['returned_at']==.25
    assert get('marks_aged')['stale_quote']
    for k in ('do_not_mix_providers','do_not_mix_aliases'):
        assert not any(d['issuer_warning'] for d in paired[k].values())
    for k in ('expired_creator','expired_fee_alias','expired_split','expired_alias_split','other_provider_warning',
              'issuer_conflict','newer_incompatible_mark','creator_evicted','bulky_page'):
        assert get(k,'base')['issuer_warning'] and not get(k)['issuer_warning'],k
    for k in ('expired_split','expired_alias_split','other_provider_warning'):
        assert get(k)['initial_rows_unchanged']
    assert get('issuer_timeout','base')['rug_warning'] and get('issuer_timeout')['issuer_timeout']
    assert get('issuer_timeout')['issuer_left']==1.75 and get('issuer_timeout','base')['issuer_left']==3.5
    assert get('switch_creator')['sale'] and not get('switch_creator')['same_owner']
    assert all(pair['base']['backup_start']==pair['A']['backup_start'] for pair in paired.values())
    for b in ('base','A'):
        try:Tape(dict(n=9,events=[(.1,'cancel')]),b).evaluate()
        except X['Cancelled']:pass
        else:raise AssertionError('stop swallowed')
    lost=[k for k,pair in paired.items() if any(pair['base'][f] and not pair['A'][f]
                                              for f in ('issuer_warning','rug_warning'))]
    budget=[k for k,pair in paired.items() if pair['base']['issuer_left']>pair['A']['issuer_left']]
    assert lost and budget
    return dict(disposition='REJECT A. Less creator time and lost warnings.',
                pairs=paired,lost_warning=lost,shorter_issuer_budget=budget,
                simulated_cancellation='propagated in both',inputs=X['PIN'],
                source_diff=X['sha'](X['patch']),fixture=X['sha']((BASE/'harness.py').read_bytes()),
                experiment=X['sha'](Path(__file__).read_bytes()))


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    outcome=run()
    X['save']('Rejected-A.diff',X['patch'],bool(sys.argv[1:]))
    X['save']('Rejected-A.json',X['canon'](outcome),bool(sys.argv[1:]))
    print('Pairs / warning losses / reduced issuer budget',
          len(outcome['pairs']),len(outcome['lost_warning']),len(outcome['shorter_issuer_budget']))
