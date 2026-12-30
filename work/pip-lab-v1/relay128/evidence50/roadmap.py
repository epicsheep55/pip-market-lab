"""PIP-436. The only step definitions for this wave, bound to the existing six measures."""
from pathlib import Path
import hashlib
import json
from copy import deepcopy

HERE=Path(__file__).resolve().parent
P=HERE.parents[1]/'progress50'
BRIEF='c061ed2aee4fdee69ab64a9e16c2e91c02fb6ac78d4b50078335b8160d458c50'
SOURCES={
 'steps/Next.json':'302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b',
 'ops/Seventeenth.json':'c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a',
 'ops/Seventeenth.md':'cc632020e22d5f3ea8944052bc80b613de329753e6f2178e3aedefff349f5e0d',
 'evidence/round56/Verification.json':'438d8f869f29b79c0ba33277efa9ad884e79e4de262cfc0ea4dfc3db575f1fb4',
 'evidence/round57/Summary.json':'41a9f0ad8ebece816b1bcc7f8d3590fc1a2ee4577e0c635fca81a4f7919cd68b',
 'evidence/round59/Result.json':'f26dafbbd94ebaa1a60b336964c79238d4c56df31edd2f95d0c211d8562e2375',
 'evidence/round61/Result.json':'a042b68970ef4c02b5f0592d38ba1e2b78ecb27ba61d2da2f45654d080d5b9d7',
 'lookup/README.md':'250e4b7465714a0ee4f2e23484359bf3a285fcab6463879af2863b3ecf373c8b'
}
def insist(ok,label):
    if not ok:
        raise ValueError(label)

def sealed(path,pin):
    raw=path.read_bytes()
    insist(hashlib.sha256(raw).hexdigest()==pin,'source changed '+path.name)
    return raw

# requires is for running these research questions, not a chain of mandatory side studies.
# Credit prerequisites are separate and cumulative in the six step records.
WORK=(
 (436,'evidence50','Maintain the sole assessment','One score with retained evidence and one visible action','Reject a second roadmap, an invented denominator or any automatic increase.'),
 (437,'execution','Check binding of quote and receipt','Matched receipt tests for the same size and legs','A mismatched receipt, unit, venue or timestamp cannot certify a pair.'),
 (438,'costs','Bound a first purchase at $8','Cost limits at the stated profile, kept apart from observed costs','Missing setup, refund assumptions or the wrong size block a cost verdict.'),
 (439,'robustness','Check exposure to one strong week','Seven-day sensitivity on unchanged histories','Do not treat an omitted week as an unseen period or a new executed account.'),
 (440,'ideas','Test one holding rule fixed at entry','One novel duration rule against its unchanged reference','Reject future information, a renamed duplicate or a material timing change.'),
 (441,'routing','Identify safe same-cycle sharing','One job identity rule distinguishing exact, related and conflicting requests','Never share a balance on proximity alone. Preserve source review independence.'),
 (442,'opportunity','Isolate modeled cost relief','Zero-cost sensitivity at fixed purchases and sales','Changing quantities, refusals or dates answers another question.'),
 (443,'validation','Measure shared-month uncertainty','Uncertainty for matched calendar months across fixed holds','Never multiply overlapping observations by the number of scenarios.'),
 (444,'dataset','Check forward eligibility','A dated separation of eligible, seen, overlapping and reserved data','Unproven chronology, overlap or a prior look prevents unseen status.'),
 (445,'visual','Show historical holding times','One read-only comparison of the same saved cases','Do not count UI choices as new rules, activity or independent trials.'),
 (446,'challenge','Challenge purchase timing','One causal timing control against the corresponding original','Reject a control that changes holding policy too or conditions on future returns.'),
)

STEPS=(
 ('Have an independent reviewer confirm the first fresh PumpSwap record with matching evidence, approval from Migration, Rug Guard and Macro Chief, and no veto.',
  'The market requirement is known. No qualifying original was confirmed in the latest 151 checks.',
  'Confirm the original market, then the same 50¢ pair, then costs for that pair. Each needs independent evidence.',
  'Preserve the first failure. A later candidate begins a separate review. Never substitute another size.'),
 ('Freeze one qualifying buy and exit rule, with the order size allowed by the $8 profile.',
  'None of the three fixed holds met every requirement. The 50¢ exercise does not establish a funded size.',
  'Use two matched price histories, at least 100 closes in each long case, gains under both charges and on restart, and the specified benchmarks. Remove the largest sale and coin separately. Each required result must exceed $8.',
  'Keep the failure if one required case fails. A new label, duplicate schedule or favorable average cannot repair it.'),
 ('Trace one previously unseen signal through a rule-timed purchase and sale on paper.',
  'No eligible rule or independently verified forward close is available.',
  'Before entry save the rule, timestamp and eligible source. Reconcile the actual lot, setup, fees and remaining $8 cash through exit. A verified loss also counts.',
  'Retain missing or pending sales with the debit open. An immediate reverse indication is not a scheduled exit.'),
 ('Carry cash forward and count each verified paper close once.',
  'The first eligible close is absent. Every three-day restart sale already occurred in the longer history.',
  'Count the example from step 3 once if eligible. Audit the same rule at 10, 25, 50 and 100 closes, including elapsed time, refusals, open debits and fees.',
  'A changed rule starts a separate series. Do not pool feeds, restarts, fee settings or earlier experiments.'),
 ('Apply the four existing tests to the new record and retain the losing periods.',
  'There is no completed forward series to test.',
  'Beat cash and passive holding after costs and check another period. Separately stay above $8 with $0.0002 extra each way, without the best sale and without the strongest coin.',
  'Report each result. A stress test or a shared-month estimate cannot replace a failed requirement.'),
 ('Leave any pilot decision to the owner after evidence review.',
  'No verified growth case or separate authorization exists.',
  'Show realized net, worst losses, incomplete exits, comparisons and remaining risks. The owner may decline.',
  'No research result, displayed vote or previous authorization grants trading authority.')
)

def build():
    brief=sealed(HERE.parent/'Brief.md',BRIEF).decode()
    recorded={}
    for key,pin in SOURCES.items():
        raw=sealed(P/key,pin)
        recorded[key]=json.loads(raw) if key.endswith('.json') else raw.decode()
    for i,owner,_,_,_ in WORK:
        insist(brief.count('|'+str(i)+'|'+owner+'|')==1,'brief owner '+str(i))
    old=recorded['steps/Next.json']['steps']
    status=recorded['evidence/round57/Summary.json']
    market=recorded['evidence/round59/Result.json']
    capture=recorded['evidence/round56/Verification.json']
    history=recorded['ops/Seventeenth.json']
    ledger=recorded['evidence/round61/Result.json']
    score=[[s['gone'],s['n']] if 'n' in s else None for s in old]
    insist(score==status['steps']==[[1,4],[0,1],[0,1],[0,100],[0,4],None],'six existing measures')
    insist(market['official']['market']==score[0] and market['official']['paper']==score[3],'prior evidence')
    insist(capture['agreed'] and capture['first'] is None and capture['qualified']==[]
           and capture['all']['rows']==151 and capture['exact50']['usable']==0,'market result')
    insist(history['strategy_accepted'] is False and history['all_full_pass']==0 and
           history['step_credit']==history['verified_trades']==capture['official_credit']==0
           and history['live_authority'] is False,'no promotion')
    insist(history['repeated_three_day_sales']==sum(pair['matching_flows'] for pair in ledger['full_vs_restart'].values())==60,'repeats')
    insist('95% of the union' in recorded['lookup/README.md'],'reuse policy')
    steps=[dict(step=i,owner=base['who'],title=base['title'],unit=base['measure'],
                requires=[i-1] if i>1 else [],state='blocked' if i==1 else 'owner_only' if i==6 else 'waiting',
                action=act,blocker=blocker,accept=accept,stop=stop)
           for i,(base,(act,blocker,accept,stop)) in enumerate(zip(old,STEPS,strict=True),1)]
    scopes=[dict(id=n,owner=owner,requires=[],role=role,deliverable=proof,stop=stop) for n,owner,role,proof,stop in WORK]
    evidence=dict(
      prior='progress50/ops/Seventeenth.json',market='progress50/evidence/round56/Verification.json',
      latest_projection={k:capture[k] for k in ('all','exact50','comparison','first')},
      historical_scenarios=dict(holds_hours=[24,48,72],feeds=2,fees=2,starts=2,full=12,restarts=12,
           passed_full=history['all_full_pass'],selected_rules=0,three_day_restart_duplicates=60),
      missing='An independently retained original scan and ballot in first-match order.',
      fastest_offline='Use the mismatched-receipt challenge in 437 once. Its diagnostic result cannot fill the missing market record.',
      action_trigger='Only if a separately authorized retained original becomes available. No capture is scheduled or requested.')
    boundaries=dict(
      prerequisite='All eleven research scopes can run independently. These are conditional handoffs for evidence credit only.',
      step_one=[
       dict(at=1,condition='Identify verified PumpSwap as the required market. This check alone is complete.'),
       dict(at=2,condition='Original order, matching asset and distinct pool, covered migration and market at most 90 seconds old at scan and review, three mandatory approvals and no veto. Preserve earlier rejects.'),
       dict(at=3,condition='Bind unique ordered receipts to the same observation and profile. Buy 500,000 micro-USDC and request the exact positive minimum raw units for sale. Require supported routes, 74 bps, at most 1% impact magnitude, positive sale minimum, at most 12 seconds between requests, each no older than 60 seconds and unexpired.'),
       dict(at=4,condition='Reconcile this pair once. Keep entry including setup and reserved rent at most 62¢. Sale minimum less exit and entry fees must reach 47.5¢ before rent. Assume no refund.')],
      credit_edges=['Diagnostic prices may inform Macro before market approval. They confer no credit.',
       'For credit, independently review the original market before the pair. Use the exact pair from Execution for Costs. Recheck at the allowed funded size before a trial.',
       'Reserve unseen dates before use, with eligibility checked by Dataset. Only after rule freeze can a complete rule-timed sale count once toward the forward series.',
       'An operator must independently confirm any future credit. This packet contains no promotion path.'],
      counts='Research work, team members, twelve scanner votes, historical scenarios and fresh closes have separate denominators. No percentage estimates a chance of profit.')
    dedupe=[
     dict(scopes=[437,438],key='original observation + profile + amount + ordered receipt identities + lot + times',rule='Keep one matched pair. A fee bound never supplies a missing quote. Recheck a new profile separately.'),
     dict(scopes=[439,442,443,445],key='closed release + start + feed + fee + hold + realized schedule',rule='Read the same 24 saved cases once per distinct analysis. A chart, week deletion, overlapping month or hypothetical fee adjustment adds no fresh trial.'),
     dict(scopes=[440,441,446],key='calendar + scope + feed + complete choice tape + decision and entry times + size + fees + stop + sale rule + cash state',rule='Compare before pricing. Return exact duplicates to the original owner. A 95% date-and-coin overlap shares review only. Preserve blanks and refusals. A new exit needs a separate check. Change only timing for the negative control.'),
     dict(scopes=[436,444],key='frozen rule + reserved source and timestamp + unique buy and sale evidence',rule='Count one completed lot once. Neither a fresh label, carried balance, independent check nor a restart creates a new observation.')]
    return dict(task='PIP-436',score=score,verified_trades=0,automatic_credit=False,live_authority=False,
                steps=steps,next_action=steps[0]['action'],scopes=scopes,
                publication=dict(id=447,owner='Operator',requires=list(range(436,447))),checkpoints=[10,25,50,100],
                evidence=evidence,boundaries=boundaries,dedupe=dedupe,checks={})
