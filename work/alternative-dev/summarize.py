"""Aggregate historic public market ballot fields only. No network, account API or writes."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'pip-signal-research'))

from core.models import Candidate
from core.voting_engine import tally
from data.creator import PUMP_SHARING, _signer_problem, _can_sign_launch

DATA = HERE.parents[1] / 'outputs' / 'crypto_consensus' / 'runtime' / 'mainnet'
START, END = 700, 2124


def labels(c):
    if not c.creator:
        return "missing"
    if _signer_problem(c) == PUMP_SHARING:
        return "fee-program"
    if _can_sign_launch(c.creator):
        return "possible signer"
    return "unsupported"


def reviews():
    seen = set()
    for suffix in ('.3','.2','.1',''):
        file = DATA / f'decisions{suffix}.jsonl'
        if not file.is_file():
            continue
        with file.open(encoding='utf8') as input_file:
            for line in input_file:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                cycle = row.get('cycle')
                if (row.get('source') != 'live' or row.get('reference_only') is not False
                        or type(cycle) is not int or not START <= cycle <= END
                        or row.get('faults') or 'evidence' not in row):
                    continue
                ballot = tally(row['votes'])
                c = Candidate(**row['evidence'])
                key = cycle,c.mint,row['at']
                if key in seen or ballot.faults or ballot.yes != row['yes'] or list(ballot.vetoes) != row['vetoes']:
                    continue
                seen.add(key)
                yield cycle,c,ballot


def summarize(rows):
    return dict(reviews=len(rows), markets=len({c.mint for _,c,_ in rows}),
                typed_creator=Counter(labels(c) for _,c,_ in rows),
                adverse_sale_rows=sum((c.dev_dumps or 0)>0 for _,c,_ in rows),
                adverse_distinct=len({c.mint for _,c,_ in rows if c.dev_dumps}),
                cleared_creator=sum(any(v['agent']=='DEV_WATCHER' and v['vote']=='YES'
                                        for v in d.votes) for _,_,d in rows),
                approvals=sum(bool(d.approved) for _,_,d in rows))


if __name__=='__main__':
    rows = list(reviews())
    if not rows:
        raise SystemExit('The rolling journal no longer contains this sample.')
    print('Cycles',min(r[0] for r in rows),max(r[0] for r in rows))
    if len(rows)!=3496:
        print('Incomplete or changed rolling journal. Do not compare this result as an exact replay.')
    print('All',summarize(rows))
    print('No veto',summarize([r for r in rows if not r[2].vetoes]))
    print('Eight',summarize([r for r in rows if r[2].yes==8]))
    print('Veto-free symbols and YES counts',Counter(
        (c.symbol if c.symbol in {'SOLC','TWO','CLAUDIA','CATE','JOB'} else 'other',d.yes)
        for _,c,d in rows if not d.vetoes))
