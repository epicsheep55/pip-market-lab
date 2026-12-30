"""Synthetic fixtures from scratch. No API tools or timing changes."""
from pathlib import Path
from fractions import Fraction as F
import copy,runpy,json
HERE=Path(__file__).resolve().parent
S=runpy.run_path(str(HERE/'score.py'))
R=S['R']
M=R['M']
t=R['SEC']
stamp=R['stamp']
def make(k):
    base=R['SLOTS'][k]
    first=k[1]=='1'
    row={'t':stamp(base+3*t),'ap':100,'bp':99.99 if first else 101.0,
         'bs':5,'as':10,'z':'C','ax':'V','bx':'V','c':['R']}
    if not first:row['ap']=101.01
    record=dict(slot=k,orders=0,research_only=True,open=True,feed='iex',currency='USD',symbols=M['symbols'],
                started=stamp(base),provider=stamp(base+t),checked=stamp(base+t),requested=stamp(base+2*t),
                seen=stamp(base+4*t),quote_page={'quotes':{s:copy.deepcopy(row)for s in (*R['FIXED'],'GOOG','MSFT')}},
                sizing=M['guard']['check']())
    if first:
        news=dict(id=1,created_at=stamp(base-t),updated_at=stamp(base-t),source='fiscal.ai',symbols=['GOOG'])
        record.update(news_seen=stamp(base+2*t),news_page={'news':[news],'more':False},news_start=R['SINCE'][k])
    record.update(R['derive'](record))
    return record
def pick(change):
    d=make('a1')
    change(d)
    return R['derive'](d)['selection']
def main():
    observations={k:make(k)for k in R['SLOTS']}
    x=observations['a1']
    assert x['selection']['news']=='GOOG' and x['selection']['control']=='AAPL'
    a=S['score'](observations)
    assert a['matched_news_pairs']==3 and a['groups']['fixed']['counts']=={'priced':12}
    assert a['groups']['fixed']['costs'][0]['net_of_all']=='0.120000000'
    assert a['rows'][0]['model'][1]['net']=='0.008995000'
    assert a['pairs'][0]['news_less_control_by_fee']==['0.000000000']*3
    assert S['usd'](F(1,2*10**9))=='0.000000000'and S['usd'](-F(3,2*10**9))=='-0.000000002'
    for op in [lambda d:d['news_page'].update(more=True),lambda d:d['news_page']['news'][0].update(source='unknown'),
               lambda d:d['news_page']['news'][0].update(symbols=['GOOG','AAPL']),
               lambda d:d['news_page']['news'][0].update(symbols=['GOOG','OFFPANEL']),
               lambda d:d['news_page']['news'][0].update(created_at='2026-12-30T18:14:59Z'),
               lambda d:d['news_page']['news'][0].update(updated_at='2026-12-30T18:30:02.000000001Z'),
               lambda d:d['news_page']['news'].clear(),lambda d:d['quote_page']['quotes']['GOOG'].update(c=['H']),
               lambda d:d['quote_page']['quotes']['GOOG'].update(t='2026-12-30T18:29:58.999999999Z')]:
        hold=pick(op)
        assert not hold['news'] and not hold['control']
    def revise(d):
        articles=d['news_page']['news']
        articles.append(dict(articles[0],symbols=['NVDA'],updated_at='2026-12-30T18:30:00Z'))
    assert pick(revise)['news']=='NVDA'and 'Alphabet' in pick(revise)['mentions_excluded']
    def split(d):
        articles=d['news_page']['news']
        articles.append(dict(articles[0],symbols=['NVDA']))
    assert pick(split)['reason']=='news incomplete'
    def remove_controls(d):
        d['quote_page']['quotes']={k:v for k,v in d['quote_page']['quotes'].items() if k in ('GOOG','GOOGL')}
    assert pick(remove_controls)['reason']=='no distinct untagged comparison'
    def late(d):
        d['quote_page']['quotes']['GOOG']['t']='2026-12-30T18:30:00Z'
        d['news_page']['news'][0]['updated_at']='2026-12-30T18:30:00.000000001Z'
    assert pick(late)['reason']=='no fresh price after publication'
    y=copy.deepcopy(observations)
    del y['a2']['quote_page']['quotes']['GOOG']
    y['a2'].update(R['derive'](y['a2']))
    z=S['score'](y)
    assert z['rows'][0]['status']=='unpriced exit'and z['rows'][0]['model'][1]['idle_before_sale']=='6.999500000'
    assert z['rows'][0]['model'][1]['ending']is None and z['matched_news_pairs']==2
    assert z['groups']['news']['costs'][1]['net_of_all']is None
    del y['a1']
    assert S['score'](y)['groups']['fixed']['counts']=={'no observation':4,'priced':8}
    assert S['score']({})['groups']['news']['costs'][0]['net_of_priced']is None
    return {'fixtures_only':True,'orders':0,'individual_ledger_rows':18,'incomplete_pages_held':True,
            'hidden_controls_held':True,'no_fabricated_exit':True,'revisions_checked':True}
if __name__=='__main__':print(json.dumps(main(),sort_keys=True,indent=2))
