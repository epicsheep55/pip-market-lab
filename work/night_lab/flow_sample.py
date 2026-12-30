"""Evidence for the one user-authorized Nansen lookup, with no addresses or trade access."""
import json
import math
from datetime import datetime,timezone
from morning import _heading,_rows

def check(d,folder):
    file=folder/'nansen-check.json'
    if not file.is_file() or file.resolve()!=file:return None
    try:
        raw=json.loads(file.read_text('utf8'))
        if (raw.get('seconds')!=300 or raw.get('lookups')!=1
            or raw.get('whale')!='no_significant_net_flow' or raw.get('top_pnl')!='no_significant_net_flow'
            or raw.get('smart_trader')!='no_data' or raw.get('ticker')!='SOLC'):return None
        q=next(r for r in d['reviews'] if r['cycle']==raw['cycle'] and r['at']==raw['at'] and r['token']==raw['token'])
        end=min(d['cutoff'],d['last'])
        if (q['faults'] or q['reference'] or q['vetoes'] or q['approved']
            or not q['at']<=raw['checked']<=min(end,q['at']+15)
            or q['yes']!=8 or q['progress']!=[13,545] or raw['gap']!=q['gap']
            or raw['amount']!=q['amount'] or not q['coverage']['quote']
            or set(q['votes'])!={'EXIT_MANAGER','LIQUIDITY_WARDEN','MACRO_CHIEF','MIGRATION',
                                   'POSITION_SIZER','RUG_GUARD','SNIPER_EXEC','VOLUME_ANALYST'}):return None
        v=q['values']
        if not (v['whale_wallets']==3 and round(v['whale_net_usd'],2)==2015.32
                and round(v['whale_dominance_pct'],2)==73.02):return None
        result=dict(at=q['at'],dominance=v['whale_dominance_pct'],flow=v['whale_net_usd'],
                    gap=q['gap'],amount=q['amount'],delay=raw['checked']-q['at'],follow={})
        p=d['points'].get('clear-'+q['token'])
        if p and (p.get('at'),p.get('cycle'),p.get('pool'))==(q['at'],q['cycle'],q['pool']):
            for h,label in [(300,'five'),(900,'fifteen')]:
                lo=q['at']+h
                a=p['horizons'].get(str(h),{})
                if end<lo+60:continue
                value=a.get('move')
                result['follow'][label]=(value if type(value) in (float,int) and math.isfinite(value)
                   and -100<=value<=1e40 and lo<=a.get('observed',0)<=a.get('received',0)<lo+60 else None)
        return result
    except (LookupError,ValueError,StopIteration,TypeError,OverflowError):return None


def panel(data):
    r=data.get('independent')
    if not r:return ''
    stamp=datetime.fromtimestamp(r['at'],timezone.utc).strftime('%H:%M UTC')
    facts=[('Smart Money',f'One buyer accounted for {r["dominance"]:.1f}% · 50% limit'),
           ('Dev Check','13 of 545 transactions checked'),
           ('Telegram','No qualifying voluntary submissions'),
           ('X','A positive search alone could only reach 9 votes'),
           ('Minimum resale gap before fees',f'{r["gap"]:.2f}% on a ${r["amount"]:.2f} screening quote')]
    for key,label in [('five','5 minutes'),('fifteen','15 minutes')]:
        if key not in r['follow']:continue
        move=r['follow'][key]
        facts.append((f'Displayed price change after {label}',f'{move:+.2f}%' if move is not None else 'Unknown'))
    return ('<section id="independent">'+_heading('Why SOLC stopped at eight votes', 'One Nansen check')+
        f'<p>The review at {stamp} passed both risk checks. Pip found three qualifying buyers with ${r["flow"]:,.2f} in combined net purchases. Four checks still fell short.</p>'+
        _rows(facts)+'<p class="note">The separate five-minute Nansen check found no significant net flow among labeled whales or top-profit wallets. It had no Smart Trader data. '
        'Pip measures the size and concentration of recent purchases in one pool. Nansen uses wallet labels. The two groups can differ. '
        'The lookup had no voting power. Later price changes show no guarantee that an order could have filled.</p></section>')
