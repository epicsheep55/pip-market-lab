"""After scoring, match two implementations and format all 48 comparisons."""
from pathlib import Path
from fractions import Fraction
from decimal import Decimal
from collections import Counter
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import method as m
import trial

FREEZE='2d26644552053cf8d41c3849d2b891c890f400926b697d007a090da3760aac11'
COVERAGE='bf4b2934ea47b6ecf3e85fd6c4a03f66b26eb0d7c1c2d4baae5c67fdcb620fef'
RESULT='4b1efdc07f9349926a93bdb2a780ac76aeb283cfa1b9ca38b09fc831cec29ef7'
SECOND='c53252ca80d33f4365d14f1187a9eb9f3409f980cfed4af60aa2ea4a7acd0254'
MASK='5615513486cb806ddd1eb9f517860edf58dc540d00c1dcffcc7572d9a47313ae'


def equal(left,right):
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys()==right.keys() and all(equal(left[k],right[k]) for k in left)
    if type(left) is list:
        return len(left)==len(right) and all(equal(x,y) for x,y in zip(left,right,strict=True))
    return left==right


def usd(n):
    if n is None:
        return 'Unknown'
    if isinstance(n,list):
        return f'{Decimal(n[0])/Decimal(n[1])/1000000:.6f}'
    return f'{Decimal(n)/1000000:.6f}'


def summary(pathdata,decisions):
    source=m.manifest()
    names=json.loads(m.verified(m.LAB/'protocol.json',m.SOURCE))['data']['arms']
    lines=['# PIP-146 | All original accounts',
           'Each row is a separate $8 illustration. Amounts show dollar changes after both fees, rounded to six decimals. Cash changes by zero. Decisions keep the original times and tickets. Random comparisons use exact fractions before rounding. [Exact data](Results.json) · [Definitions](Plan.md) · [Findings](README.md)',
           'Kept and sold count only priced sales, including priced prefixes of unresolved paths. Gaps count missing historical windows. The five unresolved final purchases were admitted in addition to those numbers. Missing stress matches count retained, priced standard sales that lacked an identical stressed ticket.',
           'Matched random keeps the same number in each decision month and asset. Unmatched random keeps the same total across all usable tickets. Mixed counts groups in which some tickets passed and some failed. The benchmark column shows a single SOL purchase. Without best removes only a positive winner.']
    for phase in ('validation','later'):
        for basket in ('majors','solana'):
            rows=[(k,v)for k,v in pathdata.items() if k.startswith(basket+'/') and k.endswith('/'+phase)]
            j=1 if phase=='validation' else 2
            begin,end=m.PERIODS[basket][j:j+2]
            lines.append('## '+phase.title()+' · '+basket.title()+' · '+begin+' through the month before '+end)
            table=['| Rule | Sold | Kept | Below | Gaps | Original | Usable | Kept net | Matched random | Unmatched random | Mixed / groups | SOL | Without best | Stress | Missing stress matches |',
                   '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
            for k,v in rows:
                number=int(k.split('/')[1])
                vals=[f'{number}. {names[number-1]}', v['original_sales'],v['retained'],
                      v['below'],v['unavailable'],usd(v['original']),usd(v['usable_net']),usd(v['net']),
                      usd(v['random']),usd(v['unstratified']),f"{v['mixed']} / {v['groups']}",
                      usd(v['hold_sol']),usd(v['without_best']),usd(v['stress']),v['stress_unmatched']]
                table.append('| '+' | '.join(map(str,vals))+' |')
            lines.append('\n'.join(table))
    path=m.HERE/'Paths.md'
    content=('\n\n'.join(lines)+'\n').encode('utf8')
    if not path.exists():
        with path.open('xb') as f:
            f.write(content)
    m.need(path.read_bytes()==content,'detail report changed')


def run():
    m.environment()
    h,_=trial.score(FREEZE,COVERAGE)
    m.need(h==RESULT,'score reproduction')
    first=json.loads(m.verified(m.HERE/'Results.json',RESULT))
    second=json.loads(m.verified(m.HERE/'review'/'Totals.json',SECOND))
    paths=first['paths']
    m.need(paths.keys()==second.keys(),'paths')
    decisions=json.loads(m.verified(m.HERE/'Masks.json',MASK))
    others=json.loads(m.verified(m.HERE/'review'/'Masks.json',MASK))
    m.need(equal(decisions,others),'different decision')
    matcher=Counter()
    nonmatches=Counter()
    mutations=0
    for label,_,_,standard,stress in m.schedules(m.manifest()):
        own=paths[label]
        peer=second[label]
        common={k:own[k] for k in own.keys()&peer.keys()}
        sales=[t for t,k in zip(standard['trades'],decisions[label][:standard['n']],strict=True)
               if k=='retained']
        common.update(positive=own['retained_signs']['positive'],kept_negative=own['retained_signs']['negative'],
                      skipped_negative=own['skipped_signs']['negative'],skipped_negative_usable=own['below_signs']['negative'],
                      kept_symbols=dict(Counter(t[1] for t in sales)),
                      strongest=None if own['net'] is None else own['net']-own['without_best'],
                      all_kept=own['all_in'],all_skipped=own['all_out'],eligible=own['window_pass'],
                      beaten_all_controls=all(own['beats'].values()))
        m.need(equal(common,peer),'review disagreement '+label+' '+str([k for k in common if common[k]!=peer.get(k)]))
        for k,value in common.items():
            bad={**common,k:0 if value is None else None}
            m.need(not equal(bad,peer),'undetected edit')
            mutations+=1
        for trade in sales:
            alternatives=[t for t in stress['trades'] if trade[:5]==t[:5]]
            m.need(len(alternatives)<=1,'duplicate stress timestamp')
            if not alternatives:
                nonmatches['no_matching_record']+=1
            elif alternatives[0][5]!=trade[5]:
                nonmatches['different_principal']+=1
            else:
                matcher[standard['phase']]+=1
    summary(paths,decisions)
    result=dict(method_hash=FREEZE,score_hash=RESULT,review_hash=SECOND,
                decision_lists_sha256=MASK,independent_check_code=m.hash_file(Path(__file__)),
                matched_paths=len(paths),matching_decisions=sum(map(len,decisions.values())),
                matched_fields_per_path=len(next(iter(second.values()))),
                changes_detected=mutations,exact_stress_matches=dict(matcher),
                unmatched_stress_explanations=dict(nonmatches),
                passed_both_windows=sum(x['passes_without_sale_floor']for x in first['joint'].values()),
                eligible=sum(x['eligible'] for x in first['joint'].values()))
    print(m.save('Reconciliation.json',result))
    print(json.dumps(result))


if __name__=='__main__':
    run()
