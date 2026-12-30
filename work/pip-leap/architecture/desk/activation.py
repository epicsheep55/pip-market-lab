"""Saved, noninteractive setup checklist. Never access, authorize or advise a wallet."""
from datetime import datetime,timezone,timedelta
from risk_note import get,sha,data,check
import json
IZ=timezone(timedelta(hours=2))
VERSION='c3828c200831b3bb004cf6b696b9d9c24e351b41153ee65ac00252d08a05b0a8'
def read(site):
    f=get(site.parent.parent/'Pip-Markets'/'Reliability'/'Checks.json')
    check(sha(f)=='dafd16a901c12e3c29fcd9c993a2423b0349a6a565a8e96a221b1cf2e9f2cc4d')
    install=json.loads(f)
    check(install['manifest']==VERSION and install['full']==2171 and install['checked_after_install']==918)
    check(install['same_wallet_snapshot']is install['watch_only']is True)
    check(install['ballot_lengths']==[12,12,12])
    raw=get(site/'Reader-check.json')
    check(sha(raw)=='0e68aaf65366b6e83eb8cd605b0481d2b5d85473c175c526afb3a24f902c6e40')
    probe=json.loads(raw)
    check(probe['installed_manifest']==VERSION and probe['fields']==6 and probe['matches']==1)
    return datetime.fromisoformat(probe['utc']).timestamp()
def local(t):
    return datetime.fromtimestamp(t,IZ).strftime('%d %b %H:%M')
def display(health,orig):
    stamp=health['stamp']
    n=health['ballots']
    check(type(n)is int and 0<=n<=12 and type(stamp)is int)
    if health['mode']!='watch-only':return ''
    w=orig['whole']
    check(orig['complete']is True and stamp>=orig['end']>orig['start'])
    check(w['n']>=w['fresh']>0 and w['n']>=w['macro_yes']>=w['both_risks']>=0)
    k=3+int(n==12)
    steps=[
        ('Upgrade installed','2,171 checks passed before installation. We repeated 918 on the installed version.',True),
        ('Live scans','Pip was healthy when this snapshot was saved.',True),
        ('Twelve voters',f'{n} of 12 returned a recent vote. Every full review needs 12 responses.',n==12),
        ('Risk checks',f'Both risk voters said YES together on {w["both_risks"]:,} of {w["n"]:,} saved reviews.',True),
        ('Private session','Swaps were off. Only you can enable a session on your computer.',False)]
    check(sum(step[2]for step in steps)==k)
    rows=''.join(('<li>'if ok else '<li class="pending">')+'<small>'+('Checked'if ok else 'Pending')+'</small><strong>'+title+'</strong><span>'+text+'</span></li>'for title,text,ok in steps)
    period=local(orig['start'])+' – '+local(orig['end'])+' Israel time'
    return f"""<article id="activation" aria-labelledby="actLabel">
     <div class="actMain">
       <div><span class="eyebrow">Automatic trading · Saved {local(stamp)} Israel time</span>
       <h2 id="actLabel">Swaps were off</h2></div>
       <div class="actMeter">
       <div><strong>{k*20}%</strong><span>{k} of 5 setup steps</span></div>
       <div class="actTrack" role="progressbar" aria-label="Setup steps completed at snapshot" aria-valuenow="{k}" aria-valuemin="0" aria-valuemax="5" aria-valuetext="{k} of 5 setup steps">{''.join('<i class="done"></i>'if yes else '<i></i>'for _,_,yes in steps)}</div>
       </div>
       <div class="actRisk"><strong>{w["both_risks"]:,} of {w["n"]:,}</strong><span>reviews cleared both risk checks</span><small>{period}</small></div>
     </div>
     <p>Setup measures software and permission. It cannot tell you when Pip will buy or whether a trade will earn money.</p>
     <details><summary>What still has to happen?</summary>
       <ol>{rows}</ol>
       <p>With a private session open, Pip still needs a fresh 10 of 12, both risk votes and final wallet checks at the actual purchase size. Reference prices can change when the wallet connects. A vote from a previous session cannot trigger a purchase.</p>
       <p>Closing the session stops automatic submissions, including sells. This profile has no wallet-wide loss pause. Repeated losses can use the entire balance. This saved report cannot switch on trading or confirm a live order.</p>
       <p class="actLinks"><a href="#riskGate">See the risk checks ↓</a><a href="../../Pip-Markets/Reliability/Checks.json">Installation receipt ↗</a></p>
     </details></article>"""
def saved_setup(site,health):
    # The stored public brief can describe setup checks. It cannot see wallet consent.
    src=site/'Setup-20261227.html'
    check(src.is_file()and src.resolve()==src and src.stat().st_size<400000)
    check(sha(src.read_bytes())=='a77670db8942e8180143e7d528e2436fe97d3a70ff84ec5477f9aa4f9bb168b7')
    path=site/'Setup-20261228.json'
    proof=get(path)
    check(sha(proof)=='fc3d25a51a99a2cdfa31ec302d8aec77224463e5ef341dccbd8e10a981925c96')
    state=json.loads(proof)
    check(state['at']<=health['stamp']and state['new_run']is True and state['ballots']==[12,12,12])
    n=health['ballots']
    check(type(n)is int and 0<=n<=12)
    return f"""<article id="activation" aria-labelledby="actLabel" data-archive="setup">
     <span class="eyebrow">Saved check · {local(health['stamp'])} Israel time</span>
     <h2 id="actLabel">{n} of 12 voters reported</h2>
     <p>The 28 December update asks for a fresh price before a buy. All three reviews after the restart had 12 votes. This page can’t show whether swaps are enabled or a trade went through.</p>
     <p class="actLinks"><a href="Setup-20261227.html#activation">Earlier setup check ↗</a><a href="Setup-20261228.json">Restart record ↗</a><a href="#riskGate">Risk checks ↓</a></p>
     </article>"""

def card(site,health):
    if health['stamp']>=1798420888:return saved_setup(site,health)
    windows=[n for n in (1,3,6)if (site/f'Risk-{n}.zip').is_file()]
    if not windows:return ''
    check(health['stamp']>=read(site))
    _,original=data(site,max(windows))
    return display(health,original)
