"""Check the published PIP-428 bars directly against separate saved ledgers."""
from collections import Counter
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
import json, io, csv, hashlib, sys

H = Path(__file__).resolve().parent
P = H.parent
ROOT = H.parents[3]
PAGE = '608c327195e46ea362862024c8108ec36acd6824c93f24ef33f3ad68104f37ef'
DRAFT = 'f38107d0d47615931c6728159526d40ada64fa9e0faf0cddae93ef8ddbc408b9'


def content(file, digest=None):
    assert file.is_file() and file.resolve() == file and file.is_relative_to(ROOT)
    raw = file.read_bytes()
    if digest:
        assert hashlib.sha256(raw).hexdigest() == digest
    return raw


def table(file):
    return list(csv.DictReader(io.StringIO(content(P/file).decode('utf-8-sig'))))


def load_model(file, digest):
    html = content(file, digest).decode('utf-8')
    assert html.count('const model=') == 1 and '\ufffd' not in html
    return json.loads(html.split('const model=')[1].split(';\nconst get=')[0])


def score(model):
    checks = [(s.get('gone'), s.get('n')) for s in model['steps']]
    assert checks == [(1,4),(0,1),(0,1),(0,100),(0,4),(None,None)]
    assert [t[0] for t in model['steps'][0]['todo']] == ['done','wait','wait','wait']
    # The independent return panel works from individual sales, not Durations.csv.
    n = checks_done = 0
    for days, rnd in ((1,47),(2,61),(3,59)):
        all_sales = table(f'ideas/round{rnd}/Sales.csv')
        for win in ('full','restart'):
            totals = [0,0,0]
            for feed in ('kucoin','binance'):
                rows = [r for r in all_sales if r['micro']=='200' and r['window']==win and r['feed']==feed]
                assert rows
                net = []
                coins = Counter()
                for r in rows:
                    gain = D(r['credit'])-D(r['debit'])
                    coins[r['symbol']] += gain
                    net.append(gain)
                measures = (sum(net), sum(net)-max([D(0),*net]), sum(net)-max([D(0),*coins.values()]))
                for i,x in enumerate(measures):
                    totals[i] += int(x>0)
                key = {1:'reserved', 2:'hold48', 3:'hold72'}[days]
                view = (model['reserved'] if days==1 else model['other'][key])[win]['200'][feed]
                assert int(view['sales']) == len(net)
                for k,x in zip(('cash','no_best','no_asset'),measures,strict=True):
                    y = D(view[k])
                    assert (x+8).quantize(D('0.00001'), rounding=ROUND_HALF_UP) == y
                n += len(net)
            assert model['tough'][win][str(days*24)] == totals
            checks_done += 3
    assert checks_done == 18 and n==812
    # Separately calculate settlement declines and open-position peak changes.
    for v in table('costs/round61/Summary.csv'):
        row = model['other']['hold72'][v['window']][v['micro']][v['feed']]
        for key in ('marked','settled'):
            delta = D(v[key+'_peak_equity'])-D(v[key+'_trough_equity'])
            assert (delta*100).quantize(D('0.01'),rounding=ROUND_HALF_UP) == D(row[key])
    summary = json.loads(content(P/'evidence/round56/Result.json',
        '047793ac2e8d381458c9afddcc703fc522a24f207b0e28b9971b56cc22b8cda6'))
    for k in ('all','exact50'):
        fields = model['checksNow'][k]
        assert fields == {name:summary[k][name]for name in fields}
        assert fields['risk']==fields['approved']==0
    assert model['steps'][0]['link']=='latestReceipt'
    return dict(controls=checks,additional_rate=200,weighted_replays=n,unique_bar_cases=checks_done,
                verified_forward_sales=0,orders=0,live_authority=False)


def run(state):
    doc = load_model(H/('Draft-'+DRAFT[:12]+'.html'), DRAFT)
    report = score(doc)
    if state=='installed':
        page = ROOT/'outputs/Pip-Strategies/Roadmap.html'
        other = load_model(page, PAGE)
        for k in (doc,other):
            assert len(k.pop('links'))==45
        assert doc == other
        qa, qb = (json.loads(content(H/f'QA-{k[:12]}-{s}.json'))for k,s in ((DRAFT,'draft'), (PAGE,'installed')))
        assert qb==dict(qa,pin=PAGE)
        stats = dict(coverage=84,additional=168,followups=168,passBars=252,fallChecks=224,
                     voteChecks=98,depositChecks=168,freshViews=28)
        assert all(qb[k]==v for k,v in stats.items())
        print('Published',PAGE,'browser checks',stats)
    print(report)


if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    assert sys.argv[1:] in (['draft'],['installed'])
    run(sys.argv[1])
