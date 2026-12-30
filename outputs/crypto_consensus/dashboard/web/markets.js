'use strict';
(() => {
  // Only the standalone example declares this input. Ignore any fixture on the monitor.
  // Missing or invalid fixtures leave the static error message in place. Never poll as a fallback.
  const preview = document.documentElement?.hasAttribute?.('data-pip-preview') === true;
  const example = preview && typeof pipMarketExample !== 'undefined' ? pipMarketExample : null;
  if (preview && (example?.trading !== false || example.research !== true ||
      !Array.isArray(example.teams) || example.teams.length !== 11 ||
      example.state !== 'ready' || !Number.isFinite(example.as_of) ||
      !Number.isFinite(example.fresh_for) || example.fresh_for <= 0 || example.fresh_for > 120 ||
      example.teams.some(t => !Array.isArray(t?.rows) || t.rows.length !== t.count ||
        t.rows.some(r => !Array.isArray(r?.votes) || r.votes.length !== (t.tracking ? 0 : 12))) ||
      example.teams[0].rows.length !== 5 ||
      example.teams.reduce((n,t) => n + t.rows.length, 0) !== example.coins)) return;
  // Preserve bookmarks from the original Solana page only on the local monitor.
  if (!preview && ['#overview','#agents','#checks','#history'].includes(location.hash)) {
    location.replace('/wallet' + location.hash);
    return;
  }
  const $ = id => document.getElementById(id);
  const glyph = {
    market:'M3 4v16h18 M6 14l4-5 4 3 6-7 M16 5h4v4',
    grid:'M4 4h6v6H4z M14 4h6v6h-6z M4 14h6v6H4z M14 14h6v6h-6z',
    signal:'M2 12h5l3-8 4 16 3-8h5',
    eye:'M2 12Q12 -3 22 12Q12 27 2 12 M9 12a3 3 0 1 0 6 0a3 3 0 1 0 -6 0',
    wallet:'M20 8V6H5a2 2 0 0 1 0-4h13v4 M3 4v14a2 2 0 0 0 2 2h15v-5 M21 10h-5a2.5 2.5 0 0 0 0 5h5z',
    arrow:'M6 18 18 6 M7 6h11v11', left:'m15 6-6 6 6 6',right:'m9 6 6 6-6 6',down:'m6 9 6 6 6-6',close:'M6 6 18 18 M18 6 6 18',
    search:'M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0 M15 15l6 6',
    sort:'M8 20V4L4 8 M16 4v16l4-4',
    shield:'M12 3l8 3v5q0 7-8 10-8-3-8-10V6z M9 12l2 2 4-4',
    popular:'M3 7l5 5 4-8 4 8 5-5-2 12H5z M6 16h12',
    all:'M3 5h18 M3 12h18 M3 19h18',
    majors:'M3 9h18l-9 12z M3 9l4-5h10l4 5 M8 9l4-5 4 5-4 12z',
    networks:'M12 3 3 8v9l9 5 9-5V8z M3 8l9 5 9-5 M12 13v9 M8 6l9 5',
    scaling:'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
    defi:'M3 9h18l-9-6z M6 12v6 M12 12v6 M18 12v6 M3 21h18',
    ai:'M6 6h12v12H6z M9 3v3 M15 3v3 M3 9h3 M3 15h3 M9 18v3 M15 18v3 M18 9h3 M18 15h3 M10 10h4v4h-4z',
    infrastructure:'M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4',
    gaming:'M7 6h10c4 0 5 9 4 12-1 3-5-2-6-3H9c-1 1-5 6-6 3S3 6 7 6z M6 11h4 M8 9v4 M15 10h.1 M18 12h.1',
    payments:'M3 8h17l-4-4 M21 16H4l4 4',
    memes:'M5 4l5 3h4l5-3 1 9a8 8 0 0 1-16 0z M8 12h.1 M16 12h.1 M10 16q2 2 4 0',
    other:'M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0 M8 12h.1 M12 12h.1 M16 12h.1',
    stable:'M12 3v18 M5 6h14 M5 6l-3 8h6z M19 6l-3 8h6z M8 21h8',
    time:'M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0 M12 7v5l3 2',
    check:'m5 12 5 5L20 7', stop:'M8 3h8l5 5v8l-5 5H8l-5-5V8z M8 12h8'
  };
  const MAJOR = preview ? example.teams[0].rows.map(r => r.base) : ['BTC','ETH','SOL','BNB','XRP'];
  const NAMES = { BTC:'Bitcoin',ETH:'Ethereum',SOL:'Solana',BNB:'BNB',XRP:'XRP', ADA:'Cardano',
      DOGE:'Dogecoin',LTC:'Litecoin',TRX:'TRON',AVAX:'Avalanche',LINK:'Chainlink',DOT:'Polkadot',BCH:'Bitcoin Cash',
      AAVE:'Aave',UNI:'Uniswap',XLM:'Stellar',ARB:'Arbitrum',OP:'Optimism',SUI:'Sui',NEAR:'NEAR',XMR:'Monero',
      JUP:'Jupiter',SHIB:'Shiba Inu',ZEC:'Zcash',TAO:'Bittensor',POL:'Polygon',ATOM:'Cosmos',FIL:'Filecoin'};
  const HUES = { majors:'#75ebc8',networks:'#8bb7ff',scaling:'#b7a1ff',defi:'#6ce0b3',ai:'#b7a6ff',
      gaming:'#ffb579',infrastructure:'#68d6eb',payments:'#71b4ff',memes:'#f5a2a2',other:'#bec9d8',stable:'#c9cd8b',
      BTC:'#f59621',ETH:'#627cec',SOL:'#9b7afa',XRP:'#c6d5df',BNB:'#e9ae1e'};
  if (preview) MAJOR.forEach((key,i) => { HUES[key] = ['#f59621','#91adff','#b9a5ff','#e9ae1e','#c6d5df'][i] });
  const TITLES = { MARKET_RISK:'Market risk', LIQUIDITY_DATA:'Liquidity & quote quality',
      TURNOVER:'24h turnover', ACTIVITY:'Trade activity', DIRECTION:'Daily direction', RANGE_POSITION:'Position in daily range',
      VWAP:'Volume-weighted average', OVEREXTENSION:'Rise above daily low', BEST_BID:'Buyer depth at best price',
      BEST_ASK:'Seller depth at best price', CHANGE_5M:'5-minute momentum', CHANGE_15M:'15-minute momentum' };
  const PAGE=12;
  let model=null, byKey=new Map(), byPair=new Map(), assets=[], group='popular', page=1;
  let view='markets', selected=null, timer=0, lastUpdate=0, hiddenTime=0, filtered=[], lastStale=0;
  const now=()=>preview ? example.as_of : Date.now()/1000;
  const clean=(a)=>a.replaceAll(' ','').toUpperCase();
  const num=n=>Number.isFinite(n)?n.toLocaleString('en-US'):'—';
  const fmt=(n,min,max)=>Number.isFinite(n)?n.toLocaleString('en-US',{minimumFractionDigits:min,maximumFractionDigits:max}):'—';
  const price=n=>!Number.isFinite(n)?'—':n<.000001?n.toExponential(3):n<1?n.toLocaleString('en-US',{maximumSignificantDigits:5}):fmt(n,2,n<100?4:2);
  const compact=n=>Number.isFinite(n)?n.toLocaleString('en-US',{notation:'compact',maximumFractionDigits:1}):'—';
  const pct=v=>Number.isFinite(v)?(v>0?'+':v<0?'−':'')+fmt(Math.abs(v),2,2)+'%':'—';
  const tone=v=>!Number.isFinite(v)||v===0?'soft':v>0?'up':'down';
  const age=t=>Math.max(0,Math.floor(now()-t));
  const stamp=t=>new Date(t*1000).toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  const short=t=>t<60?t+'s':Math.floor(t/60)+'m';
  function elem(tag,cls,s){
    const e=document.createElement(tag);if(cls)e.className=cls;
    if(s!=null)e.textContent=s;
    return e;
  }
  function add(parent,tag,cls,s){const e=elem(tag,cls,s);parent.append(e);return e}
  function svg(tag,attributes={}){
    const s=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [a,v] of Object.entries(attributes))s.setAttribute(a,String(v));
    return s;
  }
  function icon(kind){
    const s=svg('svg',{viewBox:'0 0 24 24',class:'ico','aria-hidden':true});
    s.append(svg('path',{d:glyph[kind]||glyph.other}));return s;
  }
  function button(cls,action,label){
    const e=elem('button',cls);e.type='button';e.addEventListener('click',action);
    if(label)e.setAttribute('aria-label',label);
    return e
  }
  function option(value,label){const o=elem('option','',label);o.value=value;return o}
  function valuePair(el,label,value){
    const d=add(el,'div');add(d,'small','',label);add(d,'b','',value)
  }
  function coin(a){
    const ticker=a.base,mark=!preview && MAJOR.includes(ticker);
    const e=elem('span','coin'+(mark?' mark '+ticker.toLowerCase():''));
    e.style.setProperty('--ink',HUES[ticker]||HUES[a.team]||'#99beff');e.setAttribute('aria-hidden','true');
    if(!mark || ticker==='BTC'){e.textContent=mark?'₿':ticker.replace(/^[0-9]{2,}/,'').slice(0,2);return e}
    const shapes={
      ETH:[['M12 1 5 12l7 4 7-4z','#fff'],['M12 1v15l7-4z','#bdceff'],['M5 13.5 12 18l7-4.5L12 23z','#fff']],
      BNB:[['m12 2 6 6-2.4 2.4L12 6.8l-3.6 3.6L6 8zM2 12l2.4-2.4L6.8 12l-2.4 2.4zm7.6 0 2.4-2.4 2.4 2.4-2.4 2.4zm7.6 0 2.4-2.4L22 12l-2.4 2.4zM6 16l2.4-2.4 3.6 3.6 3.6-3.6L18 16l-6 6z','#fff']],
      SOL:[['M5 5h16l-3 3H2z','#52efbc'],['M2 10.5h16l3 3H5z','#64b1fe'],['M5 16h16l-3 3H2z','#a671ff']],
      XRP:[['M2 5h3.5l4.2 4a3.4 3.4 0 0 0 4.6 0l4.2-4H22l-6 5.7a5.8 5.8 0 0 1-8 0zm0 14h3.5l4.2-4a3.4 3.4 0 0 1 4.6 0l4.2 4H22l-6-5.7a5.8 5.8 0 0 0-8 0z','#e8f4fb']]
    };
    const s=svg('svg',{viewBox:'0 0 24 24'});
    for(const [d,fill] of shapes[ticker])s.append(svg('path',{d,fill}));e.append(s);return e
  }
  function plot(r,drawer=false){
    const box=elem('div',drawer?'drawerChart':'');
    const trail=r.trail;
    if(trail.length<3){
      const a=add(box,'div','railWrap'),h=add(a,'div','miniHint');
      add(h,'span','','24h low');add(h,'span','','24h high');
      const line=add(a,'div','rail'),v=r.high===r.low?50:Math.min(100,Math.max(0,100*(r.price-r.low)/(r.high-r.low)));
      line.style.setProperty('--at',v+'%');add(line,'b').style.width=v+'%';
      if(drawer)add(box,'small','',price(r.low)+' — '+price(r.high)+' '+r.quote);
      return box;
    }
    const lo=Math.min(...trail),hi=Math.max(...trail),range=hi-lo;
    const w=drawer?410:175,h=drawer?93:35;
    const path=trail.map((v,i)=>(i?'L':'M')+(i*w/(trail.length-1)).toFixed(1)+' '+(range?3+(h-6)*(hi-v)/range:h/2).toFixed(2)).join(' ');
    const color=trail.at(-1)>trail[0]?'#5ce7ae':trail.at(-1)<trail[0]?'#ff8895':'#899eb3';
    const s=svg('svg',{viewBox:'0 0 '+w+' '+h,preserveAspectRatio:'none',class:'spark',role:'img','aria-label':'Change across '+trail.length+' observed prices '+pct(trail.at(-1))});
    s.append(svg('path',{d:path+' L'+w+' '+h+'H0Z',fill:color,opacity:.08}));
    s.append(svg('path',{d:path,fill:'none',stroke:color,'stroke-width':drawer?2.2:1.6,'stroke-linejoin':'round','vector-effect':'non-scaling-stroke'}));
    box.append(s);box.title=trail.length+' recent observations · up to 40 min';
    if(drawer){
      const hint=add(box,'div','miniHint');
      add(hint,'span','',trail.length+' observations · up to 40m');add(hint,'b',tone(trail.at(-1)),pct(trail.at(-1)))
    }
    return box;
  }
  const fresh=()=>model?.state==='ready'&&now()>=model.as_of-5&&now()-model.as_of<=model.fresh_for;
  const active=r=>fresh()&&now()<=r.valid_until;
  const flag=r=>active(r)&&r.passed;
  function tag(r,wide=false){
    let text=r.yes+'/12',cls='',kind='',explain='';
    if(!fresh()||now()>r.at+120){text='Stale';cls='wait';kind='time'}
    else if(!r.votes.length){text='Track';explain='Reference prices only'}
    else if(!active(r)){text='Stale';cls='wait';kind='time';explain='The market reference needs refreshing.'}
    else if(r.vetoes.length){cls='down';kind='stop';explain='Risk check blocked';if(wide)text+=' · blocked'}
    else if(r.waiting){cls='wait';kind='time';explain=r.waiting+' pending';if(wide)text=r.yes+' YES · '+explain}
    else if(flag(r)){cls='up';kind='check';explain='Research flag';if(wide)text+=' · research flag'}
    else {explain='Below 10 YES';if(wide)text+=' · below threshold'}
    const e=elem('span','tag '+cls);if(kind)e.append(icon(kind));e.append(text);
    if(explain)e.title=explain;e.setAttribute('aria-label',text+' '+explain);
    return e
  }
  function renderMajors(){
    const slot=$('majors');slot.replaceChildren();
    for(const base of MAJOR){
      const r=assets.find(x=>x.base===base);
      const b=button('major',()=>r&&openAsset(r.base),(NAMES[base]||base)+' details');
      b.style.setProperty('--ink',HUES[base]);slot.append(b);
      const top=add(b,'div','miniHead');top.append(coin({base}));add(top,'strong','',base);
      if(!r){b.disabled=true;add(b,'div','majorPrice','—');add(b,'small','',model?'No fresh pair':'Waiting for price');continue}
      add(top,'span','pct '+tone(r.pct24),pct(r.pct24)).title='24-hour change';
      const rate=add(b,'div','majorPrice',price(r.price));add(rate,'small','',r.quote);
      b.append(plot(r));b.title=price(r.price)+' '+r.quote+' · 24h '+pct(r.pct24);
    }
  }
  function filterList(){
    const eligible=assets.filter(r=>!['other','stable','memes'].includes(r.team));
    return [{key:'popular',title:'Popular coins',count:eligible.length},{key:'all',title:'All tracked',count:assets.length},
      ...Array.from(byKey.values())];
  }
  function filters(){
    const node=$('filters'),options=$('category'),items=filterList();
    node.replaceChildren();options.replaceChildren();
    for(const [i,t]of items.entries()){
      if(i===2||t.key==='other')add(node,'p','groupLabel',i===2?'Analysis teams':'Price tracking');
      const b=button('asideBtn'+(t.key===group?' active':''),()=>filter(t.key));
      b.append(icon(t.key),t.title);add(b,'small','',num(t.count));b.setAttribute('aria-pressed',String(t.key===group));b.dataset.team=t.key;
      node.append(b);options.append(option(t.key,t.title+' ('+t.count+')'));
    }
    options.value=group;
    const chosen=items.find(t=>t.key===group)||items[0];
    $('marketTitle').textContent=chosen.title;
    $('filterNote').textContent=group==='popular'?'Major coins first, then activity by volume. Memes and unclassified listings are separate.':
      group==='all'?'Includes unclassified and reference assets. Select a row for the checks and market minimum.':chosen.mission||'';
  }

  function selectView(){
    const target=location.hash.slice(1);
    view=['teams','signals'].includes(target)?target:'markets';
    const title={markets:'Markets',teams:'Category teams',signals:'Research signals'}[view];
    $('title').textContent=title;document.title=(preview?'Pip offline · ':'Pip • ')+title;
    for(const n of ['markets','teams','signals']){
      $(n+'View').hidden=view!==n;
      const link=$('nav-'+n);
      if(n===view)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current')
    }
    render();
  }
  function filter(next){
    group=next;page=1;$('query').value='';$('sort').value='default';
    if(view!=='markets')location.hash='markets';
    filters();table();
  }
  const volume=(a,b)=>b.volume-a.volume||a.base.localeCompare(b.base);
  const votes=(a,b)=>Number(flag(b))-Number(flag(a))||Number(!a.votes.length)-Number(!b.votes.length)||
      Number(!!a.vetoes.length)-Number(!!b.vetoes.length)||b.yes-a.yes||a.waiting-b.waiting||volume(a,b);
  function findRows(){
    const q=clean($('query').value);
    const primary=r=>{const i=MAJOR.indexOf(r.base);return i<0?99:i};
    const sorters={
      default:group==='popular'?(a,b)=>primary(a)-primary(b)||volume(a,b):group==='all'?volume:votes,
      volume,support:(a,b)=>b.yes-a.yes||votes(a,b),up:(a,b)=>b.pct24-a.pct24||volume(a,b),down:(a,b)=>a.pct24-b.pct24||volume(a,b),
      cost:(a,b)=>a.spread-b.spread||volume(a,b),name:(a,b)=>a.base.localeCompare(b.base)
    };
    const by=sorters[$('sort').value]||volume;
    const choices=assets.filter(r=>{
      if(group!=='all'&&(group==='popular'?['memes','other','stable'].includes(r.team):r.team!==group))return false;
      return !q||[r.base,r.symbol,NAMES[r.base]||''].some(k=>clean(k).includes(q))
    });
    return choices.sort((a,b)=>q?(Number(clean(b.base)===q)-Number(clean(a.base)===q)||Number(clean(NAMES[b.base]||'')===q)-Number(clean(NAMES[a.base]||'')===q)||
      Number(clean(b.base).startsWith(q))-Number(clean(a.base).startsWith(q))||by(a,b)):by(a,b))
  }
  function table(){
    filtered=findRows();
    const end=Math.max(1,Math.ceil(filtered.length/PAGE));page=Math.min(page,end);
    const first=(page-1)*PAGE;
    const body=$('rows');body.replaceChildren();
    for(const a of filtered.slice(first,first+PAGE)){
      const row=add(body,'tr');row.dataset.asset=a.base;
      const left=add(row,'td');
      const b=button('asset',()=>openAsset(a.base),'Inspect '+a.base+' '+a.quote);
      b.append(coin(a));left.append(b);
      const text=add(b,'span','names');add(text,'b','',a.base);add(text,'small','',byKey.get(a.team).title);
      row.onclick=e=>{if(!e.target.closest('button'))openAsset(a.base)};
      const quote=add(row,'td','',price(a.price));add(quote,'small','muted',a.quote);
      add(row,'td','change '+tone(a.pct24),pct(a.pct24));
      add(row,'td','hideMid '+tone(a.pct15),pct(a.pct15));
      add(row,'td','hideSm',compact(a.volume)).title=num(a.volume)+' '+a.quote+' in 24 hours';
      add(row,'td','hideMid soft',(a.spread>0&&a.spread<.1?'<0.001':fmt(a.spread/100,3,3))+'%');
      const status=add(row,'td');status.append(tag(a));
      if(active(a)&&a.votes.length) {
        const recap=flag(a)?'Flag':a.vetoes.length?'Veto':a.waiting?a.waiting+' pending':'Below 10';
        add(status,'small','muted',recap)
      }
      add(row,'td','chevron').append(icon('right'));
    }
    $('matched').textContent=num(filtered.length);
    $('empty').hidden=!!filtered.length;$('marketTable').hidden=!filtered.length;
    $('empty').textContent=!model?'Waiting for public prices.':assets.length?'No matching assets in this view.':'No current data. The next update will refresh this view.';
    $('range').textContent=filtered.length?(first+1)+'–'+Math.min(filtered.length,first+PAGE)+' of '+num(filtered.length):'0 assets';
    $('page').textContent=page+' / '+end;
    $('prev').disabled=page<=1;$('next').disabled=page>=end
  }
  function openAsset(base){
    selected=base;drawDetails();
    if(!$('detail').open)$('detail').showModal();
    $('detail').scrollTop=0
  }
  function decisionNote(body,r){
    const status=add(body,'div','detailReason');
    const current=active(r),solo=r.votes.length===0;
    const heading=!current?'Reading expired':solo?'Tracking the price':r.vetoes.length?'Risk check blocked this signal':
      r.waiting?'Waiting for '+r.waiting+(r.waiting===1?' check':' checks'):
      r.passed?'Flagged for research':'Below 10 YES votes';
    add(status,'b','',heading+' · No order');
    let msg='';
    if(!current) msg='Pip needs a fresh quote.';
    else if(solo)msg='This category has no voting panel.';
    else if(r.vetoes.length||r.waiting){
      const list=r.votes.filter(v=>r.vetoes.length?['MARKET_RISK','LIQUIDITY_DATA'].includes(v.agent)&&v.vote!=='YES':v.vote==='WAIT');
      const names=list.map(v=>TITLES[v.agent]||v.agent).join(' and ');
      if(names) msg=names+(r.vetoes.length?' blocked the flag.':' still need'+(list.length===1?'s':'')+' data.');
    }
    else if(r.passed) msg='The checks passed. Pip tracks at most one lead per team every 20 minutes.';
    else msg='Pip needs '+(10-r.yes)+' more YES '+(r.yes===9?'vote.':'votes.');
    const cap='$'+model.ticket.toFixed(2);
    const minText=r.min_order>model.ticket&&Number(r.min_order.toFixed(8))<=model.ticket?String(r.min_order):fmt(r.min_order,0,8);
    const min=Number.isFinite(r.min_order)?minText+' '+r.quote:null;
    if(!min)msg+=' The minimum is unknown.';
    else if(r.min_order>model.ticket)msg+=' The '+min+' minimum exceeds '+cap+' at parity.';
    else if(r.min_order>model.ticket*.85*.998)msg+=' The '+min+' minimum could prevent a sale after a 15% fall at '+cap+' with a 0.20% allowance.';
    else msg+=' The '+min+' minimum alone cannot establish that a trade is possible.';
    add(status,'p','',msg+(preview?' This example cannot place orders.':' Public market teams cannot submit orders.'));
    const latest=signalRows(r.team).find(x=>x.symbol===r.symbol);
    if(latest){
      const note=latest.state==='measured'?pct(latest.change)+' after the 0.20% example deduction':latest.state==='waiting'?'waiting for a later bid':'no matching bid in time';
      add(status,'p','', 'Last tracked at '+stamp(latest.at)+' · '+note+'.')
    }
  }
  function drawDetails(){
    const r=assets.find(x=>x.base===selected);
    const body=$('detailBody');body.replaceChildren();
    if(!r){
      add(body,'h2','',selected).id='assetName';
      add(body,'p','detailBlurb','There is no fresh observation for this market. Its earlier checks are unavailable.');
      return
    }
    const t=byKey.get(r.team);
    const line=add(body,'div','line'),head=add(line,'div','teamName');
    head.append(coin(r));add(head,'h2','',r.base).id='assetName';
    line.append(tag(r,true));
    add(body,'p','detailBlurb',t.title+' · '+r.base+' / '+r.quote+' · '+stamp(r.at));
    const rate=add(body,'div','assetPrice',price(r.price)+' ');add(rate,'small','',r.quote);
    add(body,'span','pct '+tone(r.pct24),pct(r.pct24)+' over the past 24h');
    const equivalent=r.pct24*model.ticket/100;
    const sign=equivalent<0?'−':equivalent>0?'+':'';
    const move=sign+'$'+fmt(Math.abs(equivalent),2,5);
    add(body,'p','detailBlurb','Looking back, the same move on $'+model.ticket.toFixed(2)+' would be '+move+' before costs at parity. It does not predict the next day.');
    decisionNote(body,r);
    body.append(plot(r,true));
    const pairs=add(body,'div','detailGrid');
    for(const [k,v]of [['5m',pct(r.pct5)],['15m',pct(r.pct15)],['Best bid',price(r.bid)],['Best ask',price(r.ask)],
      ['24h volume',compact(r.volume)],['24h trades',num(r.trades)],['Spread',r.spread<.01?'<0.0001%':fmt(r.spread/100,3,4)+'%'],['24h average',price(r.vwap)]])valuePair(pairs,k,v);
    if(r.votes.length){
      add(body,'h3','noteTitle','12 market checks');
      add(body,'p','detailBlurb','All 12 must finish. At least 10 must say YES, including both risk checks.');
      for(const vote of r.votes){
        const box=add(body,'div','ballot'),label=add(box,'h3','',TITLES[vote.agent]||vote.agent);
        if(['MARKET_RISK','LIQUIDITY_DATA'].includes(vote.agent))add(label,'span','vetoLabel','Required');
        add(box,'span','tag '+({YES:'up',NO:'down',WAIT:'wait'}[vote.vote]),vote.vote);
        add(box,'p','',vote.reason);
      }
    }else{
      add(body,'h3','noteTitle','Tracking only');add(body,'p','detailBlurb',t.mission+' No research flag is possible for this group.')
    }
    add(body,'p','detailBlurb',preview ?
      'Prices and votes are fictional. The dollar illustration assumes one SIM equals one dollar.' :
      'Prices, spread and activity come from public Binance spot data. Signals are independent of the wallet.');
    const nav=button('textLink',()=>{$('detail').close();filter(t.key)},'Show '+t.title);
    nav.append('View '+t.title,icon('right'));body.append(nav)
  }
  function tiles(id,items){
    const box=$(id);box.replaceChildren();
    for(const [label,note,extra,style]of items){
      const part=add(box,'div','tile');add(part,'small','',label);add(part,'strong',style||'',note);
      add(part,'small','',extra)
    }
  }
  function drawTeams(){
    const current=Array.from(byKey.values());
    const running=current.filter(t=>!t.error&&t.count>0);
    const ready=assets.filter(r=>r.votes.length&&active(r)&&!r.waiting);
    const panelCount=assets.filter(r=>r.votes.length).length;
    tiles('deskMetrics',[
      ['Reporting teams',running.length+' / '+current.length,'Includes price tracking'],
      ['Assets screened',num(panelCount),num(model?.panels||0)+' rule results'],
      ['Complete panels',num(ready.length),'12 current readings'],
      ['Flags now',num(assets.filter(flag).length),'10+ YES and both vetoes clear','up']
    ]);
    const dest=$('teams');dest.replaceChildren();
    for(const t of current){
      const card=add(dest,'article','teamCard');
      const h=add(card,'div','line'),name=add(h,'h3','teamName');
      const symbol=add(name,'i','iconWell');symbol.style.setProperty('--ink',HUES[t.key]);symbol.append(icon(t.key));
      name.append(t.title);add(h,'span','tag',num(t.count));
      add(card,'p','',t.mission);
      const state=add(card,'div','line');
      const n=t.rows.filter(flag).length;
      const status=t.error?'Unavailable':!fresh()?'Paused':!t.count?'No fresh rows':t.tracking?'Prices only':n?n+' flagged':t.warm===t.count?'Collecting history':'Reviewing';
      add(state,'b',t.error?'down':n?'up':'',status);
      add(state,'small','',t.tracking?'No voting':num(t.evaluated)+' checks');
      // The monitor sends sorted rows. The fixture preserves card order instead.
      const lead=preview ? t.rows.filter(active).sort(votes)[0] : t.rows.find(active);
      if(lead&&!t.tracking){
        const line=add(card,'div','line');add(line,'small','','Top review');
        const op=button('textLink',()=>openAsset(lead.base));op.append(lead.base,tag(lead,true));line.append(op)
      }
      const issue=t.blockers[0];
      const summary=t.error?'This team did not report a full check.':t.tracking?(preview?'Example prices only.':'Only public marks are tracked.'):
        issue?'Frequent NO · '+(TITLES[issue[0]]||issue[0])+' ('+num(issue[1])+')':
          t.warm?'Waiting for recent prices':'No negative readings this round';
      add(card,'p','blockers',summary);
      const foot=add(card,'div','teamFoot');add(foot,'small','','Scan '+num(t.rounds));
      const see=button('',()=>filter(t.key),'See '+t.title+' markets');see.append('View assets',icon('right'));foot.append(see);
    }
  }
  function signalRows(team){
    return Array.from(byKey.values()).filter(t=>team==='all'||t.key===team).flatMap(t=>(t.marks?.recent||[]).map(p=>({...p,team:t.title}))).sort((a,b)=>b.at-a.at)
  }
  function meanOf(v) {
    return v.length?v.reduce((sum,x)=>sum+x,0)/v.length:null
  }
  function exampleMove(amount) {
    if (!Number.isFinite(amount))return '—';
    if (!amount)return '$0';
    const sign=amount<0?'−':'+', size=Math.abs(amount);
    return sign+(size<.01?(size<.00001?'<0.001¢':fmt(size*100,2,3)+'¢'):'$'+fmt(size,2,4))
  }
  function scoreBreakdown(events,done) {
    const study=$('scoreStudy'),box=$('scoreRows');
    box.replaceChildren();
    study.hidden=!done.length;
    if(!done.length)return;
    const button=$('scoreStudy').querySelector('button[aria-pressed="true"]');
    const bp=Number(button.dataset.bp);
    const outcome=z=>100*((1-bp/10000)*z.bid/z.ask-1);
    for(const count of [10,11,12]){
      const group=done.filter(e=>e.yes===count);
      const returns=group.map(outcome).sort((a,b)=>b-a);
      const n=returns.length,positive=returns.filter(x=>x>0).length;
      const mean=meanOf(returns),rest=meanOf(returns.slice(1));
      const line=add(box,'div','scoreRow');line.setAttribute('role','row');
      const cell=(txt,cls='')=>{
        const child=add(line,'div',cls,txt);child.setAttribute('role','cell');return child
      };
      cell(count+'/12','scoreCount');
      const ratio=cell(n?num(positive)+' / '+num(n):'—','scoreRatio');
      if(n){
        const bar=add(ratio,'span','ratioRail');bar.setAttribute('aria-hidden','true');
        const fill=add(bar,'span');fill.style.width=(100*positive/n)+'%';
      }
      cell(pct(mean),tone(mean));cell(pct(rest),tone(rest))
    }
    const gross=meanOf(done.map(z=>100*(z.bid/z.ask-1)));
    const current=meanOf(done.map(outcome));
    const symbols=new Set(done.map(e=>e.symbol)).size;
    const over=done.filter(e=>Number.isFinite(e.minimum)&&e.minimum>model.ticket).length;
    const unknown=done.filter(e=>!Number.isFinite(e.minimum)).length;
    const team=$('signalTeam').selectedOptions[0]?.textContent||'All voting teams';
    $('studyScope').textContent=team+' · '+num(done.length)+' priced · '+num(symbols)+(symbols===1?' pair':' pairs')+' · '+num(events.length-done.length)+' pending or missed';
    const sample='$'+model.ticket.toFixed(2);
    $('costExample').textContent='Average before costs '+pct(gross)+' · At '+button.textContent+' cost '+pct(current)+' ('+exampleMove(model.ticket*current/100)+' on '+sample+' at parity).';
    $('costCaution').textContent=num(over)+' of '+num(done.length)+' priced signals had a minimum above '+sample+'. '+(unknown?num(unknown)+' had no known minimum. ':'')+'Signals can overlap. Each row shows positive results out of priced signals. The last column leaves out that row’s best result. Only this table uses the selected cost.'
  }
  function drawSignals(){
    const select=$('signalTeam'),prev=select.value;
    select.replaceChildren(option('all','All voting teams'));
    for(const t of byKey.values())if(!t.tracking)select.append(option(t.key,t.title));
    select.value=byKey.has(prev)&&!byKey.get(prev).tracking?prev:'all';
    const events=signalRows(select.value),done=events.filter(e=>e.state==='measured');
    const mean=done.length?done.reduce((a,z)=>a+z.change,0)/done.length:null;
    const due=events.filter(e=>e.state==='waiting').length;
    tiles('signalMetrics',[
      ['Tracked flags',num(events.length),'In the last 24h'],
      ['Priced follow-ups',num(done.length),due+' pending · '+(events.length-done.length-due)+' missed'],
      ['Positive after costs',done.length?num(done.filter(x=>x.change>0).length)+' / '+num(done.length):'—','Illustrative 0.20% cost'],
      ['Mean change',pct(mean),'Equal weight per reading',tone(mean)]
    ]);
    $('ledger').hidden=!events.length;$('noSignals').hidden=!!events.length;
    $('noSignals').textContent=preview?'No example signals for this team.':!fresh()?'Awaiting the next public readings.':'No qualifying lead recorded for this selection. Each team needs 15 minutes of price history, 10 YES votes and both risk checks.';
    scoreBreakdown(events,done);
    const target=$('signals');target.replaceChildren();
    for(const e of events){
       const row=add(target,'tr'),identity=add(row,'td');
       add(identity,'b','',e.symbol);add(identity,'small','muted',e.team);
       const sized=Number.isFinite(e.minimum)?(e.minimum>model.ticket?'Over cap':'Check limits'):'Unknown size';
       add(identity,'small','muted',sized).title=(preview?'Fictional minimum ':'Published minimum at signal time ')+num(e.minimum)+' '+(preview?'SIM':e.symbol.slice(-4));
       const when=add(row,'td','',stamp(e.at));when.title=new Date(e.at*1000).toLocaleString();
       add(row,'td','',e.yes+'/12');add(row,'td','',price(e.ask));
       const bid=add(row,'td','',price(e.bid));if(e.mark)add(bid,'small','muted',stamp(e.mark));
       add(row,'td',tone(e.change),e.state==='measured'?pct(e.change):e.state==='waiting'?'Pending':'Missed');
       add(row,'td',tone(e.edge),e.symbol==='BTCUSDT'||e.symbol==='BTCUSDC'?'Reference':Number.isFinite(e.edge)?pct(e.edge).replace('%',' pp'):'—');
    }
    const matches=done.filter(e=>Number.isFinite(e.edge)&&!['BTCUSDT','BTCUSDC'].includes(e.symbol));
    const relative=matches.length?matches.filter(e=>e.edge>0).length+' of '+matches.length+' matched observations beat BTC. ':'No matched BTC comparisons yet. ';
    const tooLarge=events.filter(e=>Number.isFinite(e.minimum)&&e.minimum>model.ticket).length;
    const budgetNote=events.length?num(tooLarge)+' of '+num(events.length)+' tracked markets had a minimum above the $'+model.ticket.toFixed(2)+' example when flagged. ':'';
    $('timing').textContent=preview ?
      'The last column compares each example with a fictional 0.12% move in ELOVA, in percentage points. Pending and missed signals stay out of averages.' :
      budgetNote+relative+'The last column shows the difference in percentage points against BTC in the same quote currency. Changes use the starting ask and a later bid less an illustrative 0.20%. Times are local. Missing prices stay out of the average. '+(model?.saved?'Public observations are saved locally for 24 hours.':'This view can only show the current session.')+' No actual trades.'
  }

  function render(){
    const notices=$('sourceNotice'),valid=fresh();
    notices.hidden=!!valid||!model;
    if(!valid&&model){
      const note={offline:'Market teams are offline. Start the updated Pip dashboard to resume research.',
        starting:'The teams are loading the public catalog. Prices will appear after the first complete check.',
        cooling:'The public feed is unavailable. Pip is respecting the provider’s retry interval.',
        retrying:'The market review could not complete. A new review is scheduled.',
        stale:'The previous readings expired. Signals are paused until the scanner receives fresh prices.',
        error:'Pip cannot reach the local price monitor. It will check again shortly.'};
      notices.textContent=(note[model.state]||note.stale)+(model.http?' HTTP '+model.http+'.':'')+(model.last_success?' Last update at '+stamp(model.last_success)+'.':'')+(model.retry>now()?' Next check around '+stamp(model.retry)+'.':'')
    }
    if(preview){
      $('caption').textContent={
        markets:num(assets.length)+' simulated assets · Spot teams · Card changes cover 24h',
        teams:'9 voting teams · 2 price trackers · Scripted checks',
        signals:'Fictional follow-ups · Prices illustrate the effect of costs'
      }[view];
    }else if(valid){
      $('caption').textContent={
        markets:num(assets.length)+' assets · Binance spot · Card changes show the past 24h',
        teams:'9 voting teams · 2 price trackers · 12 checks per screened market',
        signals:'Last 24 hours · Public prices only · No orders'
      }[view];
    }else $('caption').textContent='Public spot research · Wallet access is separate';
    const count=signalRows('all').length;
    $('newFlags').textContent=count;$('newFlags').title='Tracked flags in the last 24 hours';$('newFlags').hidden=!count;
    if(view==='markets'){renderMajors();filters();table()}
    if(view==='teams')drawTeams();
    if(view==='signals')drawSignals();
    if($('detail').open)drawDetails();
    if(preview){
      $('limitsTitle').textContent='A flag starts a review';
      $('limits').textContent='At least 10 of 12 checks must pass, including both risk checks. Compare VYRA and ORVEN. Both scored 10, but only one cleared the vetoes.';
      $('cycle').textContent='Fixed example · No updates';
    }else if(valid){
      const ticket='$'+model.ticket.toFixed(2);
      $('limitsTitle').textContent='What fits a '+ticket+' order?';
      $('limits').textContent=num(model.above_min)+' of '+num(model.coins)+' selected markets have a published minimum above '+ticket+' at USDT or USDC parity. '+
        (model.unknown_min?num(model.unknown_min)+' have no verified minimum. ':'')+'Other limits can apply. Pip’s public teams have no access to place orders.';
      $('cycle').textContent='Scan '+num(model.cycle)+' · '+num(model.pairs)+' fresh pairs'+(model.faults?' · '+num(model.faults)+' unavailable':'');
    }else{
      $('limitsTitle').textContent='Order size check';$('limits').textContent='No fresh minimums to compare. The teams cannot place trades.';
      $('cycle').textContent='';
    }
    tick(false)
  }
  function tick(refresh=true){
    const current=fresh();
    const waiting=!model||model?.state==='starting';
    $('state').className=current?'ready':waiting?'':'offline';
    $('status').textContent=current?'Updated '+short(age(model.as_of))+' ago':waiting?'Connecting':'Data paused';
    if(refresh&&model?.state==='ready'){
      if(!current){accept({state:'stale',teams:[],retry:model.retry});return}
      const stale=assets.filter(r=>!active(r)).length;
      if(stale!==lastStale){lastStale=stale;render()}
    }
  }
  function accept(data){
    model=data;
    const rows=data.teams.flatMap(t=>t.rows||[]);
    // The original snapshot is immutable. Do not convert a stale flag to a new one.
    assets=rows;byKey=new Map(data.teams.map(t=>[t.key,t]));byPair=new Map(assets.map(r=>[r.symbol,r]));
    if(data.state==='ready'&&!['all','popular'].includes(group)&&!byKey.has(group))group='popular';
    lastStale=assets.filter(r=>!active(r)).length;
    const focused=document.activeElement,anchor=focused?.dataset?.team,chosen=focused?.closest('tr[data-asset]')?.dataset?.asset;
    render();
    if(anchor){for(const item of $('filters').children)if(item.dataset.team===anchor)item.focus({preventScroll:true})}
    if(chosen){for(const tr of $('rows').children)if(tr.dataset.asset===chosen)tr.querySelector('button')?.focus({preventScroll:true})}
  }
  async function refresh(){
    if(preview || lastUpdate)return;
    clearTimeout(timer);
    if(document.hidden){timer=setTimeout(refresh,30000);return}
    const aborter=new AbortController();lastUpdate=setTimeout(()=>aborter.abort(),8500);
    let delay=12000;
    try{
      const response=await fetch('/api/teams',{signal:aborter.signal,cache:'no-store',credentials:'omit',redirect:'error'});
      if(!response.ok)throw new Error('No public market snapshot');
      const data=await response.json();
      if(!data||data.trading!==false||data.research!==true||!Array.isArray(data.teams))throw new Error('Invalid source');
      if(data.state==='ready'){
        if(data.teams.length!==11||data.teams.some(t=>!Array.isArray(t.rows))||
           data.teams.reduce((n,t)=>n+t.rows.length,0)!==data.coins||!Number.isFinite(data.as_of)||
           !Number.isFinite(data.fresh_for)||data.fresh_for>120||now()-data.as_of>data.fresh_for||now()<data.as_of-5){
           throw new Error('Incomplete or stale data')
        }
        delay=Math.max(5500,Math.min(68000,(data.retry-now()+4)*1000));
      }else{
        data.teams=[];delay=data.state==='starting'?2200:Math.max(5000,Math.min(30000,(data.retry-now()+2)*1000||12000))
      }
      accept(data)
    }catch{accept({state:'error',teams:[]})}
    finally{clearTimeout(lastUpdate);lastUpdate=0;timer=setTimeout(refresh,delay)}
  }
  for(const n of document.querySelectorAll('[data-icon]'))n.append(icon(n.dataset.icon));
  $('category').onchange=()=>filter($('category').value);
  $('sort').onchange=()=>{page=1;table()};
  $('query').oninput=()=>{
    page=1;
    if($('query').value.trim())group='all';
    else group='popular';
    filters();table()
  };
  $('prev').onclick=()=>{if(page>1)page--;table()};
  $('next').onclick=()=>{page++;table()};
  $('signalTeam').onchange=drawSignals;
  for(const btn of document.querySelectorAll('.costChoice button')){
    btn.addEventListener('click',()=>{
      for(const other of document.querySelectorAll('.costChoice button'))other.setAttribute('aria-pressed',String(other===btn));
      const recent=signalRows($('signalTeam').value);
      scoreBreakdown(recent,recent.filter(e=>e.state==='measured'))
    })
  }
  $('close').onclick=()=>$('detail').close();
  $('detail').addEventListener('close',()=>{selected=null});
  $('detail').addEventListener('click',e=>{if(e.target===$('detail')&&e.clientX<$('detail').getBoundingClientRect().left)$('detail').close()});
  document.addEventListener('keydown',e=>{
    if(e.key==='/'&&view==='markets'&&!$('detail').open&&!['INPUT','SELECT'].includes(document.activeElement.tagName)){
      e.preventDefault();$('query').focus()
    }
  });
  window.addEventListener('hashchange',()=>{if($('detail').open)$('detail').close();selectView();window.scrollTo(0,0)});
  if(preview){
    accept(example);
    selectView();
    $('previewError').hidden=true;
    $('previewBody').hidden=false;
    return;
  }
  document.addEventListener('visibilitychange',()=>{
    if(document.hidden){hiddenTime=now();return}
    if(now()-hiddenTime>8)refresh();
    tick()
  });
  setInterval(()=>{if(!document.hidden)tick()},5000);
  selectView();refresh()
})();
