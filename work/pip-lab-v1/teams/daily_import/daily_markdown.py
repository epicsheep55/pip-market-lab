"""Only derived observations appear in the private Markdown report."""
from decimal import Decimal


GROUPS = {
    'Index funds': {'SPY': 'S&P 500 fund', 'QQQ': 'Nasdaq 100 fund', 'IWM': 'Russell 2000 fund',
                    'EFA': 'Developed markets', 'EEM': 'Emerging markets'},
    'Companies': {'NVDA': 'NVIDIA', 'GOOGL': 'Alphabet Class A', 'COST': 'Costco', 'JNJ': 'Johnson & Johnson',
                  'JPM': 'JPMorgan Chase', 'KO': 'Coca-Cola', 'WMT': 'Walmart', 'XOM': 'Exxon Mobil'},
    'Sector funds': {'XLB': 'Materials', 'XLE': 'Energy', 'XLF': 'Financials', 'XLI': 'Industrials',
                     'XLK': 'Technology', 'XLP': 'Consumer staples', 'XLU': 'Utilities', 'XLV': 'Health care',
                     'XLY': 'Consumer discretionary'},
    'Other funds': {'IEF': 'US Treasuries', 'GLD': 'Gold'},
}


def show(n, suffix):
    if n is None:
        return '—'
    rounded = Decimal(n).quantize(Decimal('0.01'))
    return ('0.00' if not rounded else f'{rounded:+.2f}') + suffix


def render(s):
    label = {'archive': 'Historical archive', 'invented': 'INVENTED DATA · Software test only',
             'provided': 'Supplied historical research'}[s['kind']]
    as_of, m, b = s['as_of'], s['market'], s['breadth']
    names = {x['ticker']: x for x in s['instruments']}
    body = [f'# {label} | {as_of}', '']
    if s['kind'] == 'invented':
        body.extend(['**Every price and result on this page is invented. No market observation was added.**', ''])
    body += [f"**{s['session_count']:,} US sessions through {as_of}** · First session {s['first_session']} · "
             f"Source ends {s['source_through']} · Private offline research", '']
    if s['published_utc']:
        body += [f"Declared release time {s['published_utc']}. The operator must verify the source and permissions.", '']
    if s['source_through'] > as_of:
        body += ['This replay uses only rows through the selected close. Later adjustments can be embedded '
                 'in older history. This file cannot establish what was published on that day.', '']
    if s['source_through'] > '2026-12-31':
        body += ['From 2027 onward, weekday closures rely on the supplied independent calendar.', '']
    if s['coverage']['fully_scanned'] == 24:
        body += [f"Over 63 sessions, **{b['positive_63']['matched']} of 23** listings gained and "
                 f"**{b['ahead_of_spy_63']['matched']}** beat SPY. At the close, "
                 f"**{b['above_sma_200']['matched']} of 23** stood above their 200-session averages. "
                 'These counts exclude SPY.', '',
                 f"SPY was {'above' if m['spy_above_200'] else 'at or below'} its average. "
                 f"**{m['sectors_above_200']} of nine** sector funds were above theirs. "
                 f"The PIP-233 condition {'held' if m['status'] == 'matched' else 'did not hold'} "
                 'on this date. It requires SPY and at least five sectors above those averages.', '']
    else:
        body += [f"The full comparison needs {s['coverage']['sessions_needed_for_full_metrics']} "
                 'more completed sessions. A dash means the requested history is too short.', '']
    body += ['The returns cover 21, 63 and 252 sessions. The comparison with SPY is in percentage points '
             'over 63 sessions. Drawdown measures the decline from the highest of the latest 252 closes. '
             'The last column compares the close with its 200-session average.', '']
    for title, items in GROUPS.items():
        body += [f'## {title}', '', '| Listing | 21 | 63 | 252 | vs SPY | Drawdown | Above average |',
                 '|---|---:|---:|---:|---:|---:|:---:|']
        for ticker, name in items.items():
            x = names[ticker]
            values = [show(x[f'return_{i}_pct'], '%') for i in (21, 63, 252)]
            values += [show(x['excess_63_pp'], ' pp'), show(x['drawdown_252_pct'], '%'),
                       {True: 'Yes', False: 'No', None: '—'}[x['above_sma_200']]]
            body.append(f"| {ticker} · {name} | " + ' | '.join(values) + ' |')
        body.append('')
    body += ['## Limits', '', 'The 24 listings were selected in advance for this comparison. Surviving companies '
             'can also appear inside multiple funds. Index funds serve as proxies. Adjusted performance includes '
             'the supplied split and distribution adjustments. These measures omit trading costs, taxes and '
             'execution. They establish no dollar profit, available cash or permission to trade.', '',
             '[Derived metrics](Summary.json) · [Version receipt](Receipt.json) · Local research only', '']
    return '\n'.join(body)
