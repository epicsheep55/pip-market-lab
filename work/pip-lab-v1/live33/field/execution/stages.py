"""Check only the public pre-check order and clock clearing. No request or app imports."""
import ast
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as NS

BASE = Path(__file__).resolve().parent
OP = BASE.parents[1] / 'operator'


def pin(path, sha):
    if sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError('source changed')
    return path


def run_synthetic():
    sources = [
        ('core/pipeline.py', 'bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1', {'_routes'}),
        ('data/entry_quotes.py', '2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c',
         {'clear_quote','enrich_quotes'})]
    chosen = []
    for path, sha, names in sources:
        tree = ast.parse(pin(OP/'trial02'/path, sha).read_bytes())
        nodes = [x for x in ast.walk(tree) if isinstance(x,(ast.AsyncFunctionDef,ast.FunctionDef)) and x.name in names]
        assert len(nodes) == len(names)
        chosen.extend(nodes)
    # Explicitly remove the non-reference branch and associated imports.
    for x in ast.walk(chosen[0]):
        if isinstance(x, ast.If) and "book.get('armed')" in ast.unparse(x.test):
            x.body = [ast.Raise(ast.Call(ast.Name('AssertionError', ast.Load()),[],[]),None)]
    assert not any(isinstance(x,(ast.Import,ast.ImportFrom)) for f in chosen for x in ast.walk(f))
    classifier = pin(OP.parent/'route_class/classify.py','bfa8c688bc781869899a053ff5a830123b7a8d13e5554c9b452a98dc61801e36')
    classify = runpy.run_path(str(classifier))['classify']

    class Local:
        async def __aenter__(self):
            return None
        async def __aexit__(self, *args):
            return False
    class Unavailable(Exception):
        pass
    calls = []
    def saw(name, value):
        calls.append(name)
        return value
    async def leg(_client,_pace,_c,src,dst,raw,**kwargs):
        calls.append('buy' if src=='unit' else 'sale')
        if refusal:
            raise Unavailable('unsupported route split')
        return (95,200,0) if src=='unit' else (96,300,0)
    env = dict(Decimal=Decimal,Candidate=NS,Plan=NS,MAX_ENTRY=1,MAX_SLIPPAGE_PCT=1,
               replace=lambda t,**kw:NS(**{**vars(t),**kw}), USDC='unit',WSOL='other',
               TOKEN_PROGRAM='a', TOKEN_2022='b', mint_address=bool,
               _PACING={},_Pace=lambda:NS(lock=Local()),_BATCH_SECONDS=15,
               time=NS(time=lambda:100,monotonic=lambda:100),_leg=leg,Unavailable=Unavailable,
               asyncio=NS(timeout=lambda t:Local()), route_preview=NS(ImpactLimit=ArithmeticError),
               rug_issues=lambda *_:saw('safety',rug), recent_sale=lambda *_:saw('recency',recent),
               chart_blocks_entry=lambda *_:saw('chart',False),
               make_plan=lambda *_:saw('plan', NS(amount=.5)))
    exec(compile(ast.fix_missing_locations(ast.Module(chosen,[])),'<staged public branches>','exec'), env)
    checks = {}
    for case, rug, migration, recent, refusal, tag, expected in (
        ('safety',True,True,True,True,'safety',['safety']),
        ('migration_false',False,False,True,True,'safety',['safety']),
        ('recency',False,True,False,True,'recency',['safety','recency']),
        ('entry_rejected',False,True,True,True,'entry_split_refused',['safety','recency','chart','plan','buy']),
        ('migration_unknown',False,None,True,True,'entry_split_refused',['safety','recency','chart','plan','buy']),
        ('both_legs',False,True,True,False,'verified',['safety','recency','chart','plan','buy','sale'])):
        calls.clear()
        t = NS(source='live',mint='asset',pair='pool',quote_mint='unit',dex_id='pumpswap',
               token_program='',migration_verified=migration,quote_at=1,exit_quote_at=2,
               entry_quote_raw=99,tokens_quote_raw=88,return_quote_raw=77,quote_full=True)
        job = env['_routes'](NS(),object(),t,dict(reference_only=True))
        try:
            job.send(None)
        except StopIteration as done:
            result = done.value
        else:
            raise RuntimeError('isolated operation suspended')
        assert calls == expected
        if refusal:
            assert classify(result.quote_status) == tag
            assert not result.quote_full and all(getattr(result,k) is None for k in
                ('quote_at','exit_quote_at','entry_quote_raw','tokens_quote_raw','return_quote_raw'))
        else:
            assert result.quote_full and (result.quote_at,result.exit_quote_at)==(95,96)
        checks[case] = list(calls)
    return checks


def final_checks():
    files = {
        'stop_gap/packet.py': '162a4e57fb3ab9d3e2266169e32f19153c2b968ba2ca8c4ef96f4fa4617576d6',
        'critic/steps.py': '66209216f45c9e5b15150622401e7b5101f249f5357015f6feefafb29d8e5a07'}
    check = {}
    for name, digest in files.items():
        check[name] = runpy.run_path(str(pin(BASE/name,digest)))['check']()
    timing, steps = check.values()
    receipt = json.loads(pin(BASE.parent/'dataset/Receipt.json',
        '3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f').read_bytes())
    assert receipt['cycles'] == list(range(17738,17750))
    sealed = json.loads((BASE/'Result.json').read_bytes())
    assert receipt['files']['First.json'] == sha256((OP/'First.json').read_bytes()).hexdigest()
    prices, labels, checks = 0, {}, 0
    for i in receipt['cycles']:
        leaf = f'screens/{i}.json'
        assert sealed['screen_sha256'][str(i)] == receipt['files'][leaf]
        row = json.loads(pin(OP/leaf, receipt['files'][leaf]).read_bytes())
        raw = row['label_totals']
        assert raw.get('safety',0) + raw.get('recency',0) == row['skipped']
        assert raw.get('entry_split_refused',0) == row['counts']['requested'] == row['failed']
        assert row['projected'] and row['quote_health'] is False
        prices += int(row['price_marks'] is True)
        for label,count in raw.items():
            labels[label] = labels.get(label,0)+count
        checks += row['counts']['requested']
    assert labels == {'safety':21,'recency':1,'entry_split_refused':9}
    assert timing['requested'] == steps['counts']['checks'] == checks == 9
    assert timing['complete'] == steps['counts']['complete'] == sealed['pairs'] == 0
    assert timing['current_at_next_read'] == [0]*11 == timing['current_at_next_publication']
    return dict(dataset_sha256=sha256((BASE.parent/'dataset/Receipt.json').read_bytes()).hexdigest(),
                labels=labels, mark_flag_scans=prices, independent_clocks=timing, independent_steps=steps,
                synthetic_control_flow=run_synthetic(), measured_expiries=None, trading_authority=False)
