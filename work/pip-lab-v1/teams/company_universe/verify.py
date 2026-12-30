"""Check the PIP-257 handoff without requesting prices or changing research files."""
import csv
import io
import json
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import study as s


def digest(name):
    return s.sha(s.read(s.HERE / name))


def load(name):
    return json.loads(s.read(s.HERE / name))


def doc_links(root):
    links = re.findall(r'\[[^\]]*\]\(([^)]+)\)',s.read(s.HERE/root).decode('utf8'))
    for link in links:
        assert '://' not in link
        dest = ((s.HERE/root).parent/link.split('#')[0]).resolve()
        assert dest.is_relative_to(s.LAB) and dest.exists(), (root,link)
    return len(links)


def compile_handoff():
    verify = load('results/Evidence.json')
    summary = load('results/Summary.json')
    ledger = load('results/Breakdown.json')
    match = load('independent/Match.json')
    checks = load('independent/Confirmed.json')
    extended = load('independent/Extension.json')
    rebuilt = load('independent/Rebuilt.json')
    attribution = load('independent/Attribution.json')
    assert s.check()==load('Seal.json')['files']
    assert digest('Seal.json')==verify['seal']
    assert digest('results/Evidence.json')==summary['evidence_sha256']==match['pip257']['receipt']==extended['observed']
    assert digest('results/Breakdown.json')==checks['lead']
    assert digest('independent/Attribution.json')==checks['reviewer']
    assert digest('independent/Rebuilt.json')==match['rebuilt']==attribution['rebuild']
    assert digest('independent/Plan.md')==rebuilt['review_plan']
    assert digest('Plan.md')==rebuilt['lead_plan']==load('Freeze.json')['plan_sha256']
    assert digest('Breakdown.md')==ledger['source']['plan_sha256']==attribution['plan']
    for name,sha in verify['csv_sha256'].items():
        assert digest(f'results/{name}.csv')==sha
    for name,sha in rebuilt['outputs'].items():
        assert digest(f'independent/{name}.csv')==sha
    for name,sha in load('results/Derived.json').items():
        path = name if name.endswith('.py') else 'results/'+name+('.json' if name=='Summary' else '.csv')
        assert digest(path)==sha
    for file,obj in [('breakdown.py',ledger),('independent/confirm.py',checks),
                     ('independent/attribution.py',attribution),('independent/match.py',match),
                     ('independent/rebuild.py',rebuilt)]:
        assert digest(file)==obj['code']
    for name,sha in extended['code'].items():
        assert digest('independent/'+name)==sha
    assert checks['mismatches']==match['pip257']['mismatches']==match['pip246']['mismatches']==extended['mismatches']==0
    for name,count in (match['pip257']['counts']|extended['counts']).items():
        assert verify['counts'][name]==count
    assert checks['years']==len(ledger['annual'])==66 and checks['ticker_effects']==294
    assert checks['small']['cash']==ledger['checks']['small_cash']==8 and checks['small']['buys']==0
    gap=ledger['gaps']['standard']
    assert len(gap['wide_led_at_month_end'])==9 and gap['wide_led_at_month_end']==attribution['wide_ahead']
    for key in ('dec_2025','jun_2026'):
        assert abs(gap[key]-attribution['gap_'+key])<1e-5
    choices=summary['alternatives']
    account=choices['wide']
    first=account['periods']['retain'][0]
    rows=list(csv.DictReader(io.StringIO(s.read(s.OUT/'Annual.csv').decode('ascii'))))
    assert len(rows)==11 and rows[-1]['months']=='6' and not rows[-1]['wide']
    report=s.read(s.HERE/'README.md').decode('utf8')
    for row in rows:
        assert row['top']+', '+row['second'] in report
        assert f"${float(row['carried_end']):,.0f}" in report
    for number in [gap['dec_2025'],gap['jun_2026'],gap['last_six'],first['net'],account['paid'],account['after_pay']]:
        assert f'${number:,.2f}' in report
    checked_links=sum(doc_links(name) for name in ['Plan.md','README.md','independent/Plan.md','independent/Review.md'])
    files = {p.relative_to(s.HERE).as_posix():s.sha(s.read(p)) for p in sorted(s.HERE.rglob('*'))
             if p.is_file() and p.name!='Handoff.json' and p.suffix in {'.json','.py','.md','.csv'}}
    return dict(study='PIP-257',owner='company_universe',reviewer='independent',contributors=2,links=checked_links,
                scope='Local retrospective only. Current ticker survivors. No historical index or trading authority.',
                main_accounts=verify['counts']['Accounts'],monthly=verify['counts']['Months'],review_mismatches=0,
                chronology='Jan 2016 through Jun 2026',principal=40000,
                standard_retained={k:r['standard'] for k,r in choices.items()},
                wide_minus_eight_dec2025=round(gap['dec_2025'],2),wide_minus_eight_jun2026=round(gap['jun_2026'],2),
                wide_led_months=len(gap['wide_led_at_month_end']),initial_year_end=first['ends'],
                annual_starts=115,annual_hits=account['annual_hits'],annual_best=account['best_cash'],
                annual_worst=account['worst_cash'],peak_decline_pct=account['drawdown_pct'],
                active_closures=account['full_exits'],paid=account['paid'],after_pay=account['after_pay'],
                full_payouts=account['full_payouts'],tiny_purchases=checks['small']['buys'],
                next='Require a dated roster with exits, permanent identities and unseen dates.',sha256=files)


if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2]==(3,12)
    handoff=compile_handoff()
    print('Verified',len(handoff['sha256']),'files and',handoff['links'],'links')
    print(s.save(s.HERE/'Handoff.json',s.pack(handoff)))
