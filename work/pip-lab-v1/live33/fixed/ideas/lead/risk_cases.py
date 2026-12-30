"""Real trial02 decisions on isolated artificial reference contexts."""
from pathlib import Path
from hashlib import sha256
import asyncio
import runpy
import sys

HERE=Path(__file__).resolve().parent
STAGE=HERE.parents[2]/'operator'/'trial02'
FIXTURE=HERE.parent/'residual'/'fixture.py'
assert sha256(FIXTURE.read_bytes()).hexdigest()=='1f1ab523849e819b2e9605a8528f1d7b76f53d602158481e7a6c97edecd73391'
fixture=runpy.run_path(str(FIXTURE))['fixture']
sys.path.insert(0,str(STAGE))
try:
    from agents.risk import rug_guard, macro_chief
    from agents.trade import position_sizer, sniper_exec, exit_manager
    from agents.market import tech_setup
    from core.models import APPROVALS, AGENTS, VETOES
finally:
    sys.path.pop(0)


async def votes(ctx,extended):
    support=await rug_guard(ctx),await macro_chief(ctx),await position_sizer(ctx)
    if extended:
        return support+(await sniper_exec(ctx),await exit_manager(ctx))
    return support


def evaluate(ctx,extended=False):
    if ctx.reference_only is not True:
        raise ValueError('Artificial reference contexts only')
    return asyncio.run(votes(ctx,extended))
