"""Local fixture to test CSS switching with the expected membership."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256
from base64 import b64encode
HERE=Path(__file__).resolve().parent
results=run_path(str(HERE/'evidence.py'))['compute']()
css="""body{margin:12px;font:15px/1.45 'Segoe UI';background:#111827;color:#eef1fa}
a{color:#79efd4}label{display:inline-block;padding:8px}input:focus-visible+label{outline:2px solid gold}
.day-panel,.since-panel{display:none}#day:checked~.day-panel,#since:checked~.since-panel{display:block}
input:checked+label{color:#79efd4}fieldset{min-width:0;margin:0;border:none;padding:0}
td{padding:5px}table{width:100%;font-size:13px;border-collapse:collapse}
.up{color:#79efd4}.down{color:#ffacaf}.change{text-align:right}"""
pin=b64encode(sha256(css.encode()).digest()).decode()
page=f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; connect-src 'none'; form-action 'none'; style-src 'sha256-{pin}'">
<meta http-equiv="x-dns-prefetch-control" content="off">
<title>Offline layout rehearsal</title><style>{css}</style></head>
<body><main><h1>Offline layout rehearsal</h1><fieldset><legend>Test period</legend>
<input type="radio" name="window" id="day" checked><label for="day">Day</label>
<input type="radio" name="window" id="since"><label for="since">Since</label>"""
for mode in results:
    page+=f'<section class="{mode}-panel"><table><tbody>'
    items=list(results[mode].items())
    if mode=='since':items.sort(key=lambda pair:float(pair[1]['change'][:-1]),reverse=True)
    for s,v in items:
        cell=('<td>$'+v['earlier']+'</td>')if 'earlier'in v else ''
        latest='$'+v['price']
        label='up'if v['change'][0]=='+'else'down'
        page+=f'<tr data-symbol="{s}"><td>{s}</td>{cell}<td>{latest}</td><td class="change {label}">{v["change"]}</td></tr>'
    page+='</tbody></table></section>'
page+='''</fieldset><section id="summary">Only a test of the browser controls.</section></main>
<footer><a href="Pulse.html">Pulse</a> <a href="Review.html">Review</a>
<a href="../Pip-Strategies/Roadmap.html">Roadmap</a>
<a href="https://example.invalid/">Unopened test source</a></footer></body></html>'''
with (HERE/'Sorted.txt').open('xb')as f:f.write(page.encode('utf8'))
