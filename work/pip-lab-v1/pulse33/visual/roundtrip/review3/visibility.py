"""Check that the final daily result column can be reached on narrow screens by keyboard."""
from argparse import ArgumentParser
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
mod=run_path(str(HERE/'friction2.py'))
api=mod['api']
execute,settle=api['execute'],api['settle']

def check(b,url,home,data,out,width):
    t={'width':width,'failures':[],'captures':{},'viewports':[]}
    b.call('Page.navigate',url=url+'#prices')
    api['ready'](b,url+'#prices')
    execute(b,"$('friction').focus()")
    b.key('End',35)
    b.key('Tab',9)
    assert execute(b,"return document.activeElement===document.querySelector('.fee-test summary')")
    b.key('Enter',13)
    settle(b)
    assert execute(b,"return $('history-rows').closest('details').open")
    for w in ((320,360,390) if width==390 else (768,1024,1366)):
        b.viewport(w)
        settle(b)
        state=execute(b,"""const t=$('history-rows').closest('.tablebox'),c=$('history-rows').rows[0].lastElementChild;
            t.scrollLeft=0;
            t.closest('details').querySelector('summary').focus();
            return {width:innerWidth,documentWidth:document.documentElement.scrollWidth,tableWidth:t.clientWidth,
              tableContent:t.scrollWidth,finalCell:c.innerText}""")
        assert w==state['width']==state['documentWidth']
        assert '¢' in state['finalCell']
        if state['tableContent']>state['tableWidth']:
            b.key('Tab',9)
            assert execute(b,"return document.activeElement===$('history-rows').closest('.tablebox')")
            b.key('ArrowRight',39)
            assert execute(b,"""const t=$('history-rows').closest('.tablebox');let count=0;
                 return new Promise(done=>{const act=()=>{if(t.scrollLeft>0||count++>30)done(t.scrollLeft>0);else requestAnimationFrame(act)};act()})""")
            for j in range(8):b.key('ArrowRight',39)
            assert execute(b,"""const t=$('history-rows').closest('.tablebox');let count=0;
                return new Promise(done=>{const act=()=>{const visible=t.scrollLeft+t.clientWidth>=t.scrollWidth-1;
                  if(visible||count++>40)done(visible);else requestAnimationFrame(act)};act()})""")
            state['right_arrow']=True
        if w==width:mod['grab'](b,out,t,width,'daily-result','.fee-test details')
        t['viewports'].append(state)
    return t

if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('--source',type=Path,default=HERE/'Pulse.html')
    result=api['run'](parser.parse_args().source,check,'result-column')
    assert result['status']=='passed'
