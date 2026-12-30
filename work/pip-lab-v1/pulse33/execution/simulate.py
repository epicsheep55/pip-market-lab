"""Two on-demand USD spot snapshots. Local, deterministic paper accounting only."""
from decimal import Decimal as D
from pathlib import Path
import json
import runpy

ROOT=Path(__file__).resolve().parent
V=runpy.run_path(str(ROOT/'evidence.py'))
EVALUATE=runpy.run_path(str(ROOT/'stop_gap'/'forward.py'))['evaluate']
MARKETS=V['MARKETS']
LIMITS='d2137a005417137d020564b5536ac48d2c1a8e07f8ab7738feb83eb556ae9b99'


def money(value):
    return format(value,'.2f')


def cover(first,second):
    left=V['checked'](first,'First')
    right=V['checked'](second,'Second')
    # No mixing snapshots taken in overlapping visits.
    if (any(e['issue'] is None for e in left.values()) and
            any(e['issue'] is None for e in right.values())):
        if second['started_ns']<=first['finished_ns']:
            right={m:{'issue':'visits_overlap'} for m in MARKETS}
    return left,right


def line(a,b,market,capital,bps):
    gap=V['compare'](a,b)
    options=dict(capital=capital,cap='2.66' if capital==8 else '13333.33',fee_bps=bps)
    result=EVALUATE(a.get('p'),b.get('p') if gap is None else None,
                    **options,**a.get('terms',{}))
    result['market']=market
    if a['issue']:
        result['reason']='entry_'+a['issue']
    elif gap and result['status']=='open':
        result['reason']='exit_'+gap
    result['evidence_issue']=gap
    # A standalone helper's cash figure refers to one position. Use each
    # debit and credit once in the joint account, never add separate balances.
    result.pop('cash')
    for field in ('capital','fee_bps','research_only','orders'):
        result.pop(field)
    result['displayed_bid_coverage']=None
    if gap is None and result['entry_cost'] is not None:
        result['displayed_bid_coverage']=D(b['p']['bid_size'])>=D(result['quantity'])
    return result


def account(left,right,capital,bps):
    rows=[line(left[m],right[m],m,capital,bps) for m in MARKETS]
    debits=sum((D(r['entry_cost'] or '0') for r in rows),D(0))
    credits=sum((D(r['exit_proceeds'] or '0') for r in rows),D(0))
    closed=[r for r in rows if r['status']=='closed']
    opened=[r for r in rows if r['status']=='open']
    assert 0<=debits<=capital
    assert all(r['pnl'] is None and r['exit_proceeds'] is None and
               D(r['residual'])==D(r['quantity'])>0 for r in opened)
    return dict(capital_usd=money(capital),fee_bps_each_side=bps,
                role='base' if bps==60 else 'cost_stress',
                paper_entries=len(closed)+len(opened),paper_sales=len(closed),
                unpriced_positions=len(opened),no_entries=sum(r['status']=='no_entry' for r in rows),
                cash_control_usd=money(capital),entry_debit_usd=money(debits),
                cash_before_sales_usd=money(capital-debits),exit_credit_usd=money(credits),
                remaining_cash_usd=money(capital-debits+credits),
                closed_only_pnl_usd=money(sum(D(r['pnl']) for r in closed)) if closed else None,
                portfolio_pnl_usd=None if opened else money(credits-debits),
                ending_value_usd=None if opened else money(capital-debits+credits),
                positions=rows)


def run(first,second):
    left,right=cover(first,second)
    sources=[]
    for market in MARKETS:
        a,b=left[market],right[market]
        reason=V['compare'](a,b)
        sources.append(dict(market=market,entry_issue=a['issue'],exit_issue=b['issue'],pair_issue=reason,
                            first_source_us=None if a['issue'] else a['source_ns']//1000,
                            second_source_us=None if b['issue'] else b['source_ns']//1000,
                            first_age_ns=a.get('age_ns'),second_age_ns=b.get('age_ns'),
                            source_gap_us=None if reason else (b['source_ns']-a['source_ns'])//1000,
                            receipt_gap_ns=None if reason else b['seen_ns']-a['seen_ns'],
                            earlier_ask=a.get('p',{}).get('ask'),
                            earlier_ask_size=a.get('p',{}).get('ask_size'),
                            later_bid=b.get('p',{}).get('bid'),
                            later_bid_size=b.get('p',{}).get('bid_size')))
    trials=[account(left,right,capital,bps) for capital in (8,40000) for bps in (60,120)]
    return dict(research_only=True,orders=0,live_authority=False,venue='Bitstamp',currency='USD',
                method='Grouped public spot book, earlier displayed ask then later displayed bid.',
                limits='Each scenario is separate. Displayed size can vanish. No account or execution evidence.',
                fee_basis='Illustrations only. The fee tier, actual eligibility, latency and fills are unknown.',
                timing='Distinct exchange snapshots in UTC. Only two bounded visits, no simultaneous basket.',
                first_usable=sum(not r['entry_issue'] for r in sources),
                later_usable=sum(not r['exit_issue'] for r in sources),
                matched_markets=sum(not r['pair_issue'] for r in sources),
                observations=sources,cases=trials)


def simulate():
    first=V['read']('FirstBook.json',V['FIRST'])
    done=V['decode']((ROOT/'End.json').read_bytes())
    second=V['read']('SecondBook.json',done['second_sha256']) if done['second_sha256'] else None
    return run(first,second)


if __name__=='__main__':
    print(json.dumps(simulate(),sort_keys=True,allow_nan=False,separators=(',',':')))
