"""A tiny offline routing test. Contains no observed or simulated market facts."""
from base64 import b64encode
from hashlib import sha256

ROUTES=('overview','prices','news','simulations','teams')


def policy(text):
    return "'sha256-"+b64encode(sha256(text.encode('utf8')).digest()).decode('ascii')+"'"


def document():
    css=('body{margin:16px;color:#e6eef4;background:#101923;font:16px system-ui}'
         'nav{display:flex;gap:8px;flex-wrap:wrap}a{color:#7de8bf;padding:8px}'
         'a[aria-current]{background:#294556}summary{cursor:pointer}section{padding:12px 0}')
    js="""(()=>{
      function show(){
        const name=location.hash.slice(1)||'overview';
        for(const a of document.querySelectorAll('nav a')){
          if(a.hash==='#'+name)a.setAttribute('aria-current','page');
          else a.removeAttribute('aria-current');
        }
        for(const section of document.querySelectorAll('section'))section.hidden=section.id!==name;
      }
      window.addEventListener('hashchange',show);
      show();
    })();"""
    csp="default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; script-src "+policy(js)+"; style-src "+policy(css)
    nav=''.join('<a href="#'+s+'">'+s.title()+'</a>' for s in ROUTES)
    content=''.join('<section id="'+s+'"><h1>Test section '+s+'</h1><details><summary>Check notice</summary>Routing fixture only.</details></section>' for s in ROUTES)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="'+csp+'"><meta http-equiv="x-dns-prefetch-control" content="off">'
            '<title>Route fixture only</title><style>'+css+'</style></head><body><a href="Pip.html">Back to Pip</a><nav>'+nav+
            '</nav><main>'+content+'</main><script>'+js+'</script></body></html>').encode('utf8')
