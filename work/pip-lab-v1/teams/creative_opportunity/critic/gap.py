"""Post-score audit. Rebuild all paired price paths independently from the binary spot tape."""
from challenge import HERE, sha, net, STAKE
from fractions import Fraction as F
from datetime import datetime
from pathlib import Path
import json
import csv
import struct
import math

root = HERE.parent
src = root.parents[1]/'inputs'
report = json.loads((root/'Gap_check.json').read_bytes())
assert report['trace'] == sha(root/'Gap_check.csv')
assert report['lead'] == sha(root/'Receipt.json')
seal = json.loads((root/'Seal.json').read_bytes())


def read(name):
    with (root/name).open(encoding='utf-8',newline='') as f:
        return list(csv.DictReader(f))


def hour(text):
    return int(datetime.fromisoformat(text).timestamp())//3600


def near(v, r):
    assert abs(float(v)-float(r)) < 1e-13


def inspect(group):
    for suffix in ['json','bin']:
        path = src/(group+'.'+suffix)
        assert sha(path) == seal['sources']['inputs/'+path.name]
    meta = json.loads((src/(group+'.json')).read_bytes())
    tape = (src/(group+'.bin')).read_bytes()
    def px(symbol, h, field):
        t = h - meta['start']//3600
        assert 0 <= t < meta['hours']
        idx = ((meta['symbols'].index(symbol)*meta['hours'] + t)*7 + field)*8
        value = F(str(struct.unpack_from('<d', tape, idx)[0]))
        assert value > 0
        return value
    def exit_at(symbol, h):
        stop = px(symbol,h,0)*F(17,20)
        for t in range(h,h+96):
            if px(symbol,t,2) <= stop:
                return min(px(symbol,t,0),stop), False
        return px(symbol,h+96,0), True
    reviews = {hour(r['review'])+1:r for r in read('Reviews.csv')
               if r['group']==group and r['window']=='full' and r['state']=='signal'}
    trace = [r for r in read('Gap_check.csv') if r['group']==group]
    assert len(trace)==len(reviews) and set(reviews) == {hour(r['entry']) for r in trace}
    timed = recovered = equal = losses = fell = shrank = below_net = other = other_net = other_gap = 0
    examples = []
    for row in trace:
        h = hour(row['entry'])
        a,b = row['laggard'],row['peer']
        assert [a,b] == [reviews[h]['laggard'],reviews[h]['peer']]
        # Entry is D+1. The last and prior completed closes are D-1 and D-25.
        prior = px(a,h-26,3) / px(b,h-26,3)
        signal_ratio = px(a,h-2,3) / px(b,h-2,3)
        a0,b0 = px(a,h,0), px(b,h,0)
        buy_ratio = a0/b0
        near(row['hypothetical_catchup_at_signal'], prior/signal_ratio-1)
        near(row['hypothetical_catchup_at_buy'], prior/buy_ratio-1)
        assert net(prior/signal_ratio,'stress') > 0
        clears = net(prior/buy_ratio,'stress') > 0
        assert row['still_clears_stress'] == str(clears)
        afinal, at = exit_at(a,h)
        bfinal, bt = exit_at(b,h)
        an,bn = net(afinal/a0,'standard'), net(bfinal/b0,'standard')
        assert int(row['net'])==an and int(row['peer_net'])==bn
        assert int(row['gross'])==math.floor(STAKE*afinal/a0)-STAKE
        assert str(at and bt)==row['both_timed']
        if reviews[h]['worst'] != a:
            other += 1
            other_net += an
            other_gap += an-bn
        if not clears:
            shrank += 1
            below_net += an
        if not (at and bt):
            assert row['recovered']==row['ratio_vs_prior_at_sale']==''
            continue
        timed += 1
        new_ratio = afinal / bfinal
        near(row['ratio_vs_prior_at_sale'], new_ratio/prior-1)
        equal += new_ratio == prior
        assert str(new_ratio > prior) == row['recovered']
        if new_ratio > prior:
            recovered += 1
            losses += an < 0
            fell += afinal < a0
            if an < 0:
                examples.append(dict(entry=row['entry'],laggard=a,peer=b,lag_net=an,peer_net=bn,
                                     excess_ratio_pct=float(100*(new_ratio/prior-1))))
    summary = dict(paired=len(trace), both_scheduled=timed, ratio_recovered=recovered,
                   ratio_recovered_but_lost=losses, ratio_recovered_but_price_fell=fell,
                   no_longer_clears_at_entry=shrank, net_when_no_longer_clears=below_net,
                   other_name=other, other_name_net=other_net, other_name_minus_peer=other_gap)
    assert summary == report['standard_histories'][group] and not equal
    return dict(verified=summary,exact_ratio_ties=equal,loss_examples=examples)


out=dict(rechecked={g:inspect(g) for g in ['majors','solana']}, code_sha256=sha(Path(__file__)),
         source_report_sha256=sha(root/'Gap_check.json'), trace_sha256=sha(root/'Gap_check.csv'))
data=json.dumps(out,sort_keys=True,indent=2)+'\n'
path=HERE/'Gap.json'
if path.exists():
    assert path.read_bytes() == data.encode()
else:
    path.write_bytes(data.encode())
print(data)
