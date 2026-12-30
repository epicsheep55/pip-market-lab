"""In-memory fixtures to exercise the destination gate before and after delivery."""
from pathlib import Path
from runpy import run_path

gate=run_path(str(Path(__file__).with_name('pulse.py')))
token=gate['token']


def build(links='',scripts=(),sheets=(),extra='',metadata=''):
    clauses=["default-src 'none'","base-uri 'none'","form-action 'none'"]
    for key,blocks in [('script-src',scripts),('style-src',sheets)]:
        if blocks:
            clauses.append(key+' '+' '.join(token(text) for text in blocks))
    return ('<!DOCTYPE html><html><head><meta charset="utf-8">'
            '<meta http-equiv="x-dns-prefetch-control" content="off">'
            '<meta http-equiv="Content-Security-Policy" content="'+'; '.join(clauses)+extra+'">'
            +metadata+''.join('<style>'+s+'</style>' for s in sheets)+'</head><body>'+links+
            ''.join('<script>'+s+'</script>' for s in scripts)+'</body></html>').encode()


def run():
    positive=[
        build(),
        build('<a href="#stocks/after">Later</a><a href="Pip.html#stocks">Return</a>'),
        build('<a href="../Pip-Strategies/Lab.html">Research</a><a href="../../work/pip-lab-v1/pulse33/visual/Review.md">Notes</a>'),
        build('<a href="../../work/pip-lab-v1/desks33/operator/Team.json">Team</a>'),
        build('<a rel="noopener noreferrer" target="_blank" href="https://example.invalid/">Reference</a>'),
        build('<script id="packet" type="application/json">{"case":1}</script>',
              scripts=('void 0','void 1'),sheets=('body{color:red}','b{color:black}')),
    ]
    for example in positive:
        gate['run'](example)
    bad_paths=['//example.invalid','../unrelated/Report.md','file:///abc','data:text/plain,foo',
               '../../work/pip-lab-v1/pulse33/../Review.md','../../work/pip-lab-v1/pulse33/a/hidden.html',
               '../../../work/pip-lab-v1/pulse33/visual/Review.md','../Pip-Strategies/%2e%2e/Pip.html',
               '../Pip-Strategies/../outside.html','../Pip-Strategies/X.html?name=1',
               'https://example.invalid','javascript:void(0)','..\\Pip-Strategies\\Lab.html']
    negative=[build('<a href="'+p+'">Other</a>') for p in bad_paths]
    negative.extend([
        build('<a href="Pip.html" ping="probe">Click</a>'),
        build('<script src="local.js"></script>'),build('<img src="probe">'),build('<div onclick="void 0"></div>'),
        build('<form action="probe"></form>'),build('<iframe></iframe>'),
        build(sheets=('body{background:url(probe)}',)),build(sheets=('@import "probe";',)),
        build(sheets=(r'.x{background:u\72l(probe)}',)),build(scripts=('fetch("probe")',)),
        build(scripts=('window.open("probe")',)),build(scripts=('localStorage.clear()',)),
        build(extra="; script-src 'unsafe-inline'"), build(extra="; default-src 'none'"),
        build(extra="; connect-src 'self'"),build(extra="; style-src 'unsafe-inline'"),
        build(metadata='<meta http-equiv="refresh" content="0">'),
        build(metadata='<link rel="preconnect" href="probe">'),positive[-1].replace(b'void 0',b'void 2'),
    ])
    for i,example in enumerate(negative):
        try:
            gate['run'](example)
        except ValueError:
            continue
        raise AssertionError('accepted adverse destination fixture '+str(i))
    return dict(accepted=len(positive),rejected=len(negative))


if __name__=='__main__':
    print(run())
