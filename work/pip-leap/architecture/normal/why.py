from common import *
from collections import Counter
sys.path.insert(0,str(HERE.parent/'wait_prices'))
import read_block as r
def recount():
    safe()
    x=r.connect()[0];ref=x.ref
    rows,issues,detail=x.main.sample(1798366440,1798388040)
    need(issues==dict(candidate_records=1556)and len(rows)==1556)
    counts=Counter()
    for z in rows:
        c=z.coin
        if 'RugCheck: oversized' not in c.notes:continue
        need(z.signals==frozenset({'MIGRATION'})and c.audit_at is None)
        a=detail[z.cycle,c.mint]
        counts['n']+=1
        counts['market_screen']+=ref.market(c,z.at)
        counts['entry_chart']+=ref.entry_signal(c)[0]==ref.ENTRY_READY
        counts['dex_depth']+=(c.liquidity_usd or 0)>=25000
        counts['priced']+=c.quote_full is True
        counts['skipped']+=a['MACRO_CHIEF']=='Quote skipped after a failed safety check'
        counts['missing_audit']+=a['RUG_GUARD'].startswith('missing/stale audit')
    safe()
    target=HERE/'sequence.json'
    if not target.exists():save(target,counts)
    need(raw(target)==dump(counts))
    print(sha(raw(target)),counts)
if __name__=='__main__':recount()
