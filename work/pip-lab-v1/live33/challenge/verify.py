"""PIP-470 read-only comparison. Python 3.12 -B -I -S from the lab root."""
from pathlib import Path
from hashlib import sha256
from decimal import Decimal as D
import re,json,sys,runpy

ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[1]
PIN='e5f7af75dec246dd8b4a7ce26af0275c3717b9825141e12fb18a439a6f081b43'

def run(name):
    return runpy.run_path(str(ROOT/(name+'.py')))

def worker(name):
    return run(name)['verify']()

def proofs():
    record=(ROOT/'Release.json').read_bytes()
    assert sha256(record).hexdigest()==PIN
    pins=json.loads(record)
    for file,h in pins.items():
        p=ROOT/file
        assert p==p.resolve() and p.is_relative_to(ROOT) and sha256(p.read_bytes()).hexdigest()==h,file
        if p.suffix=='.md':
            for ref in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
                target=(p.parent/ref).resolve()
                assert target.is_relative_to(LAB) and target.is_file(),ref
    roster=json.loads((ROOT/'Owners.json').read_bytes())
    assert {r['id'] for r in roster}=={'challenge','reference','critic'}
    assert len(roster)==len({r['task'] for r in roster})==len({r['file'] for r in roster})==3
    assert all(r['file'] in pins and r['task'] for r in roster)

def evidence():
    # Regenerate from immutable exposed inputs. No output flag is enabled.
    original,diagonal=run('diagonal')['diagonal']()
    assert original=='173e71abb9db9710fe2dd3d09e51d9b4f729201587551d13ff6b9b99954c875a'
    sealed,cross=run('cross')['blind']()
    assert sealed=='546717b8b5006afae58199d456c4ddd54ece8002b1c56d770e980d2fec1ef82d'
    assert len(cross)==len(diagonal)==8 and cross.keys().isdisjoint(diagonal)
    receipt,doc=run('contrast')['contrast']()
    assert receipt=='0ef03d429a6fc813e37d69f2215272587c6fb7fc72715c3629d0064ea78d00a6'
    review=(ROOT/'Review.md').read_text(encoding='utf-8')
    for cell in doc['cases']:
        w,m=cell['window'],cell['micro']
        vals=cell['changes_usd']
        signs=cell['signs']
        assert signs['signal']==['positive']*2 and not signs['signal_tie']
        assert signs['execution_reversal']==(w=='restart') and not signs['execution_tie']
        assert signs['no_asset']==['positive','positive','negative','negative']
        assert signs['passive']==['positive']*4
        def cents(name):
            return format(100*D(vals[name]),'.4f').replace('-','−')
        line=[w.title(),'Extra' if m=='200' else 'Base',
              cents('signal_k')+' / '+cents('signal_b'),cents('execution_k')+' / '+cents('execution_b'),
              cents('signal_average'),cents('execution_average'),cents('diagonal')]
        assert '| '+' | '.join(line)+' |' in review
        assert cents('interaction')+'¢' in review
    return doc

def challenges():
    bounds=worker('reference/boundaries')
    assert len(bounds['rejected'])==6 and not bounds['summary_blind_spot']['event_matches']
    stops=worker('reference/cross_stops')
    assert not stops['eligibility_changes'] and len(stops['exit_changes'])==6 and stops['unique_changed_dates']==2
    assert sum(stops['matched_statuses'].values())==9744
    lots=worker('reference/units')
    assert lots['totals']['matched']==564 and lots['totals']['changed_units']==57 and lots['totals']['changed_debit']==544
    assert lots['distinct_decision_symbol']['matched']==163
    assert worker('critic/check')['synthetic_accounts']==40
    danger=worker('critic/inputs')
    assert danger['checks']==26 and danger['equal_coverage_after_altered_hold']
    assert danger['parser_accepts']==['duplicate_low_header','extra_unlabelled_value']
    grids=worker('critic/signs')
    assert (grids['synthetic_grids'],grids['invalid_grids_withheld'])==(70,20)
    independent=worker('critic/verdict')
    assert independent['strictly_above']==dict(cash=12,daily=12,passive=16,all_three=8)
    assert independent['wrong_signal_controls']==dict(wrong_amounts=16,changed_signs=0)
    identity=worker('reference/identity')
    assert (identity['field_changes_detected'],identity['key_changes_rejected'],identity['notation_checks'])==(10,8,2)
    fmt=worker('critic/schema')
    assert (fmt['valid'],fmt['rejected'],fmt['ambiguous_accepted'])==(1,8,0)
    return independent

def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and
            sys.flags.isolated and sys.dont_write_bytecode):
        raise RuntimeError('Run Python 3.12 -B -I -S')
    proofs()
    doc=evidence()
    audit=challenges()
    for c in doc['cases']:
        other=audit['groups'][c['window']+'/'+c['micro']]
        syms={'positive':'+','negative':'-','tie':'0'}
        for field,benchmark in [('start','cash'),('control','daily'),('passive','passive')]:
            assert ''.join(syms[x] for x in c['signs'][field])==other['benchmark_signs'][benchmark]
        for field in ('signal','execution'):
            assert ''.join(syms[x] for x in c['signs'][field])==other['pairwise_cash_signs'][field]
    return dict(id='PIP-470',independently_matched=16,crossed_sales=564,original_sales=564,
                exit_time_changes=6,signal_reversals=0,execution_reversals=2,
                missing=0,unresolved=0,fresh_sales=0,decision='HOLD')

if __name__=='__main__':
    assert sys.argv[1:]==[]
    print(json.dumps(verify(),sort_keys=True))
