"""Locally constructed pool examples. No observations from the study."""
from path_choice_release import *
from affordability_test import sample,seal

def check():
    def build(unavailable=False):
        frames=[sample(k,bool(i%2))for i,k in enumerate(NEEDED)]
        if unavailable:
            for frame in frames:
                if frame['slot'].endswith('b'):
                    frame['pools']={k:dict(ok=False,why='synthetic unsupported')for k in frame['pools']}
        return [seal(v['slot'],v)for v in frames]
    valid=build()
    original=final_rows(valid)
    absent=final_rows(build(True))
    assert original['opening_digest']==absent['opening_digest']
    assert original['opening_source_digest']==absent['opening_source_digest']
    assert original['included_receipts']!=absent['included_receipts']
    assert original['cases']['common']['support']==absent['cases']['common']['support']
    assert absent['path_coverage'].get('timed_priced_after_buy',0)==0
    assert original['path_coverage']['timed_priced_after_buy']>0
    count=0
    for seq in (valid[1:],valid[:-1],valid+[valid[0]],valid[::-1]):
        try:final_rows(seq)
        except ValueError:count+=1
    assert count==4
    return dict(window_checks=len(NEEDED),changed_endings=7,unsupported_envelopes=count)

if __name__=='__main__':print(check())
