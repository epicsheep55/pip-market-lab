"""PIP-466. Static source functions, in-memory synthetic ID counts, no app imports."""
import ast
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[5] / 'outputs/crypto_consensus'
PARTS = {
    'core/models.py': 'MAX_AGE',
    'agents/common.py': 'number fresh',
    'data/public_context.py': '_leads',
    'data/feeds.py': '_count _context_ids _update_quiet',
}


def require(test, field):
    if not test:
        raise ValueError('PIP-466 category mismatch: ' + field)


def load():
    fragments, hashes = [], {}
    for path, names in PARTS.items():
        module = ast.parse((ROOT / path).read_text(encoding='utf-8-sig'))
        index = {}
        for item in module.body:
            if isinstance(item, ast.FunctionDef):
                index[item.name] = item
            if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
                index[item.targets[0].id] = item
        selected = [index[name] for name in names.split()]
        hashes[path] = hashlib.sha256(ast.dump(ast.Module(selected, [])).encode()).hexdigest()
        fragments.extend(selected)
    ops = dict(PublicContext=SimpleNamespace, Candidate=SimpleNamespace)
    exec(compile(ast.Module(fragments, []), '<category fragments>', 'exec', dont_inherit=True), ops)
    return ops, hashes


def build():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    ops, hashes = load()
    labels = ['mature', 'trend', 'social', 'direct', 'flow']
    categories = [[(name, i) for i in range(count)] for name, count in zip(labels, (18, 8, 4, 3, 3))]
    mature, trends, social, direct, flow = categories

    def counts(names):
        return [sum(m in bucket for m in names) for bucket in categories]

    baseline = ops['_leads'](mature, trends, social, (), ())
    nominees = ops['_leads'](mature, trends, social, direct, flow)
    require(counts(baseline) == [18, 8, 4, 0, 0], 'baseline')
    require(counts(nominees) == [12, 8, 4, 3, 3], 'nomination')
    context = SimpleNamespace(baseline=baseline, leads=nominees)
    restored = social[-1]
    now = 10_000

    def snapshot(at, busy):
        return SimpleNamespace(source='live', mint=restored, observed_at=at,
                               buys_5m=15 if busy else 3, sells_5m=10 if busy else 2,
                               volume_5m=2000 if busy else 200)

    quiet = ops['_update_quiet']({}, context, {restored: snapshot(now - 60, False)}, now - 60)
    active = ops['_update_quiet'](quiet, context, {restored: snapshot(now - 30, True)}, now - 30)
    missing = ops['_update_quiet'](quiet, context, {}, now - 30)
    require(set(quiet) == {restored} and not active and missing == quiet, 'history transition')
    cases = {}

    def compare(label, overlap, history, expected, tick=now):
        # Existing IDs here are supplied by another regular source, never holdings.
        existing = set(mature[:overlap])
        sent = ops['_context_ids'](context, existing, history, tick)
        union = existing.union(sent)
        require(len(sent) == len(set(sent)) == 30 and not existing.intersection(sent), label)
        require(counts(sent) == expected, label)
        require(set(baseline) - union == ({restored} if expected[2] == 3 else set()), label)
        require((set(sent) - set(baseline)) == set((direct + flow)[:sum(expected[3:])]), label)
        cases[label] = dict(other_source=len(existing), context_ids=counts(sent),
                            combined_distinct=len(union), baseline_omissions=len(set(baseline)-union),
                            previously_quiet_retained=int(restored in union))

    compare('no_overlap', 0, {}, [18, 8, 4, 0, 0])
    compare('one_overlap', 1, {}, [17, 8, 4, 1, 0])
    compare('four_overlaps', 4, {}, [14, 8, 4, 3, 1])
    compare('six_overlaps', 6, {}, [12, 8, 4, 3, 3])
    compare('recent_quiet', 0, quiet, [18, 8, 3, 1, 0])
    compare('recent_quiet_then_missing', 0, missing, [18, 8, 3, 1, 0])
    compare('expired_quiet', 0, quiet, [18, 8, 4, 0, 0], tick=now+241)
    compare('observed_active_again', 0, active, [18, 8, 4, 0, 0])
    compare('observed_active_plus_overlap', 1, active, [17, 8, 4, 1, 0])
    return dict(categories=labels, baseline=counts(baseline), nominated=counts(nominees),
                synthetic=cases, source_ast_sha256=hashes, fresh_sales=0)


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE / 'Counts.json').read_text(encoding='utf-8'), 'Counts.json')
    print('PIP-466 verified nine synthetic context cases.')
