"""Replay staged reader and operator validator on isolated records only."""
from __future__ import annotations
import ast
import json
import math
from pathlib import Path
import re
import runpy
from types import ModuleType
import unittest

HERE = Path(__file__).resolve().parent
M = runpy.run_path(str(HERE/'matrix.py'))
CHECK = M['check']
NOW = M['NOW']
CASES = runpy.run_path(str(HERE/'monitor_cases.py'))
PINS = {
    'next/core/health.py':'884c5a65f35f194ef762d41f5e0d46850ca1688e39bb451aeae2cdc9137d0dbb',
    'next/tests/test_quote_health.py':'1cd99832772d58a8f299a4ae447d7d312e57c6b04e4a73618ef1c883c9b73d28',
    'next/VerifiedMonitor.txt':'d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b',
}


def source(filename):
    return M['pinned'](filename, PINS[filename])


def functions(filename, omit=()):
    tree = ast.parse(source(filename))
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name not in omit]
    CHECK(body and not any(isinstance(i,(ast.Import,ast.ImportFrom)) for n in body for i in ast.walk(n)),
          'helper imports')
    return compile(ast.Module(body=body, type_ignores=[]), filename, 'exec')


def staged_reader():
    reader = ModuleType('isolated_reader')
    checker = dict(math=math,re=re,QUOTE_TTL=60)
    exec(functions('next/VerifiedMonitor.txt'),checker)
    ns = reader.__dict__
    ns.update(AGENTS=M['ROLES'],re=re,validated_monitor=checker['validated_monitor'],read=None)
    exec(compile(M['pinned']('Dependencies.txt',M['DEPS']),'<archived helpers>','exec'),ns)
    exec(functions('next/core/health.py',omit=('ballots',)),ns)
    return reader


def unit_checks():
    tree = ast.parse(source('next/tests/test_quote_health.py'))
    tree.body = [n for n in tree.body if not isinstance(n,ast.ImportFrom) or n.module!='core']
    ns = dict(reader=staged_reader(),__name__='quote_test_fixture')
    exec(compile(tree,'test_quote_health.py','exec'),ns)
    result = unittest.TestResult()
    unittest.defaultTestLoader.loadTestsFromTestCase(ns['QuoteHealth']).run(result)
    CHECK(result.wasSuccessful() and not result.skipped and result.testsRun==8,
          ('unit tests',result.errors,result.failures))
    return result.testsRun


def add_clocks(sample,case):
    # Supply matching synthetic clocks. Tampered aggregate cases use clean clocks.
    rows = [r for r in sample['scans'] if r['quote_coverage']]
    for i,row in enumerate(rows):
        expiry = NOW+40 if case.startswith(('invalid_', 'mismatched_')) else sample['quote_monitor']['fresh_until']
        if len(rows)>1 and i==0:
            expiry = NOW-5
        row.update(quote_at=expiry-60, exit_quote_at=min(row['at'], expiry-58))


def receipt():
    env = staged_reader().__dict__
    rows = []
    keys = ('recent_market_batch','healthy','jupiter_recent_quotes')
    for name, sample, expected in CASES['cases']():
        add_clocks(sample,name)
        result = M['report'](env,sample)
        actual = ''.join(str(int(result[k])) for k in keys)
        rows.append(dict(case=name,expected=expected,observed=actual,
                         **{k:result[k] for k in (*keys,'jupiter_quote_state','jupiter_recent_prices')}))
    conflicts = [r for r in rows if r['expected'] != r['observed']]
    CHECK(len(rows)==32 and not conflicts,conflicts)
    return dict(task='PIP-467', inputs='synthetic only', fresh_sales=0, sha256=PINS,
                flags=list(keys), cases=rows, unit_tests=unit_checks())


def verify():
    expected = json.loads((HERE/'After.json').read_bytes())
    CHECK(receipt()==expected,'staged result changed')
    return len(expected['cases'])


if __name__=='__main__':
    print('Staged consumer comparisons verified:',verify())
