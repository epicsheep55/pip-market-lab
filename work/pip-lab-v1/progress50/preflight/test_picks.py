from pathlib import Path
import io,csv,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from compare_picks import nearest, batch, index, verify, CLOCK
def data(groups):
    out=io.StringIO()
    w=csv.writer(out,lineterminator='\n')
    w.writerow(('rule','decision_utc','symbol'))
    for name,picks in groups:
        lookup=dict(picks)
        for i,time in enumerate(CLOCK):
            w.writerow((name,time,lookup.get(i,'')))
    return out.getvalue().encode('ascii')
def invalid(blob):
    try:batch(blob,known)
    except (AssertionError,ValueError,csv.Error):return
    raise AssertionError('malformed input accepted')
known,info=index()
a=known['original']
assert verify()['compared']==300
r=batch(data([('renamed',a),('silence',[])]),known)
assert r['renamed']['closest']=='original' and r['renamed']['status']=='same picks'
assert r['silence']['status']=='no picks'
aa=frozenset((i,'BTC') for i in range(20))
bb=frozenset((i,'BTC') for i in range(19))
cc=frozenset((i,'BTC') for i in range(18))
dd=frozenset((i,'ZEC') for i in range(20))
r=batch(data([('z',aa),('a',aa),('c',cc),('b',bb)]),known)
assert r['a']['status']=='distinct' and r['z']['status']=='same picks' and r['z']['closest']=='a'
assert r['b']['status']=='review overlap' and r['c']['status']=='distinct'
assert nearest(dd,{'one':aa})==dict(status='distinct',closest='one',common=0,union=40)
assert nearest(cc,{'one':aa})['status']=='distinct'
assert nearest(bb,{'one':aa})['status']=='review overlap'
probe=data([('newrule',aa)])
head,first,tail=probe.split(b'\n',2)
for val in (b'',head+b'\n',probe.replace(b'decision_utc',b'symbol'),probe.replace(b'BTC',b'Q'),
            probe.replace(b'BTC',b'ZEC,ETH'),probe.replace(b'BTC',b'btc'),probe.replace(b'newrule',b'original'),
            probe.replace(b'newrule',b'../group'),head+b'\n'+tail,head+b'\n'+first+b'\n'+first+b'\n'+tail,
            probe+first+b'\n',probe.replace(b'T00:',b'T01:'),probe[:-45],probe+probe):
    invalid(val)
print('14 corrupt batches rejected. Exact copy, within-batch copy, calendar, ticker and overlap tests passed.')
