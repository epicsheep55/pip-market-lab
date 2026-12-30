"""PIP-460 integrated fictional evidence verdict. This has no public intake or writer."""
from pathlib import Path
from runpy import run_path

D=Path(__file__).resolve().parent
STUDY=run_path(str(D/'matrix.py'))
OPENING=run_path(str(D/'controls/opening.py'))
EMPTY=dict(state='unknown',protected_debit=None,settled_net=None)

def assess(case):
    base=STUDY['assess'](case)
    stage=base['stage']
    output=dict(base,close_state='withheld',terms=EMPTY.copy(),approved_scan_example=stage>=2,
            paired_receipts_example=stage>=3,complete_cost_example=stage>=4,
            diagnostic_only=True,actual_source_authenticated=False)
    if stage==4:
        position=OPENING['assess'](case.get('paper'))
        output.update(close_state=position['close_state'],terms=position['terms'])
    # Earlier observations, probe results and manually supplied statuses cannot
    # turn a coherent fictional example into independently retained evidence.
    return output
