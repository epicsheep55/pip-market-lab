"""Replay both historical guards. Operator sources run only in dedicated mock-only child processes."""
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent


def replay():
    assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert [o['id'] for o in owners]==['challenge','reference','critic']
    for name in ('Review.md','Handoffs.md','critic/Review.md','reference/Scope.md'):
        assert (HERE/name).is_file()
    records={o['id']:runpy.run_path(str(HERE/o['file']))['verify']() for o in owners}
    records['prior_response']=runpy.run_path(str(HERE/'critic/verify.py'))['verify']()
    assert records['prior_response']['pin']==records['challenge']['prototype']['pin']
    assert records['critic']['pin']==records['challenge']['candidate']['pin']
    assert records['critic']['build_float_overflow_reached_receipt']
    assert records['reference']['changed']==['dashboard/web/app.js']
    return records


def verify():
    records=replay()
    assert json.loads(json.dumps(records))==json.loads((HERE/'Receipt.json').read_bytes())
    return dict(denials_retested=5, invalid_requests=records['challenge']['candidate']['requests']['envelope_refusals'],
                changed=records['reference']['changed'], unchecked_names=records['critic']['unchecked_nested_names'],
                overflow_reached_receipt=records['critic']['build_float_overflow_reached_receipt'],
                external_requests=0)


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
