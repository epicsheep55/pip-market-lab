"""Check published PIP-20 files against independently prepared critic results."""
import csv, json, math
from collections import Counter
from reconstruct import DIR,HERE,PIN,sha,ts,stamp,six_months,play,ranking,B,START,END

def load(f): return json.loads(f.read_bytes())
def rows(file): return csv.DictReader((DIR/file).read_text().splitlines())
def compare():
    official=load(DIR/'results.json')
    own=load(HERE/'receipt.json')
    paths=load(HERE/'ledgers.json')
    assert official['seal']==own['seal']==PIN
    for file,h in official['digests'].items():
        assert h==sha(DIR/file)
    zones={'all':'full','omit_ZEC':'omit_zec'}
    conditions={'standard':'standard','stress':'stress','lower':'lower',
                'delay_2h':'slow','stop_fill_1pct_worse':'worse_stop','stops_disabled_cadence_only':'no_stop'}
    result={'PIP20_seal':PIN,'verified_inputs':official['digests'],'critic_ledger_hash':sha(HERE/'ledgers.json'),
            'critic_results_hash':sha(HERE/'receipt.json'),'observed_path_checks':0}
    for term,ref in official['reference'].items():
        assert ref['SOL_net']==own['SOL_net'][term] and ref['cash_net']==0
        assert ref['SOL_max_settled_draw']==max(-ref['SOL_net'],0)
    for universe,group in zones.items():
        for title,kind in conditions.items():
            supplied=official['rules' if kind==title else 'sensitivities'][universe][title]
            rebuilt=own['results'][group][kind]
            for k,l in [('net','net'),('ending','wallet'),('closed_positions','n'),
                        ('nonoverlap_history_through_exit','disjoint_feature_to_exit'),
                        ('sole_candidate_entries','one_candidate_entries'),('winners','wins'),('stops','stops'),
                        ('hundredth_close','hundredth_close'),('hundredth_elapsed_hours','100th_elapsed_hours'),
                        ('without_best','without_best'),('ledger_sha256','ledger_sha256')]:
                assert supplied[k]==rebuilt[l],(universe,title,k)
            assert supplied['max_drawdown']['absolute']==rebuilt['dd']
            assert math.isclose(supplied['max_drawdown']['fraction'],rebuilt['dd_fraction'],abs_tol=1e-15)
            for k,l in [('month','monthly'),('asset','assets')]:
                for a,b in [('all','pnl'),('best','best'),('amount','best_amount'),('share_of_net','share_of_net'),
                            ('share_of_positive_group_totals','share_of_positive_groups')]:
                    assert supplied[k][a]==rebuilt[l][b],(universe,title,k,a)
            for k,l in [('rolling_daily','daily'),('rolling_aligned','monthly')]:
                obj=supplied[k]
                weak=obj['worst']
                alt=rebuilt['rolling_six_months'][l]
                assert [weak[key] for key in ('net','start_utc','end_exclusive_utc','closes')]==alt['weakest']
                assert obj['intervals']==alt['count'] and obj['negative']==alt['negative']
            result['observed_path_checks']+=1
    keys=Counter()
    for r in rows('ledgers.csv'):
        key=zones[r['universe']]+'/'+conditions[r['scenario']]
        actual=[int(r['decision']),r['symbol'],int(r['entry']),int(r['exit']),r['reason'],int(r['principal']),
                float(r['price_ratio']),int(r['pnl']),int(r['cash'])]
        assert actual==paths[key][keys[key]]
        keys[key]+=1
    assert keys==Counter({k:len(v) for k,v in paths.items()})
    result['observed_ledger_rows']=sum(keys.values())
    checks=set()
    for r in rows('rolling.csv'):
        key=zones[r['universe']]+'/'+conditions[r['scenario']]
        start,end=ts(r['start']),ts(r['end_exclusive'])
        assert start>=START and end<=END and six_months(start)==end
        vals=[x[7] for x in paths[key] if start<=x[3]<end]
        assert len(vals)==int(r['closes']) and sum(vals)==int(r['pnl'])
        checks.add((key,start))
    assert len(checks)==6*550
    result['daily_rolling_file_rows']=len(checks)
    runs=set()
    choices={'all':ranking,'omit_ZEC':{d:tuple(s for s in v if s!='ZECUSDT') for d,v in ranking.items()}}
    for r in rows('controls.csv'):
        seed=int(r['seed'])
        scope=r['universe']
        assert 0<=seed<256
        ledger,single=play(choices[scope],seed=seed)
        peak=B
        dd=0
        for x in ledger:
            peak=max(peak,x[-1])
            dd=max(dd,peak-x[-1])
        assert [int(r[k]) for k in ('closes','single_candidate','pnl','max_draw')]==[len(ledger),single,sum(x[7] for x in ledger),dd]
        runs.add((scope,seed))
    assert len(runs)==512
    result['control_path_checks']=len(runs)
    result['net_excluding_two_best_no_replacement_posthoc']=sum(sorted(x[7] for x in paths['full/standard'])[:-2])
    (HERE/'comparison.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(result)
if __name__=='__main__':
    compare()
