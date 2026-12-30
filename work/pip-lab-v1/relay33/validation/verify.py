"""PIP-455. Read the archived switch records and check the restart exceptions."""
import csv
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SOURCE = LAB / 'relay128/ideas'
BEGIN, REJOIN = '2026-08-01T00:00Z', '2026-08-07T12:00Z'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def pinned(path, digest):
    check(0 < path.stat().st_size < 500000 and
          sha256(path.read_bytes()).hexdigest() == digest.lower(), path.name)


def read(path, digest):
    pinned(path, digest)
    with path.open(encoding='utf-8-sig', newline='') as fp:
        return list(csv.DictReader(fp))


def sale(x):
    return tuple((k,v) for k,v in x.items() if k not in ('window', 'settled'))


def exposure(x):
    return x['symbol'], x['entry'], x['exit']


def net(rows):
    return sum(D(r['net']) for r in rows)


def verify():
    check(sys.version_info[:2] == (3,12), 'use Python 3.12')
    for name, pin in [
        ('Owners.json', '69C890502B650E96F3408E54A4C82F99D16B12882B6F6768FEDB25C2F3A5197B'),
        ('Review.md', 'B06579F5C4F63E9EA335129B740A2EC7F17E5540DAB70F1F03700FD0C68FCD89'),
        ('overlap/Proof.md', '272FECE3B47D88FA732FDA4437CBA14C89F0B1257F830C64AA509D6210D07CB0'),
        ('critic/Proof.md', 'B29CA1CAA8BB974D6A51E1AF0B22087248B826C3E926CC629EAD0BF62A6D8D03')]:
        pinned(HERE/name, pin)
    rows = read(SOURCE/'Sales.csv', 'ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f')
    decisions = read(SOURCE/'critic/Reviews.csv', 'a9825bba865325a6766c5c0ff66e289532f9582c468e0d6ac3656bc9fa98e38e')
    accounts = read(SOURCE/'Accounts.csv', '06ecbeac7264035a7f3dbc4fe8f74ba0d8e804d20389868efdfa98aa2175595a')
    previous = read(LAB/'progress50/ideas/round59/Sales.csv',
                    '09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f')
    check(len(accounts)==8 and all(D(r[k])==0 for r in accounts for k in
          ('missing','unresolved','outstanding_debit')), 'unresolved records')
    full, restart = [[r for r in rows if r['window']==w] for w in ('full','restart')]
    check((len(full), len(restart)) == (488,76), 'sale count')
    originals = {sale(r) for r in full}
    unmatched = [r for r in restart if sale(r) not in originals]
    check(len(originals)==488 and len({sale(r) for r in restart})==76 and len(unmatched)==4, 'sale matches')
    windows = {exposure(r) for r in restart}
    check(len({(r['feed'], exposure(r)) for r in restart})==38 and len(windows)==28 and
          windows <= {exposure(r) for r in full}, 'new interval')
    check({exposure(r) for r in unmatched} == {
          ('SOL','2026-08-02T19:00Z','2026-08-05T19:00Z'),
          ('ZEC','2026-08-06T01:00Z','2026-08-07T01:00Z')}, 'wrong exposures')
    for r in unmatched:
        check(r['feed']=='kucoin' and D(r['credit'])-D(r['debit'])==D(r['net']), 'settled sale')
        peer, = [s for s in full if s['feed']=='binance' and s['micro']==r['micro']
                 and exposure(s)==exposure(r)]
        prior, = [s for s in previous if s['feed']=='kucoin' and s['window']=='full'
                  and s['micro']==r['micro'] and s['entry']==r['entry'] and s['symbol']==r['symbol']]
        check((D(peer['net'])==D(r['net']))==(sale(prior)==sale(r))==(r['symbol']=='SOL'),
              'cross-feed or earlier rule comparison')
        check(prior['exit']==(r['exit'] if r['symbol']=='SOL' else '2026-08-09T01:00Z'), 'earlier sale')
    changes = [('2026-08-02T18:00Z','busy','bought','BNB'), ('2026-08-03T18:00Z','bought','busy','SOL'),
               ('2026-08-05T06:00Z','bought','busy','SOL'), ('2026-08-06T00:00Z','busy','bought','BNB')]
    for fee, loss, gap in [('0','-0.0025278428','0.0131239352'),('200','-0.0033278428','0.0135239352')]:
        for feed in ('kucoin','binance'):
            def selected(r):
                return (r['feed'],r['micro'])==(feed,fee)
            long, reset = [[s for s in data if selected(s) and s['exit']>=BEGIN] for data in (full,restart)]
            a,b = [{s['decision']:s for s in decisions if selected(s) and s['window']==w
                    and s['decision']>=BEGIN} for w in ('full','restart')]
            check(len(a)==488 and a.keys()==b.keys() and all(a[k]['symbol']==b[k]['symbol'] for k in a),
                  'review coverage')
            different = []
            for k in sorted(a):
                x,y = a[k]['status'], b[k]['status']
                if x!=y:
                    held, = [s for s in (long if x=='busy' else reset) if s['entry']<=k<s['exit']]
                    different.append((k,x,y,held['symbol']))
            if feed=='binance':
                check(not different and len(reset)==18 and list(map(sale,long))==list(map(sale,reset)),
                      'Binance changed')
                continue
            check(different==changes and len(reset)==20 and len(long)==21, 'KuCoin timeline')
            check(long[0]['entry']=='2026-07-31T01:00Z' and long[0]['exit']=='2026-08-03T01:00Z'
                  and long[2]['entry']=='2026-08-05T07:00Z' and long[2]['exit']=='2026-08-06T07:00Z',
                  'missing BNB blockers')
            check(reset[2]['decision']==REJOIN and reset[2]['symbol']=='BNB'
                  and list(map(sale,long[3:]))==list(map(sale,reset[2:])), 'later trades changed')
            check(net(reset[:2])==D(loss) and net(reset)-net(long)==D(gap)==net(reset[:2])-net(long[:3]),
                  'unexplained realized cash difference')
    print('PIP-455 verified 72 matched rows, 4 exceptions, 2 KuCoin exposures, 0 fresh market intervals.')


if __name__ == '__main__':
    verify()
