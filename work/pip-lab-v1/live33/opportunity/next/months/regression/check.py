"""PIP-466 offline review-memory challenge. All archives are transient BytesIO."""
import ast
from copy import deepcopy
from dataclasses import asdict, dataclass
from decimal import Decimal, localcontext
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
NEXT = HERE.parents[1]
SOURCE = NEXT.parents[1] / 'operator/staged'
START = 10_000
KEY = ('synthetic-market', 'synthetic-pool')
TIMEOUT = 'RugCheck: ConnectTimeout'
WEAK = 'three missing signals'
HARD = 'ownership or lock'


def require(test, reason):
    if not test:
        raise ValueError('PIP-466 replay mismatch: ' + reason)


def helpers():
    # AST fragments only, excluding imports, applications and all external I/O.
    files = {
        'core/models.py': 'ROLE_NAMES AGENTS APPROVALS MAX_AGE MAX_SLIPPAGE_PCT Candidate',
        'agents/common.py': 'number fresh',
        'agents/proof.py': 'count',
        'agents/market.py': 'turnover_multiple',
        'agents/risk.py': 'MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues',
        'data/issuer_status.py': ('OFF_CURVE PUMP_SHARING PUBLIC_SIGNATURES PUBLIC_DETAILS '
                                  'DEEP_SIGNATURE_LIMIT DEEP_DETAIL_LIMIT SIGNER_LIMITS'),
    }
    nodes = []
    for name, names in files.items():
        index = {}
        for node in ast.parse((SOURCE / name).read_text(encoding='utf-8-sig')).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                index[node.name] = node
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                index[node.targets[0].id] = node
        nodes += [index[k] for k in names.split()]
    env = dict(__name__='__main__', json=json, re=re, Path=Path, dataclass=dataclass,
               Decimal=Decimal, localcontext=localcontext)
    tree = ast.Module(nodes, [])
    exec(compile(tree, '<isolated evidence checks>', 'exec', dont_inherit=True), env)
    return env, sha256(ast.dump(tree).encode()).hexdigest()


def load(env, branch):
    folder = 'baseline' if branch == 'first' else branch
    data = (NEXT / folder / 'data/review_memory.py').read_text(encoding='utf-8-sig')
    if branch == 'first':
        patch = (HERE / 'OriginalGuard.patch').read_text(encoding='utf-8').splitlines(keepends=True)[3:]
        before = ''.join(line[1:] for line in patch if line.startswith((' ', '-')))
        after = ''.join(line[1:] for line in patch if line.startswith((' ', '+')))
        require(data.count(before) == 1, 'first patch context')
        data = data.replace(before, after)
        require(sha256(data.encode()).hexdigest() ==
                '230008d0485ced45ba6edce66b9155b4a9c08984e550b89307052b810eef7cd8', 'original guard')
    body = [n for n in ast.parse(data).body if not isinstance(n, (ast.Import, ast.ImportFrom))]
    require(not any(isinstance(node, (ast.Import,ast.ImportFrom)) for node in ast.walk(ast.Module(body,[]))), 'imports')
    ops = env.copy()
    exec(compile(ast.Module(body, []), '<review memory>', 'exec', dont_inherit=True), ops)
    return ops, sha256(data.encode()).hexdigest()


class Archive:
    """The scanner's bounded reader uses these two immutable in-memory byte sequences."""
    def __init__(self, previous, current):
        self.previous, self.current = previous, current

    def with_suffix(self, suffix):
        require(suffix == '.1.jsonl', 'prior segment')
        return Archive(b'', self.previous)

    def open(self, mode):
        require(mode == 'rb', 'non-read-only archive access')
        return io.BytesIO(self.current)


def record(env, offset, notes=(TIMEOUT,), hard=False):
    at = START + offset
    e = asdict(env['Candidate'](mint=KEY[0], pair=KEY[1], price=1, symbol='T',
                dex_id='pumpswap', quote_mint='synthetic-anchor', observed_at=at-1,
                liquidity_usd=50_000, volume_5m=1_800, age_minutes=70, notes=notes))
    if hard:
        e.update(audit_at=at-1, largest_pct=25, top10_pct=35, lp_locked_pct=100)
    no = {'RUG_GUARD','VOLUME_ANALYST','DEV_WATCHER','WHALE_TRACKER','MIGRATION','MACRO_CHIEF','SNIPER_EXEC'}
    votes = [dict(agent=k, vote='NO' if k in no else 'YES') for k in env['AGENTS']]
    return dict(at=at, source='live', roster='flip12-v1', event='skip', mint=KEY[0],
                reference_only=True, approved=False, entered=False, faults=[], votes=votes,
                yes=sum(r['vote']=='YES' for r in votes), vetoes=['RUG_GUARD','MACRO_CHIEF'], evidence=e)


def replay(ops, rows, end):
    saved = deepcopy(rows)
    book = {}
    for r in rows:
        ops['remember'](book, r, START + end)
    require(rows == saved, 'input mutation')
    def encode(records):
        return b''.join((json.dumps(r) + '\n').encode() for r in records)
    archive = Archive(encode(rows[:1]), b'broken\n' + b' ' * 32769 + b'\n' + encode(rows[1:]))
    original = (archive.previous, archive.current)
    restored = ops['load_history'](archive, START + end)
    require(archive.previous == original[0] and archive.current == original[1], 'archive mutation')
    require(book == restored, 'live-vs-restart replay')
    item = book.get(KEY)
    return asdict(item) if item else None


def challenge(env, baseline, candidate):
    prior = record(env, 0, (), hard=True)
    outage = record(env, 30)
    normal = record(env, 60, (), hard=True)
    def compare(rows, end=60):
        return tuple(replay(o, rows, end) for o in (baseline, candidate))
    baseline_hard, prior_hard = compare([prior])
    require(prior_hard == baseline_hard and prior_hard['reason'] == HARD, 'prior hard')
    preserved = []
    for note in ('RugCheck: ConnectTimeout','RugCheck: ReadTimeout','RugCheck: TimeoutError'):
        row = record(env, 30, (note,))
        old, new = compare([prior, row])
        require(old['reason'] == WEAK and new == prior_hard, 'exact timeout')
        preserved.append(note.split()[-1])
    expiry = []
    for age in (300, 301, 600, 601):
        _, item = compare([prior, outage], age)
        if item:
            require(item == prior_hard, 'no time renewal')
            review = candidate['LastReview'](**item)
            c = env['Candidate'](**record(env, age)['evidence'])
            expiry.append([age, 1, review.penalty(c, START+age)])
        else:
            expiry.append([age, 0, 0])
    require(expiry == [[300,1,2],[301,1,0],[600,1,0],[601,0,0]], 'age boundary')
    old, new = compare([outage, normal])
    require(old == new and new['at'] == START+60 and new['reason'] == HARD, 'post-outage rejection')
    _, continued = compare([prior, outage, normal])
    require(continued == compare([prior,normal])[1] and continued['repeated'], 'normal sequence')
    tests = {}
    def control(name, *, notes=(TIMEOUT,), drop=(), edit=None, top=None):
        r = record(env, 30, notes)
        for key in drop:
            r['evidence'].pop(key)
        r['evidence'].update(edit or {})
        r.update(top or {})
        old, new = compare([prior, r])
        def describe(item):
            return 'absent' if item is None else 'prior' if item == prior_hard else item['reason']
        tests[name] = [describe(old), describe(new)]
    control('ordinary_signals', notes=())
    control('legacy_no_notes', drop=('notes',))
    control('legacy_no_audit_field', drop=('audit_at',))
    control('other_provider', notes=('Auxiliary: ConnectTimeout',))
    control('unsupported_timeout', notes=('RugCheck: PoolTimeout',))
    control('invalid_report', notes=('RugCheck: invalid report',))
    control('stale_report', edit={'audit_at':START-601})
    control('fresh_ownership_failure', edit={'audit_at':START+29,'largest_pct':25}, notes=())
    control('observed_negative', edit={'contract_safe':False})
    control('migration_failure', edit={'migration_verified':False})
    control('explicit_deployer_risk', edit={'dev_dumps':1})
    control('stale_quote', edit={'observed_at':START-150})
    control('wrong_source', top={'source':'mock'})
    control('missing_votes', top={'votes':[]})
    control('wrong_vote_count', top={'yes':9})
    control('note_is_string', notes=TIMEOUT)
    control('wrong_mint', edit={'mint':'unrelated'})
    control('vetoes_wrong_type', top={'vetoes':'RUG_GUARD'})
    control('incomplete_legacy_nulls', drop=('contract_safe','mint_disabled','freeze_disabled',
                    'largest_pct','top10_pct','lp_locked_pct','dev_rugs','dev_dumps','migration_verified'))
    control('missing_venue', drop=('dex_id',))
    control('missing_quote_asset', drop=('quote_mint',))
    control('other_venue',edit={'dex_id':'raydium'})
    control('other_quote_asset',edit={'quote_mint':'other'})
    control('conflicting_report_notes', notes=(TIMEOUT,'RugCheck: invalid report'))
    control('non_text_note_mixed', notes=(TIMEOUT,1))
    control('malformed_migration_flag', edit={'migration_verified':0})
    control('malformed_deployer_count', edit={'dev_rugs':[]})
    require(all(left == right for left,right in list(tests.values())[:17]), 'unchanged ordinary inputs')
    return dict(supported=preserved, age_penalties=expiry, valid_rejection_after_outage=True,
                clean_records_and_restart_agree=True, controls=tests,
                changed_controls=[k for k,(a,b) in tests.items() if a != b])


def build(branch='first'):
    require(sys.version_info[:2] == (3,12), 'Python 3.12')
    env, helpers_hash = helpers()
    base, old = load(env, 'baseline')
    candidate, revised = load(env, branch)
    return dict(synthetic=True, disk_journals=0, source_sha256=[old,revised],
                helpers_ast_sha256=helpers_hash, findings=challenge(env, base, candidate))


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE / 'Counts.json').read_text(encoding='utf-8'), 'saved proof')
    print('PIP-466 verified review-memory retention, expiry and in-memory archive replay.')
