"""Reuse the baseline's response corpus, adding only candidate Study.collect batch binding."""
import asyncio
import importlib.util
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('inbound',HERE/'inbound.py')
baseline=importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)
module=runpy.run_path(str(baseline.PROTO.with_name('candidate.py')),run_name='offline_candidate_only')
discover, checks, need=module['discover'], module['checks'], module['need']


async def selected(client,p,seen):
    f=client._transport
    assert isinstance(f,module['Fence']) and not f.batches
    quotes=discover._Run._quotes
    async def original_ids(owner,mints):
        # Bind request to the exact ordered public batch at the original call site.
        need(1<=len(mints)<=30 and all(checks.mint_address(m) for m in mints))
        f.batches.add('/tokens/v1/solana/'+','.join(mints))
        return await quotes(owner,mints)
    with patch.object(discover._Run,'_quotes',original_ids):
        candidates,health=await discover.discover(client,p,seen)
    assert not f.batches and f.counters['dex_quotes']==1
    return candidates,health


baseline.lab = dict(module,discover=SimpleNamespace(discover=selected))
if __name__=='__main__':
    with asyncio.Runner(loop_factory=baseline.LocalLoop) as runner:
        print(json.dumps(runner.run(baseline.run()),sort_keys=True))
