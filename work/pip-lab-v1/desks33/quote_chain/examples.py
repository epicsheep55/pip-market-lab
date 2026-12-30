"""Fictional in-memory demonstration. No captured prices or historic records here."""
from pathlib import Path
import runpy


def fixture(api):
    source=Path(__file__).resolve().parent.parent/'route_roles/examples.py'
    api['sealed'](source,'aaa66b2edb9424903a574871dfb4a307a1fce672ff89c77a6573769ad9bb5107')
    x=runpy.run_path(str(source))['fixture'](api['ROLES'])
    a=api['Anchor'](7,x.scope,1,3,8,201,202,42,55,992600,x.screen,5_000_000_000,
                    x.review,x.published,2,True,
                    '02079e818edf32e47a0ca554e153ec7939f11ddfd3336235c4c60b17b31b0855',1)
    entry=api['Edge']('entry',7,1,3,8,201,None,42,x.entry)
    sale=api['Edge']('sale',7,1,3,8,202,201,55,x.sale)
    trace=(entry,sale)
    return api['Bundle'](x,a,trace)
