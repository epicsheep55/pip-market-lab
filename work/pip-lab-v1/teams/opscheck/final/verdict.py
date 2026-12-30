"""Read the two test outputs and require the expected safe result of each scenario."""
from pathlib import Path
import json,hashlib
D=Path(__file__).resolve().parent
def load(name):
    return json.loads((D/name).read_bytes())
main=load('regression.json')
focused=load('focused.json')
expect={}
for name,d in main['scenarios'].items():
    ok=lambda k:d[k]['ok']
    if name=='normal':
        valid=ok('apply') and ok('status') and d['inbox_exact'] and d['both_earlier_bytes_backed_up']
    elif name=='owner_before_apply':
        valid=not ok('apply') and d['intact'] and not d['receipts']['pending']
    elif name=='owner_between_last_read_and_replace':
        valid=not ok('apply') and d['edit_in_any_snapshot'] and d['current_is_exact_edited'] and not ok('finish') and not ok('cancel') and d['unchanged_after_both_commands']
    elif name in ('hard_exit_finish','hard_exit_cancel'):
        valid=not ok('blocked_status') and ok('resume') and d['matched'] and ok('after_status')
    elif name=='hard_exit_edited':
        valid=not ok('finish') and not ok('cancel') and d['unchanged']
    elif name=='hard_exit_missing_proof':
        valid=not ok('finish') and not d['published_both_after_error'] and d['reversed_after_cancel'] and not d['receipts']['pending']
    elif name=='incomplete_pending':
        valid=not ok('interruption') and d['both_originals_intact'] and ok('status') and not d['receipts']['pending']
    elif name=='two_read_only_attempts':
        valid=not ok('first') and not ok('second') and d['second_receipts']['cancelled']==2 and not d['second_receipts']['pending'] and d['both_originals_intact'] and ok('retry_after_unlock') and ok('final_status')
    elif name=='twice_with_broken_vault_link':
        valid=not ok('first') and not ok('second') and d['originals_before_retry'] and ok('retry_after_repair') and ok('status')
    elif name in ('proof_bytes','proof_empty','all_receipts_moved','last_receipt_missing'):
        valid=not ok('status_before') and not ok('apply') and not ok('status_after')
    elif name in ('proof_moved','directory','absent_image','ordinary_missing','empty_base','renamed_view'):
        valid=not ok('apply') and d['intact']
    elif name=='closed_row_lost_proof':
        valid=not ok('status_before') and not ok('apply_with_updated_base') and not d['discontinuity_accepted']
    elif name in ('duplicate','indented_duplicate','uppercase_completed_duplicate'):
        valid=not ok('status')
    elif name in ('crlf_archive','crlf_note'):
        valid=ok('status') and ok('apply')
    elif name=='stale_handoff':
        valid=ok('status') and 'Handoff needs' in d['status']['tail']
    elif name=='spacing_outside_inbox':
        valid=ok('apply') and d['owner_layout_retained']
    elif name=='new_proof_missing_during_recovery':
        valid=not ok('finish') and not d['queue_rewritten_after_error'] and ok('cancel') and d['originals_restored'] and ok('status')
    elif name=='decision_missing_during_recovery':
        valid=ok('finish') and d['receipts']['applied']==7 and not d['receipts']['pending']
    elif name=='format2_accepted_proof':
        valid=not ok('after_content_edit') and not ok('after_truncation') and ok('restored') and d['hash_exact']
    elif name.startswith('decision_'):
        n=int(name[9])
        reason=name[11:]
        if reason=='complete':
            valid=ok('response') and d['state']['applied']==n and not d['state']['pending'] and ok('verification')
        elif reason=='abort':
            valid=ok('response') and d['restored_initial_bytes'] and not d['state']['pending'] and ok('verification')
        else:
            valid=not ok('response') and d['unchanged_since_interruption'] and d['state']['pending'] and d['state']['applied']==n-1
            if reason=='manual_edit':
                valid=valid and not ok('cancel_attempt') and d['still_contains_manual_text']
            else:
                valid=valid and d['restored_by_cancel'] and not d['after_cancel']['pending'] and d['after_cancel']['applied']==n-1
    else:
        raise ValueError(name)
    expect[name]=bool(valid)
summary={'scope':'Synthetic Windows offline tests of local board handoff and evidence recovery. No real board writes.',
    'tested_utc':main['tested_utc'],'copied_suite':main['existing_unit_suite'],
    'general_passed':sum(expect.values()),'general_cases':len(expect),'focused_passed':focused['passed'],
    'focused_cases':len(focused['cases']),'additional_failures':[n for n,ok in expect.items() if not ok],
    'copied_files_identical':main['copied_code']==focused['source'] and main['copied_code_still_current'] and focused['source_unchanged'],
    'cleanup_confirmed':main['fixture_cleanup_confirmed'] and focused['cleanup'],
    'prior_audits_unchanged':focused['prior_evidence_unchanged'] and len(main['unchanged_earlier_audit'])==6,
    'digests':{k:hashlib.sha256((D/k).read_bytes()).hexdigest() for k in ('regression.py','regression.json','focused.py','focused.json','verdict.py')}}
passed=all((main['existing_unit_suite']['ok'],len(expect)==43, all(expect.values()),focused['ok'],summary['copied_files_identical'],summary['cleanup_confirmed'],summary['prior_audits_unchanged']))
summary['verdict']='PASS' if passed else 'FAIL'
(D/'receipt.json').write_bytes((json.dumps(summary,indent=2)+'\n').encode())
print(json.dumps(summary,indent=2))
if not passed: raise SystemExit(1)

