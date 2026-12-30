"""Only synthetic HTML. No drafts, files produced, navigation or JavaScript execution."""
from collections import Counter
from pathlib import Path
from runpy import run_path

V=run_path(str(Path(__file__).with_name('verify.py')))
token=V['BASE']['token']
sections=('overview','prices','news','simulations','teams')
nav='<nav>'+''.join(f'<a href="#{key}">Section {n}</a>' for n,key in enumerate(sections,1))+'</nav>'
panels=''.join(f'<section id="{key}"><h2>{n}</h2></section>' for n,key in enumerate(sections,1))
back='<a href="Pip.html#stocks">Research index</a>'
controls='<label for="q">Filter</label><input id="q" type="search"><button type="button">Reset</button>'
body=nav+panels+back+controls
program="window.addEventListener('hashchange',()=>{const key=location.hash.slice(1)})"


def fixture(markup=body,js=program,css='a{color:inherit}',extra=''):
    grants="default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'"
    if css:
        grants+='; style-src '+token(css)
    if js:
        grants+='; script-src '+token(js)
    return ('<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="'+
            grants+extra+'"><meta http-equiv="x-dns-prefetch-control" content="off">'+
            ('<style>'+css+'</style>' if css else '')+'</head><body>'+markup+
            ('<script>'+js+'</script>' if js else '')+'</body></html>').encode()


def run():
    positives=[
        fixture(), fixture(js='',css=''),
        fixture(js=program.replace('location.hash','window.location.hash')),
        fixture(body.replace(back,'<a href="Pip.html" aria-label="Return to research"></a>')),
        fixture(body.replace('Section','Open').replace(controls,'<label>Filter<select></select></label>')),
        fixture(body+'<a href="../Pip-Strategies/Lab.html">Previous</a>'+
                '<a href="../../work/pip-lab-v1/pulse33/visual/Review.md">Method</a>'),
        fixture(body+'<a href="https://example.invalid/" rel="noopener noreferrer" target="_blank">Source</a>'),
    ]
    for page in positives:
        result=V['run'](page)
        if set(result['routes'])!=set(sections) or not result['returns']['Pip.html']:
            raise AssertionError('unexpected route classification')
    rejected=Counter()
    def reject(group,page):
        try:
            V['run'](page)
        except ValueError:
            rejected[group]+=1
        else:
            raise AssertionError('unexpected acceptance '+group+' '+str(rejected[group]))
    for entry in [
        body.replace('#news','#overview'),body.replace('id="news"','id="wrong"'),
        body.replace('href="#prices"','tabindex="-1" href="#prices"'),
        body.replace('Section 4',''),body.replace('<nav>','<nav hidden>'),
        body.replace(back,''),body.replace(back,'<span inert>'+back+'</span>'),
        body.replace('Pip.html#stocks','Pip.html#missing'),
        body.replace('Pip.html#stocks','Other.html'),body.replace('Pip.html#stocks','Pip.html?filter=A'),
        body.replace('Pip.html#stocks','//example.invalid/'),body.replace('Pip.html#stocks','../Pip.html'),
        body.replace('href="Pip.html','ping="probe" href="Pip.html'),body.replace('Research index',''),
    ]:
        reject('route',fixture(entry))
    for entry in [body.replace('Filter',''),body.replace('type="search"','type="password"'),
                  body.replace('type="button"','type="submit"'),body+'<input type="hidden">',
                  body.replace('<input','<input form="submit"'),'<form>'+body+'</form>']:
        reject('control',fixture(entry))
    for extra in ['window.name="saved"','localStorage.clear()','sessionStorage.clear()',
                  'document.cookie="note"','new BroadcastChannel("probe")',
                  'new MessageChannel()','navigator.sendBeacon("probe")','new FormData()',
                  'history.replaceState({query:"A"},"")','window.history.pushState({},"")','window.open("probe")',
                  'location.hash="new"','location.assign("probe")','button.click()',
                  'fetch("probe")','const owner=window','const v=document.defaultView']:
        reject('rehashed_script',fixture(js=program+'\n'+extra))
    for entry in [fixture(extra="; img-src 'self'"),fixture(extra="; connect-src 'none'"),
                  fixture(css='body{background:url(probe)}'),fixture(css='@import "probe";'),
                  fixture().replace(b'color:inherit',b'color:red'),fixture().replace(b'.slice(1)',b'.slice(2)'),
                  fixture(body+'<iframe src="probe"></iframe>'),fixture(body+'<link href="probe" rel="preload">')]:
        reject('policy_or_resource',entry)
    return dict(scope='synthetic',accepted=len(positives),rejected=sum(rejected.values()),
                categories=dict(rejected))


if __name__=='__main__':
    print(run())
