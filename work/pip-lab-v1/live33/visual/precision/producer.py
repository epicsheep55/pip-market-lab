"""Extract only pure source definitions. No application startup or saved status is read."""
from __future__ import annotations
import ast
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[1] / 'operator' / 'staged'
NOW = 1800000000
PUBLISHED = NOW - 10


def read_functions(filename, names, g):
    tree = ast.parse((STAGE / filename).read_text(encoding='utf-8-sig'))
    need = set(names.split())
    body = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in need:
            body.append(node)
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in need for t in node.targets):
            body.append(node)
    exec(compile(ast.Module(body, type_ignores=[]), filename, 'exec'), g)
    assert need <= g.keys(), need - g.keys()


def load():
    g = dict(__name__='__main__', math=math, re=re, dataclass=dataclass, Decimal=Decimal, Mapping=Mapping)
    read_functions('core/models.py', 'ROLE_NAMES AGENTS APPROVALS', g)
    read_functions('agents/strength.py', 'MARKET ORIGINAL NAMES', g)
    read_functions('agents/proof.py', 'QUOTE_TTL', g)
    read_functions('core/limits.py', 'FIXED BALANCE BUDGET FLOOR MIN_ENTRY MAX_ENTRY Limits _FIXED limits_for', g)
    read_functions('core/quote_monitor.py', '_time timeout_detail summarize_quotes validated_monitor', g)
    read_functions('dashboard/health.py', """
        COVERAGE SUMMARY_SOURCES TG_SOURCES SNIPER_TRIGGERS WALLET_CHECKS MARKET_THRESHOLD
        market_strategy market_stamp legacy_roles market_screen roster_labels strategy_matches
        source_summary display_source review_context prior_budget risk_profile browser_limits entry_cap
    """, g)
    read_functions('dashboard/server.py', """
        _STATUS _SOURCES _WORKER _SCAN _PORTFOLIO _public _records _account _vote_path _scan _status
    """, g)
    return g


def build(observe=None):
    g = load()
    examples = []
    def add(name, cases, reports, *, timeout=None, risk=False, current=True):
        def review(value):
            row=dict(source='live', roster=g['MARKET'], cycle=37, at=PUBLISHED-1, votes=[], vetoes=[])
            if isinstance(value, tuple):
                begin, end = value
                row.update(quote_at=NOW-begin, exit_quote_at=NOW-end, quote_coverage=True,
                           quote_status='Two-way quote checked',
                           quote_check='Jupiter · 0.50 → 0.480000 USDC min, before network costs · Highest impact 0.250%')
            else:
                row.update(quote_status=value, quote_coverage=False)
            return row
        marks = len(cases)+2
        sources = {'Jupiter': f'{marks}/{marks} USD marks' if cases else 'waiting for candidates', 'RugCheck': reports}
        if timeout:
            sources['RugCheck detail'] = timeout
        # Empty ballot and empty profile merely permit the server's public projection.
        data = dict(mode='live', paper=False, cycle=37, at=PUBLISHED, roster=g['MARKET'],
                    portfolio={}, risk_outage=risk, sources=sources, scans=[review(v) for v in cases])
        summary = g['summarize_quotes'](data)
        assert summary and summary['complete'] == sum(isinstance(x, tuple) for x in cases), name
        data['quote_monitor'] = summary
        public = g['_status'](data)
        assert len(public['scans']) == len(cases) and public['quote_monitor'] == summary
        assert all('quote_at' not in r and 'exit_quote_at' not in r for r in public['scans'])
        if observe is not None:
            observe(name,json.loads(json.dumps(public)))
        status={key:public[key] for key in ('cycle','at','risk_outage','sources','quote_monitor')}
        assert set(status['sources']) <= {'Jupiter','RugCheck','RugCheck detail'}
        rows=[{k:r[k] for k in ('quote_status','quote_check','quote_coverage') if k in r} for r in public['scans']]
        examples.append(dict(id=name, status=status, rows=rows, current=current, now=NOW))
    skip = 'Quote skipped after a failed safety check'
    refused = 'entry no public Jupiter quote (HTTP 400)'
    add('checked_buy_first', [(45,34)], '1/1 reports')
    add('expired_buy_only', [(65,54)], '1/1 reports')
    add('mixed_pair_ages', [(65,54),(29,17)], '2/2 reports')
    add('no_requests', [skip]*3, '0/3 reports', risk=True)
    add('risk_single', [skip], '0/1 report', risk=True, timeout='1 connection timeout')
    add('risk_triple', [skip]*3, '0/3 reports', risk=True, timeout='3 connection timeouts')
    add('buy_refused', [refused], '1/1 reports')
    add('sell_refused', ['exit no public Jupiter quote (HTTP 400)'], '1/1 reports')
    add('buy_timeout', ['entry quote timed out'], '1/1 reports')
    add('sell_timeout', ['exit quote timed out'], '1/1 reports')
    add('mixed_outcomes', [(32,25),skip,refused], '3/3 reports')
    add('deferred', ['Quote deferred · required Sniper chart check failed'], '1/1 reports')
    add('no_candidates', [], '0/0 reports')
    add('wrong_plural', [skip], '0/1 reports', risk=True, timeout='1 connection timeouts')
    add('wrong_singular', [skip]*2, '0/2 reports', risk=True, timeout='2 connection timeout')
    add('covered_risk_outage', [(30,23)], '0/1 reports', risk=True, timeout='1 connection timeout')
    add('older_scan', [(35,30)], '1/1 reports', current=False)
    return examples


if __name__=='__main__':
    examples=build()
    out=HERE/'Projection.json'
    if sys.argv[1:]==['--save']:
        with out.open('x',encoding='utf-8',newline='\n') as stream:
            stream.write('[\n'+',\n'.join('  '+json.dumps(x,ensure_ascii=False,separators=(',',':')) for x in examples)+'\n]\n')
    assert json.loads(out.read_bytes())==examples
    print(len(examples),'synthetic reports matched the staged producer and public projection')
