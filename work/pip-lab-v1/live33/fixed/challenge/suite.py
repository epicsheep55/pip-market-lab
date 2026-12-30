"""Reproduce the archived counterexamples and challenge the pinned offline proposal."""
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def module(relative):
    return runpy.run_path(str(HERE / (relative + '.py')))


def verify():
    lead = module('check')['verify']()
    ref = module('reference/release')['verify']()
    first = module('reference/binding')['verify']()
    panel = module('critic/panel')['verify']()
    matrix = module('critic/matrix')
    moves = module('critic/transition')
    old = moves['verify']()
    order = module('critic/registration')['verify']()
    pins = lead['inputs']
    assert order['pipeline'] == pins['routing/proposal/core/pipeline.py']
    assert order['selector'] == ref['routing'] == pins['routing/select_preview.py']
    assert ref['opportunity'] == pins['opportunity/lead/reference_rate.py']
    # Run the same adverse panel against the exact new selector without editing its archive.
    matrix['verify'].__globals__['VERSIONS'] = {'../../routing/select_preview.py': ref['routing']}
    adverse, = matrix['verify']()['versions'].values()
    selector = module('../routing/select_preview')
    proof = module('../opportunity/lead/reference_rate')
    transitions = moves['test_selector'](selector['reference_options'], proof, review=True)
    assert transitions == old['current']
    assert len(lead['parity']) == 37 and len(lead['positive_amounts']) == 16
    assert len(lead['interrupted']) == 24
    assert len(ref['header_timelines']) == 8 and ref['malformed']['refused'] == 25
    return dict(dispatch=lead, reference=ref, panel=adverse, changes=transitions,
                registration=order, initial_account_checks=panel,
                malformed_before=first['constructed_proofs']['original'])
