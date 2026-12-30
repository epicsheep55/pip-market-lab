"""Verify the dated publication and its evidence without opening the browser."""
import sys, json, re
from hashlib import sha256
from decimal import Decimal as D
from datetime import date
from pathlib import Path

assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site and sys.argv[1:] in (['save'], ['check'])
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
FINAL = HERE/'Release.json'
PIN = '3885795655c3dc38cf70ab0b19b2aa35c2ff35047e10e4d6b24ce1a2fefb0e91'
ROOT = '3c97e699aa444b6bc97b364d6e9e61971255380f126c85e38ff76e123c5e6054'
REF = '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
manifest = {}

def sha(b):
    return sha256(b).hexdigest()

def read(path, expected=None):
    f = (HERE/path).resolve()
    assert f.is_relative_to(LAB) and f.is_file() and f != FINAL, path
    raw = f.read_bytes()
    tag = f.relative_to(LAB).as_posix()
    assert manifest.setdefault(tag,sha(raw)) == sha(raw)
    assert expected is None or manifest[tag] == expected, tag
    return raw

def doc(path, expected=None):
    return json.loads(read(path,expected))

def usd(number):
    return '$'+format(abs(D(number)),',.2f')

def pct(number):
    return f'{D(number):+.2f}%'.replace('-', '−')

read('../../multi_asset/Adjusted.csv',REF)
results = doc('primary/Results.json',ROOT)
assert results['source_sha256'] == REF and results['as_of'] == '2026-07-17'
assert results['instruments'] == 24 and results['sessions'] == 2902
sealed = doc('Seal.json',results['seal'])
for name,digest in sealed['preflight']['files'].items():
    read(name,digest)
primary = {k:doc('primary/'+k,h) for k,h in results['digests'].items()}
study = primary['Study.json']
assert study['coverage']['full_months'] == 125 and not study['coverage']['withheld_paths']
assert study['assessment']['simulation_check']=='failed'
assert not study['coverage']['incomplete']['scored']
assert all(c['rolling_years']==114 and not c['rolling_years_at_goal']
           for v in study['summaries'].values() for c in v.values())
page = read('Market.html',PIN)
assert page == read('Preview-3885795655c3.html',PIN)
render = doc('Preview-3885795655c3.json')
assert render['sha256']==PIN and not render['mock']
for k,h in render['inputs'].items():
    read(LAB/k,h)

prior = doc('independent/Final.json','5df745656129533512e934da7d22a08e77747dd8ff4b7bfdabc94f13afb88a81')
assert prior['primary']==ROOT and prior['values']==38435
for k,h in prior['files'].items():
    read('independent/'+k,h)
supplement = doc('close_review/Final.json','4f58d9ebf206230ecde8eb1c549e98116f759e9745ea7afb8242d83acce45b28')
read('close_review/check_final.py',supplement['script'])
assert supplement['review']==PIN and supplement['only_checked_text_changes']
original = doc('close_review/Check.json',supplement['previous_check'])
read('close_review/check.py',original['checker_sha256'])
for k,h in original['sha256'].items():
    read(k,h)
assert original['attribution_numbers']==89

browser={}
for name,mode in [('HistoricalB','preview'), ('Published','release')]:
    folder = 'market_review/'+name+'/'
    a = doc(folder+'Result.json')
    assert a['mode']==mode and a['digest']==PIN and a['receipt']==ROOT
    assert a['stage']=='full' and a['pass'] and not (a['issues'] or a['browserErrors'] or a['blocked'])
    assert len({x['width'] for x in a['views']})==50 and a['combinations']==135 and a['checks']==36343
    assert len(a['keyboard'])==3 and len(a['anchors'])==9 and not a['reducedInput']
    assert all(not x['issues'] and x['scrollWidth']==x['width'] for x in a['views'])
    for k,h in a['source'].items():
        read('market_review/'+k,h)
    for shot in a['images']:
        read(folder+shot['file'],shot['sha256'])
    browser[name]=dict(widths=len(a['views']),combinations=a['combinations'],assertions=a['checks'],
                       browser=a['browser'],blocked=a['blocked'],errors=a['browserErrors'])

article = read('README.md').decode('utf8')
links = 0
for name in ('README.md','market_review/README.md','close_review/README.md','independent/Review.md'):
    for href in re.findall(r'\]\(([^)]+)\)',read(name).decode('utf8')):
        file,_,anchor = href.partition('#')
        target = (HERE/name).parent.joinpath(file).resolve()
        assert target.is_relative_to(LAB)
        if target != FINAL:
            b = read(target)
            assert not anchor or f'id="{anchor}"'.encode() in b
        links += 1

rows = 0
def row(*fields):
    global rows
    needle = ' | '.join(map(str,fields))+' |'
    assert needle in article, needle
    rows += 1

for s in primary['Scan.json']['instruments']:
    if s['ticker'] in {'SPY','QQQ','IWM','NVDA','GOOGL'}:
        row(*(pct(s[f'return_{t}_pct']) for t in (21,63,252)))
for k,label in [('breadth','Trend + sectors'), ('trend','Trend alone'), ('passive','Hold SPY'), ('cash','Hold cash')]:
    a = study['summaries']['standard'][k]
    p = a['all']
    risk = next(x['with_entry']['max_pct'] for x in primary['DailyRisk.json']['paths']
                if x['strategy']==k and x['cost']=='standard')
    row(label,usd(p['ending_cash']),usd(p['monthly_average']),p['months_at_goal'],
        p['losing_months'],p['sales'], f'{D(risk):.2f}%')
    row(label,*(usd(a[t]['net']) for t in ('first_year','following','last_year')))
for k,label in [('low','$0.35 plus 0.01%'),('standard','$1 plus 0.05%'),('stress','$1 plus 0.20%')]:
    p=study['summaries'][k]
    row(label,usd(p['breadth']['all']['ending_cash']),usd(p['breadth']['all']['monthly_average']),
        usd(p['omit_best']['all']['ending_cash']))
why = doc('Attribution.json')['comparisons']['trend_breadth']
for m in why['months']:
    row(date.fromisoformat(m['period']+'-01').strftime('%B %Y'),m['sectors_above_200'],pct(m['gross_pct']))
for field in ('gap_net','gap_gross','gap_due_to_total_cost_effect','gap_due_to_charges_only'):
    assert usd(why[field]) in article
assert rows==21 and pct(why['pct']) in article
read('verify_release.py')
payload=dict(task='PIP-233',published=PIN,source=REF,as_of=results['as_of'],economic_result='failed',
             independent_checks=prior['values'],attribution_comparisons=original['attribution_numbers'],
             browser=browser,article_table_rows=rows,links=links,inputs=manifest)
encoded = (json.dumps(payload,sort_keys=True,indent=2)+'\n').encode()
if sys.argv[1]=='save':
    with FINAL.open('xb') as f:
        f.write(encoded)
assert FINAL.read_bytes()==encoded
print('PIP-233 verified',sha(encoded),len(manifest),'files',links,'links',rows,'table rows')
