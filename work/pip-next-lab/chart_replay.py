"""Counterfactual routing only. The live vote is never reconstructed as an order."""
from audit import *
from core.pipeline import chart_blocks_entry,CHART_DEFERRED,Pipeline
from agents.market import entry_signal
from core.voting_engine import tally
from agents.strength import qualified
from unittest.mock import AsyncMock,patch
from data.entry_quotes import clear_quote
import asyncio

BOOK=dict(connected=True, armed=True, authorized=True, funded=True, pending=False,
          entry_strategy=MARKET, positions=[], mode='live', stale=[], halt_until=0)
async def recompute():
    rows,meta,saved=data()
    summary=Counter()
    bytime=[Counter(),Counter()]
    rolling=defaultdict(Counter)
    kept=[];omitted=[];windows=Counter()
    for r in rows:
        if r['roster']!=MARKET or r['reference_only']: continue
        t=r['at']; block=0 if t<datetime(2026,12,26,8,0,tzinfo=timezone.utc).timestamp() else 1
        c=Candidate(**r['evidence'])
        d=tally(r['votes'])
        assert not d.faults and not r['faults'] and d.yes==r['yes'] and list(d.vetoes)==r['vetoes']
        assert r['sniper_trigger']==entry_signal(c)[0]
        if r['approved']:
            assert qualified(d)
        # Only count explicit route outcomes. Do not infer the number of HTTP calls.
        if c.quote_status.startswith('Quote '):continue
        assert c.quote_status.startswith(('entry ','exit ','Impact ','Jupiter estimate','USDC price changed','verified'))
        blocked=chart_blocks_entry(c,BOOK)
        # The original start of the queue is unavailable. Some recent-sale
        # timestamps expired by the recorded vote. Exclude those rows from
        # the strictly reproduced deferral count, even if the chart failed.
        skip=blocked and not rug_issues(c,t) and recent_sale(c,t)
        votes={v['agent']:v['vote'] for v in r['votes']}
        for counts in (summary, bytime[block],rolling[r['cycle']]):
            counts['routes']+=1
            counts['chart_failed']+=int(blocked)
            counts['ambiguous_start']+=int(blocked and not skip)
            counts['defer']+=int(skip)
            counts['approved']+=int(r['approved'])
            counts['complete']+=int(c.quote_full is True)
            counts['omitted_complete']+=int(skip and c.quote_full is True)
        if skip:
            assert not r['approved'] and votes['SNIPER_EXEC']=='NO'
            assert not chart_blocks_entry(c,BOOK|{'positions':[{'mint':c.mint}]})
            assert not chart_blocks_entry(c,BOOK|{'entry_strategy':ORIGINAL})
            omitted.append(r['cycle'])
            with patch("core.pipeline.enrich_quotes",new_callable=AsyncMock) as fetch, patch("core.pipeline.time.time",return_value=t):
                outcome=await Pipeline._routes(None,object(),c,BOOK)
                fetch.assert_not_called()
                assert outcome==clear_quote(c,CHART_DEFERRED), outcome.quote_status
        if r['approved']:kept.append(r['cycle'])
    assert kept==[x['cycle']for x,_ in saved] and summary['defer']==len(omitted)
    for batch in rolling.values():
        windows['active']+=1
        windows['with_skip']+=batch['defer']>0
        windows['all_skipped']+=batch['defer']==batch['routes']
        windows['fewer_competitors_for_chart_ready']+=0<batch['defer']<batch['routes']
    return dict(total=summary,utc_split_0800=bytime,batches=windows,retained=kept,tape=meta['sha256'])
if __name__=='__main__':
    result=asyncio.run(recompute());print(result)
    file=root/'chart_replay.json'
    text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if file.is_file():assert text==file.read_text('utf8')
    else:
        with file.open('x',encoding='utf8',newline='\n')as out:out.write(text)
