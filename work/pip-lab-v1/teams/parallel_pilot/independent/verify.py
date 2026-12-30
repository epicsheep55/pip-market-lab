"""Compare the frozen expectations, saved public-summary replay and invented controls."""
import json
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from reference import expected
from source_check import check, inspect, PILOT, SOURCE
from adversarial import packed, suite
from watermark import challenge

REFERENCE_PIN = 'd6c5c91dedcc480b5d399bb6cb803c47adb6fda1c33a00ab064d96e0c4f302d1'


def compare(recorded, source, answer):
    counts = recorded['counts']
    head = json.loads(SOURCE.read_bytes())
    cutoff = head['complete_ms']
    check(recorded['mode'] == 'historical' and recorded['research_only'] is True
          and recorded['decision_ms'] == cutoff and recorded['plan_sha256'] == answer['method_sha256']
          and recorded['snapshot_sha256'] == answer['evidence']['sha256'], 'historical metadata')
    check(recorded['proof_sha256'] is None and recorded['prior_memory_sha256'] is None
          and recorded['realized_net_micro'] is None and recorded['approvals'] == 0
          and recorded['orders'] == 0 and recorded['completed_sales'] == 0, 'unjustified outcome')
    check(recorded['upstream'] == dict(study=head['experiment'], source=head['attribution'],
          total_ms=head['total_ms'], raw_pools=head['rows'], eligible_pools=head['eligible_pools'],
          unique_mints=head['unique_bases'], unavailable_individually=head['unique_bases']-len(source),
          unknown_observation_times=head['reported_time_unknown'],
          shared_label_mints=head['mints_with_shared_symbol']), 'summary source scope')
    for key, n in dict(input=20, accepted_pools=20, representatives=20, ambiguous=13,
                       missing_observations=20, proofs=0, orphan_proofs=0, requestable=20,
                       comparable=0, memory_held=0, requests=6, comparisons=0).items():
        check(type(counts[key]) is int and counts[key] == n, 'wrong historical ' + key)
    check(recorded['blockers'] == dict(missing_observation=20, missing_receipt=20,
          missing_proof=20, unsupported_denomination=3), 'blocker totals')
    check(recorded['comparisons'] == [], 'unexpected pricing')
    check(len(recorded['audit']) == len(source), 'missing audit row')
    audit = {row['pool']: row for row in recorded['audit']}
    check(len(audit) == len(source), 'duplicate representative')
    memory = recorded['memory']['entries']
    check(len(memory) == len(audit), 'memory lost rows')
    nominated = {source[p['source_rank']-1]['mint'] for p in answer['requests']}
    for original in source:
        row = audit[original['pool']]
        for key in ('mint', 'quote', 'symbol', 'ambiguous_symbol', 'observation_ms'):
            check(row[key] == original[key], 'audit differs for ' + key)
        check(all(row[k] is None for k in ('received_ms', 'margin_micro', 'first_outlay_micro', 'hold')),
              'missing values filled in')
        blockers = ['missing_observation', 'missing_receipt', 'missing_proof']
        if original['quote'] != 'USDC':
            blockers.append('unsupported_denomination')
        check(sorted(row['blockers']) == sorted(blockers), 'incomplete reasons')
        check(memory[row['mint']] == dict(blockers=row['blockers'], through_ms=cutoff,
              nominated_ms=cutoff if row['mint'] in nominated else None), 'historical memory')
    for i, (nomination, target) in enumerate(zip(recorded['queue'], answer['requests'], strict=True), 1):
        original = source[target['source_rank'] - 1]
        for key in ('pool', 'mint', 'quote', 'symbol', 'ambiguous_symbol', 'observation_ms'):
            check(nomination[key] == original[key], 'request differs for ' + key)
        check(all(nomination[k] is None for k in ('received_ms', 'margin_micro', 'first_outlay_micro')),
              'price or time imputed to request')
        check(nomination['lane'] == target['lane'] and nomination['rank'] == i, 'lane disagreement')
        check(nomination['blockers'] == audit[nomination['pool']]['blockers'], 'blocker disagreement')
    summary = json.loads((PILOT/'Summary.json').read_bytes())
    check(summary['decision_sha256'] == sha256(packed(recorded)).hexdigest(), 'decision hash')
    for k in ('counts','upstream','blockers','mode','snapshot_sha256','research_only','decision_ms',
              'approvals','orders','completed_sales','realized_net_micro'):
        check(summary[k] == recorded[k], 'compact result mismatch ' + k)
    keep = ('rank', 'lane', 'quote', 'ambiguous_symbol', 'blockers')
    check(summary['queue'] == [{k:r[k] for k in keep} for r in recorded['queue']], 'compact list')
    return dict(audited=len(audit), requests_matched=len(recorded['queue']),
                missing_times=len(audit), comparisons=0)


def verify():
    reference_bytes = (ROOT / 'Expected.json').read_bytes()
    check(sha256(reference_bytes).hexdigest() == REFERENCE_PIN, 'reference changed')
    answer = expected()
    check(json.loads(reference_bytes) == answer, 'expected order changed')
    source, _ = inspect()
    raw = (PILOT / 'Historical.json').read_bytes()
    recorded = json.loads(raw)
    findings = compare(recorded, source, answer)
    # Production code is used only after completing the independent result comparison.
    sys.path.insert(0, str(PILOT))
    from pilot import run
    catalog = SOURCE.read_bytes()
    for workers in (1, 3):
        actual = run(catalog, None, None, workers)
        check(packed(actual) == packed(recorded), 'historical reproduction differed')
        held = run(catalog, None, packed(actual['memory']), workers)
        check(held['counts']['memory_held'] == 20 and not held['queue']
              and not held['comparisons'], 'replay created a new request')
    findings.update(reproduced_workers=[1, 3], held_on_repeat=20)
    repaired = []
    for dt in (-1, 0, 1):
        a, b = [challenge(run, dt, w) for w in (1, 3)]
        check(a == b and a['observed_comparisons'] == a['expected_comparisons'],
              'failed cutoff at ' + str(dt))
        entry = a['step_2']['entries']['S123']
        check(entry['through_ms'] == a['step_2']['decision_ms']
              and entry['nominated_ms'] == a['step_1']['decision_ms']
              and 'missing_observation' in entry['blockers'], 'incorrect cutoff or nomination')
        repaired.append(dict(offset_ms=dt, comparisons=a['observed_comparisons']))
    first = json.loads((ROOT / 'InitialFailure.json').read_bytes())
    for name in ('Historical.json', 'Summary.json'):
        check((PILOT/'first'/name).read_bytes() == (PILOT/name).read_bytes(), 'historical change')
    check(sha256((PILOT/'first'/'pilot.py').read_bytes()).hexdigest() == first['sha256'],
          'failed original not preserved')
    from importlib.util import spec_from_file_location, module_from_spec
    spec = spec_from_file_location('former_pilot', PILOT/'first'/'pilot.py')
    old = module_from_spec(spec)
    sys.modules[spec.name] = old
    spec.loader.exec_module(old)
    check(first['synthetic'] == challenge(old.run) and first['synthetic']['observed_comparisons'] == 1,
          'original failure not reproduced')
    return dict(research_only=True, historical=findings, synthetic=suite(run),
                initial_failure_reproduced=True, updated_watermark=repaired,
                sha256={'Expected.json': REFERENCE_PIN, 'Historical.json': sha256(raw).hexdigest(),
                        'Summary.json': sha256((PILOT/'Summary.json').read_bytes()).hexdigest(),
                        'pilot.py': sha256((PILOT / 'pilot.py').read_bytes()).hexdigest(),
                        **{name: sha256((ROOT / name).read_bytes()).hexdigest() for name in
                           ('Challenge.md', 'Protocol.md', 'source_check.py', 'reference.py',
                            'adversarial.py', 'verify.py', 'watermark.py', 'InitialFailure.json')}})


if __name__ == '__main__':
    result = verify()
    saved = ROOT / 'Checked.json'
    if sys.argv[1:] == ['save']:
        with saved.open('x', encoding='utf-8', newline='\n') as fp:
            fp.write(json.dumps(result, indent=2, sort_keys=True) + '\n')
    elif sys.argv[1:] == ['check']:
        check(json.loads(saved.read_bytes()) == result, 'review evidence changed')
    elif sys.argv[1:]:
        raise SystemExit('expected save, check, or no argument')
    print(json.dumps(result, sort_keys=True, indent=2))
