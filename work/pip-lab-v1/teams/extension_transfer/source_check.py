"""Bind the separate archive audit to the exact sealed replay and verify denominators."""
import csv
import json
from pathlib import Path
from handoff import main as reconcile
from seal import HERE, check, digest, record


def verify():
    upstream = HERE.parent/'sector_inputs'/'Audit.json'
    sha = digest(upstream)
    check(sha=='aea65e8c53036272e1e08e5fab3685c652827d80dad27466321e9b6e0a7ab5f9','upstream version')
    audit = json.loads(upstream.read_bytes())
    check(audit['verdict']=='matched','source review')
    handoff = record(HERE/'handoff.json',reconcile())
    check(handoff=='68d8d57e6f7f5cf01508f5f5cb069ff873af332c6d1acc8302c77c3e036dfd07','handoff')
    source = HERE.parents[1]/'sectors'
    evidence = json.loads((source/'Prepared.json').read_bytes())
    expected = audit['release_sha256']
    check(expected['Prepared.json']==digest(source/'Prepared.json')
          and expected['Downloads.json']==evidence['downloads']
          and expected['Source-design.json']==evidence['source'], 'release hashes')
    cases = json.loads((HERE/'results'/'receipt.json').read_bytes())['sealed']['inputs']
    with (HERE/'results'/'coverage.csv').open(encoding='ascii',newline='') as f:
        coverage = {(r['group'],r['window'],r['symbol']):r for r in csv.DictReader(f)}
    totals = {}
    active = present = absent = 0
    for group in ['next','upper']:
        file = group+'.csv'
        check(expected[file] == cases[file]['sha256'] == evidence['groups'][group]['sha256'],'tape hashes')
        info = audit['groups'][group]
        total = info['totals']
        for sym,values in info['coverage'].items():
            for source_name, local_name in [('hours','hours'), ('missing_hours','missing'), ('active','usable')]:
                get = lambda w: int(coverage[group,w,sym][local_name])
                check(get('full') == get('early')+get('late'), 'period identity')
                check(values[source_name] == get('warmup')+get('full'), 'audit denominator')
        check(total['active'] == cases[file]['rows'], 'ordered row count')
        check(total['missing_hours']==total['missing_file_hours']+total['unreported_hours_in_files']
              +total['dropped'], 'missing rows')
        totals[group] = dict(usable=total['active'], unavailable=total['missing_hours'],
                             missing_warmup=int(coverage[group,'warmup','ALL']['missing']),
                             missing_scored=int(coverage[group,'full','ALL']['missing']))
        active += total['active']
        present += total['files']
        absent += total['missing_months']
    check(present==audit['present_pairs_rehashed'] and absent==audit['absent_checksum_404s']
          and present+absent==audit['planned_slots'], 'archives')
    return dict(replay_handoff=handoff, upstream_audit=sha, source_check=digest(HERE/'source_check.py'),
                slots=present+absent, archive_pairs=present, absent_checksum_responses=absent,
                rows_including_warmup=active, groups=totals, upstream_limits=audit['limits'])


if __name__=='__main__':
    print(record(HERE/'source_check.json',verify(),True))
