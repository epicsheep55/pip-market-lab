"""Security and clarity regression examples. All changes are made to in-memory strings."""
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
Page=runpy.run_path(HERE/"static.py")["Page"]

def rejected(validate,alterations):
    count=0
    for key,html in alterations:
        try:
            validate(html)
        except ValueError:
            count+=1
            continue
        raise AssertionError("accepted misleading variant "+key)
    return count


def static_checks(html=None):
    if html is None:
        ids=("sizing","return","binding","evidence","pending","pilot")
        html="<html><head></head><body>"+"".join(f'<section id="{x}">{x}</section>' for x in ids)+"</body></html>"
    Page(html)
    snippets=[
        '<a href="elsewhere">Open</a>', '<input type="hidden">','<iframe hidden></iframe>',
        '<script>refresh()</script>', '<script src="extra.js"></script>', '<button>Buy</button>',
        '<form></form>','<link rel="stylesheet" href="other.css">','<video></video>',
        '<svg><image href="other.png"/></svg>','<svg><use href="#q"/></svg>',
        '<img src="image.png">','<base href="../">','<meta http-equiv="refresh" content="0">',
        '<div onclick="open()">go</div>','<p role="button">go</p>','<p aria-live="polite">live</p>',
        '<p hidden>buy</p>','<span style="visibility:hidden">x</span>',
        '<style>#binding{opacity:0}</style>','<style>#binding{display:none}</style>',
        '<style>#binding{background:url(local.png)}</style>','<style>body{background:u/**/rl(local.png)}</style>',
        '<style>@import "external.css"</style>','<style>@font-face{font-family:x;src:local(test)}</style>',
        '<style>body{background:image-set("one.png" 1x)}</style>',
        '<style>div{background:u\\72l(other.png)}</style>',
        '<section id="sizing">repeat</section>'
    ]
    return rejected(Page,((str(i),html.replace("</body>",item+"</body>",1)) for i,item in enumerate(snippets)))

if __name__=="__main__":
    print("PASS synthetic static rejections",static_checks())
