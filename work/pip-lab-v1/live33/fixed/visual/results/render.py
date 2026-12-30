"""Convert an anonymous reference envelope to stand-alone HTML. No startup or external access."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
FIELD=HERE.parents[1]/'evidence50/field'
READER=FIELD/'second.py'
if sha256(READER.read_bytes()).hexdigest()!='122e9a2582f5bfbbe4df505e6b0c2a7ea1fcbf6ddee7b5e40557caeb270262fa':
    raise ValueError('Review the revised reader before rendering')
reader=run_path(str(READER))
METHOD={'A':'Order','B':'Build'}
ROW={'assigned':'Assigned','preflight_blocked':'Preflight denied','preflight_unknown':'Preflight unknown',
     'not_selected':'Not selected','repeat':'Repeat','already_started':'Already started',
     'unknown_slot':'Unknown order','unknown_identity':'Unknown identity','unresolved':'Unresolved rows'}
WHY={'entry_refused':'Buy refused','sale_refused':'Sale refused','aborted':'Stopped','unsupported':'Unsupported',
     'invalid':'Invalid evidence','expired':'Expired','timeout':'Timed out','clock':'Outside time limit',
     'substitution':'Assignment changed','clock_order':'Clock conflict','spacing':'Requests too close'}


def position(p):
    states=[]
    if p['missing']: states.append('Missing scan')
    if p['empty']: states.append('Empty scan')
    if p['state']=='unresolved' and not p['rows'].get('unresolved'): states.append('Unresolved')
    states.extend(f'{label} {p["rows"][key]}' for key,label in ROW.items() if p['rows'].get(key))
    return f'<li data-position="{p["position"]}"><b>{p["position"]} · {METHOD[p["arm"]]}</b> {" · ".join(states)}</li>'


def cell(g):
    start=f'<td data-arm="{g["arm"]}" data-amount="{g["amount"]}">'
    if g['availability'] is None:
        return start+'<span class="none">No assignments</span></td>'
    timely,n=g['availability']
    counts=g['counts']
    txt=f'<strong>{timely}/{n}</strong> <span>{g["still_fresh"]} fresh at follow-up</span>'
    txt+=f' <span>{counts["failure"]} failed · {counts["late"]} late · {counts["missing"]} missing</span>'
    why=Counter(d['reason'] for d in g['decisions'] if d['status'] in ('failure','late'))
    if why:
        txt+=' <small>'+' · '.join(f'{WHY[k]} {v}' for k,v in why.items())+'</small>'
    # These are estimates before costs, never a closing sale. Use integer arithmetic throughout.
    for d in g['decisions']:
        if d['gross_ratio'] is not None:
            minimum,_=d['gross_ratio']
            txt+=f' <small>Scan {d["position"]}, slot {d["slot"]} · minimum before costs {minimum//1000000}.{minimum%1000000:06d} USDC</small>'
    return start+txt+'</td>'


def block(r):
    n=r['round']
    positions=''.join(map(position,r['positions']))
    groups={(g['amount'],g['arm']):g for g in r['groups']}
    rows=''
    for size in sorted({a for a,_ in groups}):
        amount=f'{size//1000000}.{size%1000000//10000:02d}'
        rows+=f'<tr><th scope="row">{amount}</th>'+''.join(cell(groups[size,key]) for key in 'AB')+'</tr>'
    return f'''<section data-round="{n}" aria-labelledby="r{n}"><h2 id="r{n}">Round {n}</h2>
<ul>{positions}</ul><table aria-labelledby="r{n}"><thead><tr><th scope="col">USDC</th>
<th scope="col">Order</th><th scope="col">Build</th></tr></thead><tbody>{rows}</tbody></table></section>'''


def render(raw: bytes, reviewed_bytes: bytes | None=None) -> str:
    """Pass untouched study bytes. Supply a separately reviewed canonical result only after adjudication."""
    report=reader['calculate'](raw)
    if reviewed_bytes is not None and (type(reviewed_bytes) is not bytes or reviewed_bytes!=reader['canonical'](report)):
        raise ValueError('Independent result differs from this input')
    label='Synthetic example' if reviewed_bytes is None else 'Neutral reference record'
    warning=''
    if report['unresolved_positions']:
        warning+='<p class="alert">The sequence is incomplete. New assignments stopped at scan '+str(report['unresolved_positions'][0])+'. Earlier assignments stay in the count.</p>'
    for b in report['breaches']:
        warning+=f'<p class="alert">Protocol breach · Scan {b["position"]}, slot {b["slot"]} · {WHY[b["reason"]]}. Counted as a failure.</p>'
    content=''.join(map(block,report['rounds']))
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{label} · Two-way price checks</title><style>{CSS}</style></head>
<body><main><header><b>Pip</b><span>{label}</span></header><h1>Two-way prices by size</h1>
<p>Each fraction shows timely buy and sell quotes over all cases assigned at the original USDC amount. Missing results stay in that count. Repeats and denied preflights stay outside it.</p>
<p>Order uses 0.74% tolerance and Build uses 0.75%. Freshness refers to the recorded follow-up. Late includes expired quotes and timeouts.</p>
{warning}{content}
<footer>Reference checks only. The supplied flags do not establish execution, profit or a better method. Market checks remain 1/4 and new paper sales remain 0/100. No trading permissions changed.</footer>
</main></body></html>'''


CSS="""*{box-sizing:border-box}body{margin:0;background:#090e14;color:#c3cedd;font:15px/1.5 "Segoe UI",Arial,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(870px,100%);padding:16px 24px;margin:auto}header{display:flex;align-items:center;justify-content:space-between;gap:8px;padding-bottom:10px;border-bottom:1px solid #314052}
header b{font-size:23px}header span,.alert,small{color:#ffd093}h1,h2,b,th{color:#f2f6fc}h1,h2{line-height:1.2;letter-spacing:-.035em}h1{font-size:32px;margin:20px 0 9px}
h2{font-size:20px;margin:0}p{margin:6px 0}.alert{border-left:2px solid currentColor;padding-left:12px;margin:12px 0}
section{background:#101820;border:1px solid #2b3947;border-radius:15px;padding:18px 20px 6px;margin-top:18px}
ul{display:grid;grid-template-columns:repeat(4,1fr);list-style:none;gap:10px;margin:13px 0;padding:0}
li{border-left:2px solid #455875;padding-left:9px;font-size:13px}li b{display:block}
table{width:100%;table-layout:fixed;border-collapse:collapse;font-size:14px}th,td{border-top:1px solid #2e3c4b;vertical-align:top;text-align:left;padding:9px 7px;overflow-wrap:anywhere}
th:first-child{width:15%;padding-left:0}thead th{color:#b1caff}strong{color:#91f4d8;font-size:19px;margin-right:11px}
td span{font-size:13px}td span+span,small{display:block}small{margin-top:3px;font-size:13px}footer{padding:19px 0;font-size:14px}
@media(max-width:720px){main{padding:10px 14px}section{padding:15px 12px 4px}ul{grid-template-columns:1fr 1fr}td span{display:block}th:first-child{width:18%}}
@media(max-width:500px){body{font-size:14px}h1{font-size:27px}th,td{padding:8px 4px}th:first-child{width:20%}small,td span{font-size:12.5px}}
@media(max-width:360px){main{padding:10px}section{padding:14px 9px 4px}th,td{font-size:13px}}
@media print{body,section{background:white}body *{color:#182738!important}section,tr{break-inside:avoid}}"""
