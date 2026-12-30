"""Negative controls run on copies in memory only. No changes to the records on disk."""
from copy import deepcopy
from pathlib import Path
import runpy
from unittest.mock import patch
from hashlib import sha256

HERE=Path(__file__).resolve().parent

def verify():
    local=runpy.run_path(str(HERE/'custody.py'))
    critic=runpy.run_path(str(HERE/'critic/verify.py'))
    record=local['read']('first/Research.json')
    source=local['chain']()
    rejected=[]
    def detect(name,fn):
        try:fn()
        except (ValueError,AssertionError):
            rejected.append(name)
            return
        raise AssertionError('missed negative control '+name)
    def reconcile(change):
        data=deepcopy(source)
        change(data)
        # Simulate a structurally re-linked input to test the independent semantic checks.
        parent=local['PINS']['first/Research.json']
        for n in range(0,12,4):
            fake=dict(previous=parent,events=data['events'][n:n+4])
            parent=sha256(local['canonical'](fake)).hexdigest()
        data['end']=parent
        def memory(name,expected):
            assert name in ('Research.json','Discovery.json')
            return record if name=='Research.json' else data
        with patch.dict(critic['verify'].__globals__,sealed=memory):
            return critic['verify']()
    assert reconcile(lambda d:None)==critic['verify']()
    checks={
        'rejection':lambda d:d['rejections'].update(scope_or_time=1),
        'extra_quote':lambda d:(d['activity'].update(dex_quotes=37),d['http'].update(dex_quotes_200=37)),
        'extra_scope':lambda d:(d['activity'].update(entry=1),d['http'].update(entry_200=1)),
        'invalid_identity':lambda d:d['events'][0]['health'].update(invalid=1),
        'end_at_limit':lambda d:d['events'][-1].update(finish_us=record['until_us']),
        'early_clock':lambda d:d['events'][1].update(start_ns=d['events'][0]['start_ns']+29_999_999_999),
        'boolean_count':lambda d:d['events'][0].update(edges=False),
        'missed_leader':lambda d:d['events'][0]['chosen'].reverse(),
        'clock_rollback':lambda d:d['events'][0].update(finish_ns=d['events'][0]['start_ns']-1)
    }
    for name,change in checks.items():
        detect(name,lambda:reconcile(change))
    detect('duplicate_json_key',lambda:local['parse']('{"edges":0,"edges":1}'))
    detect('floating_counter',lambda:local['parse']('{"edges":0.0}'))
    # Expanding the active window of the sole outsider to screen seven defeats the relaxed proof.
    variant=deepcopy(source['events'])
    row=next(r for r in variant[6]['rows'] if r['coin']==38)
    assert row['tier']==0 and row['canonical']
    row['tier']=2
    detect('outside_active_at_open_slot',lambda:local['independent_bound'](variant))
    assert local['chain']()==source
    return dict(baseline_accepted=True,negative_controls=rejected)
