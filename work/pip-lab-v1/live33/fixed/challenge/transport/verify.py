"""Recheck staged sources, offline controls and independent expected results."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
PINS = {
    'opportunity/discovery/discover.py':'97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c',
    'execution/screen/public_safety.py':'ceee0623ace45761eb628b97aa8680a718efeb8b6d1957b6d76cbad66c3af6c9',
    'robustness/observations/public_observations.py':'6a56de246f8459e4e9c18c816b0e314fae08a356cba31c6ae30113f6478152c8',
    'routing/control/dispatcher.py':'0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9',
    'dataset/field/collector.py':'205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e',
    'evidence50/protocol/Protocol.md':'281ac7f9d9c6f324f4a55b1232d7e61abae8be82e54e243eca23ed114fd8990e',
    'operator/trial02.json':'e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04',
}


def replay():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3,12)):
        raise RuntimeError('Use Python 3.12 -B -I -S with assertions enabled')
    owners = json.loads((HERE/'Owners.json').read_bytes())
    assert [r['id'] for r in owners] == ['challenge','reference','critic']
    for doc in ['Review.md','Handoffs.md','critic/Review.md','reference/Fence.md']:
        assert (HERE / doc).is_file()
    for name,pin in PINS.items():
        path = FIXED / name
        assert path.resolve()==path and sha256(path.read_bytes()).hexdigest()==pin, name
    cases = {o['id']:o['file'] for o in owners}
    cases.update(selectors='reference/selectors.py', envelope='envelope.py', assignment='commit.py')
    results = {name:runpy.run_path(str(HERE/file))['replay' if name=='envelope' else 'verify']()
               for name,file in cases.items()}
    assert results['critic']['hidden_order_marker_missed']
    assert results['reference']['preliminary_cookie_jar_passed']
    assert results['challenge']['at_seven_seconds_age']['prebuffered_stream'][-1]
    assert not results['challenge']['at_seven_seconds_age']['native_stream'][-1]
    return dict(sources=PINS, checks=results, external_requests=0, operator_fence_evaluated=False)


def verify():
    result = replay()
    assert json.loads(json.dumps(result)) == json.loads((HERE / 'Receipt.json').read_bytes())
    return dict(independent_cases=result['checks']['envelope'],
                quote_mutations=result['checks']['critic']['negative_query_checks'],
                rpc_mutations=result['checks']['reference']['synthetic_rpc_denials'],
                operator_fence_evaluated=False, external_requests=0)


if __name__ == '__main__':
    print(json.dumps(verify(),sort_keys=True))
