"""Offline conditional arithmetic only. No external dependencies or account data."""
from decimal import Decimal as D, getcontext
from datetime import UTC,datetime,timedelta
from pathlib import Path
from hashlib import sha256
import json,sys
getcontext().prec=60
start,finish,largest,ticket=map(D,('1','40937.09','5127.68','0.62'))
n,rejected,losses,hours=105,60,11,72
net=finish-start
win=n-losses
factor=finish/start
def fmt(x):return str(x.quantize(D('.00000001')))
def geometric(x,n):return D(100)*((x.ln()/D(n)).exp()-1)
def date(status):
    return (datetime(1970,1,1,tzinfo=UTC)+timedelta(milliseconds=(status>>22)+1288834974657)).isoformat(timespec='milliseconds')
assert net*100/start==4093609 and win==94 and net-largest==D('35808.41')
report={
  'script_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
  'status_creation_time_if_conventional_snowflake_utc':{'comparison':date(2125600749736411502),'claim_reference':date(2129535724789629262)},
  'input_as_reported_only':dict(start=str(start),end=str(finish),largest_win=str(largest),flips=n,losses=losses,rejected=rejected,hours=hours),
  'no_outside_cashflow':dict(profit=str(net),terminal_multiple=str(factor),percent_gain=str(net*100/start),
      average_net_dollars_per_closed_flip=fmt(net/n),mean_minutes_budget_per_flip=fmt(D(hours*60)/n),
      largest_share_of_total_net_percent=fmt(100*largest/net),profit_less_largest_arithmetic_only=str(net-largest)),
  'sequential_full_equity_net_of_all_costs':dict(required_geometric_percent_per_flip=fmt(geometric(factor,n)),
      winning_geometric_percent_strictly_above_if_11_negative_and_all_94_remaining_positive=fmt(geometric(factor,win))),
  'if_no_flat_no_missing_and_11_losses_within_105':dict(wins=win,win_percent=fmt(D(100)*win/n)),
  'if_disjoint_once_each_traded_and_rejected':dict(candidates=n+rejected,traded_percent=fmt(D(100)*n/(n+rejected))),
  'hypothetical_fixed_62_cent_stake_only':dict(mean_net_percent_of_ticket=fmt(100*net/(n*ticket)),largest_net_percent_of_ticket=fmt(100*largest/ticket)),
}
payload=(json.dumps(report,sort_keys=True,indent=2)+'\n').encode()
p=Path(__file__).with_name('Arithmetic.json')
if sys.argv[1:]==['--record']:
    with p.open('xb') as f:f.write(payload)
else:
    assert sys.argv[1:]==['--check'] and p.read_bytes()==payload
print(sha256(payload).hexdigest())
