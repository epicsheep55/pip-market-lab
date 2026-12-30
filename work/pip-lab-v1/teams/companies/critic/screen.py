"""Independent static checks and a mock of the formatted controls. No browser or network."""
import json,sys,subprocess,re
from pathlib import Path
from fractions import Fraction as Q
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import check as c, reconcile as r, holdings as h, overlap_check as room
def f(amount,digits=2):
    q=Q(amount)*10**digits
    n,k=divmod(q.numerator,q.denominator)
    assert k*2!=q.denominator
    x=n+(k*2>q.denominator)
    return f'{x//(10**digits)}.{x%(10**digits):0{digits}d}'
def dollars(q):
    s,t=f(q).split('.')
    return '$'+format(int(s),',')+'.'+t
def pct(q):return f(Q(q,400))+'%'
def script(view):
    assert re.fullmatch(r'(View-[a-f0-9]{12}|Overlap)\.html',view)
    path=here.parent
    html=(path/view).read_text('utf8')
    data=json.loads((path/'Overlap.json').read_bytes())
    assert data['checks']['peer_holdings']==c.sha((here/'Holdings.json').read_bytes())
    assert data['checks']['peer_limits']==c.sha((here/'Room.json').read_bytes())
    facts=h.evaluate()
    assert facts==json.loads((here/'Holdings.json').read_bytes())
    assert data['values']==facts['schedule_market_values_USD'] and data['shares']==facts['reference_share_counts']
    assert data['net_assets']==h.nav and data['as_of']==facts['as_of']
    assert data['single_company_limit_room']=={k:f(Q(y['room_cents'],100))for k,y in room.room()['hypothetical_cent_room'].items()}
    ctrl=['Sep 30, 2025','September 30, 2025','January 27, 2026','NVIDIA and Alphabet','of $40,000',
        'Combined exposure','Through SPY','Directly held','Holdings','Inside SPY','Total','Weight',
        'Other SPY','Cash','If both stocks fall','Hold every other investment flat. Both Alphabet share classes move together.',
        'Price decline','Change in account value','Whole account','Value left','<input type="range" id="drop" min="0" max="50" step="5" value="30">']
    assert all(x in html for x in ctrl)
    sample=json.loads(subprocess.check_output(['node',str(here/'extract_ui.cjs'),view]))
    assert sample['controls']==[['A',None,'SPY alone','$40,000 in the fund'],['C',None,'SPY + $3,100 each','$32,000 in SPY · $1,800 cash'],
                                ['B',' checked','SPY + $4,000 each','$32,000 in SPY · $0 cash']]
    assert set(data['scenarios'])=={'A','B','C'}
    records={}
    checks=dict(stress_cells=0,exposure_cells=0,displayed_strings=0,ring_boundaries=0)
    nav=h.nav
    pure=Q(sum(h.values.values()),nav)*40000
    for key,ref in facts['scenarios'].items():
        z=data['scenarios'][key]
        a=z['allocation']
        assert a==ref['allocations'] and sum(a.values())==40000
        assert set(z['stress'])=={str(p) for p in range(0,51,5)}
        assert set(z['balances'])==set(ref['outcomes'])
        x={name:Q(a['SPY']*h.values[name],nav)for name in h.values}
        direct=a['NVDA']+a['GOOGL']
        indirect=sum(x.values())
        total=direct+indirect
        other=a['SPY']-indirect
        n=x['NVDA']+a['NVDA']
        alphabet=x['GOOGL']+x['GOOG']+a['GOOGL']
        hidden=alphabet-a['GOOGL']
        assert total==alphabet+n and other+total+a['cash']==40000
        assert f(indirect)==z['indirect'] and f(direct)==z['combined_direct']
        assert f(x['NVDA'])==z['nvidia_hidden'] and f(hidden)==z['alphabet_hidden']
        base={'NVDA':n,'Alphabet':alphabet,'GOOG':x['GOOG'],'GOOGL':x['GOOGL']+a['GOOGL'],'cash':a['cash'],
              'other_SPY_net_assets':other,'combined':total,'loss_magnitude':total*Q(3,10),'stressed_final':40000-total*Q(3,10)}
        for name,amount in base.items():
            b=z['balances'][name]
            assert b==dict(usd=f(amount),pct=f(Q(amount,400)),exact=f(amount,12))
            checks['exposure_cells']+=3
        for decline in range(0,51,5):
            loss=total*Q(decline,100)
            left=other+a['cash']+total*Q(100-decline,100)
            extra=loss-pure*Q(decline,100)
            assert loss+left==40000 and extra>=0
            assert z['stress'][str(decline)]==dict(loss=f(loss),left=f(left),decline=f(loss/400))
            checks['stress_cells']+=3
            combined_label=dollars(total)
            delta=('No price change in this scenario.' if decline==0 else
                  'With SPY alone, both companies still affect the account.' if key=='A' else
                  'This is '+dollars(extra)+' more loss than SPY alone at the same decline.')
            exp=dict(percent=pct(total),total=combined_label,hidden=dollars(indirect),direct=dollars(direct),
                     nHidden=dollars(x['NVDA']),aHidden=dollars(hidden),oHidden=dollars(other),
                     nTotal=dollars(n),nPct=pct(n),aTotal=dollars(alphabet),aPct=pct(alphabet),
                     oTotal=dollars(other),oPct=pct(other),cTotal=dollars(a['cash']),cPct=pct(a['cash']),
                     classes=f"Alphabet includes {dollars(base['GOOGL'])} of GOOGL (Class A) and {dollars(base['GOOG'])} of GOOG (Class C). Direct stock purchases use Class A.",
                     status=f"{combined_label} in both companies, or {pct(total)} of the account. {dollars(indirect)} through SPY and {dollars(direct)} directly.",
                     magnitude=f'{decline}%',loss=('−' if decline else '')+dollars(loss),left=dollars(left),
                     change=('−' if decline else '')+pct(loss),delta=delta)
            case=key+'.'+str(decline)
            ui=sample['states'][case]
            assert ui['text']==exp,(case,[(k,v,ui['text'][k]) for k,v in exp.items() if v!=ui['text'][k]])
            assert ui['labels']=={'drop.aria-valuetext':f'{decline} percent drop in both stocks'}
            checks['displayed_strings']+=len(exp)+1
            for field,amount in [('--nv',n),('--al',total),('--ot',40000-a['cash'])]:
                assert abs(Q(ui['chart'][field][:-1])-Q(amount,400))<Q(1,10**11)
                checks['ring_boundaries']+=1
            records[case]={k:exp[k] for k in ['total','percent','loss','left','change','delta']}
    assert len(records)==len(sample['states'])==33
    inputs={k:c.sha((path/k).read_bytes())for k in ['Overlap.json','overlap.js',view,'critic/Holdings.json','critic/Room.json',
        'critic/screen.py','critic/extract_ui.cjs']}
    return dict(inputs=inputs,expected_utc_holdings='2025-09-30',total_matches=len(records),results=records,
                static_labels=len(ctrl),checks=checks,formatted_JS_states=c.sha(c.serialize(sample)),
                limitations='Mock output and static text only. No browser, layout review, network access or market data in this run.')
if __name__=='__main__':
    assert len(sys.argv)==3
    view=sys.argv.pop()
    out=script(view)
    print(out['checks'])
    r.save("Screen-"+out['inputs'][view][:12]+".json",out)
