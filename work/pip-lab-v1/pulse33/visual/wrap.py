"""Create four offline HTML pages in memory. Never modifies the released files."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[3]/'outputs'/'Pip-Desk'
ORIGINAL={
    'Pip.html':'8509bd2a22c8192d74effc687e2c6e4038cf7a9b1e15372769038a9f672ded5a',
    'Stocks.html':'b319ded36952fccec0c99ddf5e8377e1feb390da851b90da707cb27d25f3407b',
    'Holdings.html':'f2440ed114e78acd657e1e6d54ac6198fe31371ca9dc3e7cd1158a09f6b5e1b3',
    'Participation.html':'ac59aad7342d0f9adc501a2a79210cf8a4e61904dcb26f306cee79bc774a5edd',
}
LINK='<a class="pulse-link" href="Pulse.html">Prices &amp; simulations</a>'


def _once(doc,anchor,replacement):
    if doc.count(anchor)!=1:
        raise ValueError("The approved insertion point must be unique")
    return doc.replace(anchor,replacement,1)


def pages() -> dict[str,bytes]:
    """Return exactly four UTF-8 pages. Pulse.html is supplied by the operator separately."""
    css=(HERE/'pulse.css').read_text(encoding='utf8').strip()
    if sha256(css.encode('utf8')).hexdigest()!='9f8ebca250ef769039c6ba67d71e987ef330aba610a9193938f5bffe9447e169':
        raise ValueError('The local stylesheet differs from the reviewed copy')
    style="'sha256-"+b64encode(sha256(css.encode('utf8')).digest()).decode('ascii')+"'"
    result={}
    for name,digest in ORIGINAL.items():
        path=SOURCE/name
        if path.is_symlink() or path.resolve().parent!=SOURCE:
            raise ValueError('Expected an ordinary local report')
        raw=path.read_bytes()
        if sha256(raw).hexdigest()!=digest:
            raise ValueError('Input changed since review: '+name)
        doc=raw.decode('utf8')
        anchor=('Saved research</div>' if name=='Pip.html' else '← Back to Pip</a>')
        doc=_once(doc,anchor,anchor+LINK)
        doc=_once(doc,'</head>','<style>'+css+'</style>\n</head>')
        # Holdings allows inline styles already. Adding a single hash there would
        # deactivate the existing styles unless all earlier blocks were reauthorized.
        if name!='Holdings.html':
            doc=_once(doc,'style-src ','style-src '+style+' ')
        result[name]=doc.encode('utf8')
    return result


if __name__=='__main__':
    for filename,body in pages().items():
        print(filename,sha256(body).hexdigest())
