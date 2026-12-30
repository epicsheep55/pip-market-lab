const el=id=>document.getElementById(id)
const val=id=>el(id).value
const put=(id,x)=>{el(id).textContent=x}
const set=obj=>Object.entries(obj).forEach(([id,x])=>put(id,x))
const fill=(name,tag,cl,txt)=>{
 const t=document.createElement(tag);t.className=cl;t.textContent=txt;name.append(t);return t
}
const group=(id,rows)=>{
 const box=el(id)
 box.replaceChildren()
 for(const [caption,v]of rows){
  const card=fill(box,"div","","")
  fill(card,box.tagName==="DL"?"dt":"span","sub",caption)
  fill(card,box.tagName==="DL"?"dd":"strong","",v)
 }
}
const blank="Unknown"
function magnitude(v,places){
 // Keep the sign of tiny differences without printing a gain or loss of zero.
 const dp=v!==0 && v<.5*10**(-places)?Math.max(6,Math.ceil(-Math.log10(v))):places
 return v.toLocaleString("en-US",{minimumFractionDigits:dp,maximumFractionDigits:dp})
}
const dollars=(n,dp=2)=>n==null?blank:(n<0?"−":n>0?"+":"")+"$"+magnitude(Math.abs(n)/1e6,dp)
const cash=(n,dp=2)=>dollars(n,dp).replace("+","")
const pennies=n=>n==null?blank:(n<0?"−":n>0?"+":"")+magnitude(Math.abs(n)/1e4,3)+"¢"
const tidy=(n,unit,dp=1)=>n==null?blank:(n/1000).toFixed(dp)+unit
const time=(k,minute="15")=>String(k).padStart(2,"0")+":"+minute
const signedColors=x=>x==null?"muted":x<0?"down":x>0?"up":"blue"
let mini=true
function timeline(points,valid,formatter){
 const field=el("at"),tiles=el("tiles")
 tiles.replaceChildren()
 field.min=0;field.max=points.length-1
 const high=Math.max(...points.map(x=>Math.abs(x.v||0)),1)
 put("start",points[0].start);put("last",points.at(-1).start)
 const targets=points.map((p,i)=>{
  const slot=fill(tiles,"div","interval "+signedColors(p.v),"")
  const bar=fill(slot,"i",p.v==null?"absent":p.v===0?"idle":p.v<0?"cost":"gain","")
  if(p.v!=null && p.v!==0)bar.style.height=(46*Math.abs(p.v)/high)+"%"
  if(p.v==null)bar.textContent="?"
  slot.title=p.start+" UTC · "+formatter(p.v)
  slot.onclick=()=>{field.value=i;field.oninput()}
  return slot
 })
 field.oninput=()=>{
  const i=+field.value
  const p=points[i]
  targets.forEach((v,j)=>v.classList.toggle("active",i===j))
  put("time",p.start+" → "+p.end+" UTC")
  put("delta",formatter(p.v));el("delta").className=signedColors(p.v)
  put("reason",p.why)
  field.setAttribute("aria-valuetext",el("time").textContent+" "+formatter(p.v)+" "+p.why)
 }
 field.value=Math.max(0,points.findIndex(valid))
 field.oninput()
}
function micro(){
 const p=dataset.route,h=val("period"),name=h[0]+"."+val("branch")+"."+val("fee")+(h==="3s"?".separate":"")
 const q=p.branches[name],main=name===p.primary
 const z=q.matched,r=q.valid,notes=q.coverage,vs=q.versus
 const diff=vs.total==null?null:vs.total/3
 const words={incomplete:"Incomplete",failed:"Below hurdle",fragile:"Fragile",positive_one_day:"Positive for one day"}
 const stop=q.overlap?"This schedule overlaps. No $8 account is calculated.":q.path?.ending!=null?"After all priced choices, the hypothetical $8 would end at "+cash(q.path.ending,5)+".":q.path?"The account could only fund "+q.path.eligible+" starts. No ending balance is shown.":"An unpriced choice means the ending balance is unknown."
 const phrase=q.verdict==="incomplete"?"Gaps prevent a full answer.":q.verdict==="positive_one_day"?"Passed for this day only.":q.verdict==="fragile"?"The advantage failed a check.":"Both comparisons must be positive."
 set({scope:"Raydium · 3 candidates and a separate SOL comparison",
  metric:z.n===q.n?"Selected quotes vs cash · net":"Partial sum vs cash · matched only",
  headline:pennies(z.total),status:words[q.verdict],
  math:z.n+" of "+q.n+" starts had quotes for all three. Each bar shows the selected result. A question mark means a comparison is missing.",
  marker:main?"Primary test":"Separate comparison",finding:phrase,
  costEffect:z.n?"Compared with the average of the three candidates, the selections differed by "+pennies(diff)+". Removing the largest such difference leaves "+pennies(vs.without==null?null:vs.without/3)+".":"There are no fully comparable intervals. Missing outcomes do not count as zero.",
  challenge:stop,guard:"Each order uses 62¢ out of $8. Reusing a token account is an assumption. Minimum outputs include the quoted slippage limit. They can still change before a fill.",
  reset:"Restore primary test"})
 el("headline").className="huge "+signedColors(z.total)
 group("facts",[["Gains vs cash",z.positive+" / "+z.n],["Vs three-name mean",pennies(diff)],["Without best interval",pennies(z.without)]])
 const holds=p.holds[val("branch")+"."+val("fee")]
 const balance=h==="1"?q.path?.ending:null
 const rows=Object.entries(holds).sort(([a],[b])=>a.localeCompare(b)).map(([k,v])=>[k,pennies(v),
   balance!=null && v!=null?pennies(balance-8000000-v):"Unavailable"])
 group("holdNames",rows.map(([k,v])=>[k,v]))
 group("holdCompare",rows.map(([k,v,d])=>[k,d]))
 put("holdInfo",balance!=null?"Each comparison uses the single 20-hour trade over the same period.":"The comparison requires a complete, affordable sequence of hourly choices. It is unavailable in this view.")
 const selected=new Map(q.points.map(r=>[r.i,r]))
 timeline(q.schedule.map(i=>{
  const v=selected.get(i)
  const a=v?.peer!=null?v.value:null
  const why=!v?"Earlier choice or later price missing.":v.peer==null?v.name+" had a priced outcome but at least one comparison was unavailable.":v.name+" · "+pennies(v.peer/3)+" relative to the equal three-name average."
  return {v:a,start:time(i),end:time(i+Number(h[0])),why}
 }),x=>x.v!=null,pennies)
 set({deeper:"What was missing?",deeperLabel:q.n+" scheduled starts",
 aTitle:"Selection coverage",aIntro:"Rank JUP, PYTH and RAY by immediate resale. Apply that choice to the next opening only.",
 aExplain:"If the choice is priced, keep it in the separate total even if a comparison name is missing.",
 bTitle:"Same units, different exits",bIntro:"Waiting and SOL comparisons each use their own matched openings.",
 bExplain:"Differences are sums after charges. The immediate and delayed sales use the same token quantity. Pool changes include every priced candidate, the warm-up and overlapping starts for this duration. A new pool is allowed if the token and quantity match."})
 group("aList",[["Prior choice unavailable",notes.no_signal||0],["Selected lot missing",notes.choice_unavailable||0],["Peer missing",notes.peer_unavailable||0],
  ["Priced selections / scheduled starts",r.n+" / "+q.n],["Sum for priced selections",pennies(r.total)]])
 group("bList",[["Later vs immediate · "+q.wait.n,pennies(q.wait.total)],["Compared with SOL · "+q.wsol.n,pennies(q.wsol.total)],
 ["Vs cash · first half",pennies(z.first)],["Vs cash · second half",pennies(z.second)],
 ["Pool changes across all candidate rows",q.changes+" / "+q.observed]])
 el("observations").hidden=false
 set({clockTitle:"Cash required before the first buy",clockNote:"Standard 0.31¢ buy charge · $62 per SOL assumed. The 80¢ initial limit includes locked cash.",clockLabel:"Deposit example · lamports each"})
 const option=el("clock")
 option.replaceChildren()
 for(const [i,v] of p.setup.entries())fill(option,"option","",v.count===0?"Reuse · no deposit":v.count+" × "+v.deposit_lamports.toLocaleString("en-US")).value=i
 // A zero-deposit case is identical under either locked-capital assumption.
 for(let i=option.options.length-1;i>0;i--)if(!p.setup[i].count)option.remove(i)
 option.onchange=()=>{
  const s=p.setup[Number(option.value)]
  group("meta",[["Temporarily locked",cash(s.locked,6)],["First outlay",cash(s.first_outlay,6)],["Fits 80¢ limit",s.fits_first_cap?"Yes":"No"]])
  put("focus","The example uses the standard charge regardless of the cost selector. Deposits may be recoverable. "+p.absent+" of 22 visits were absent. Price requests sent across all tests were "+p.requests+". No actual token balance or account setup was checked.")
 }
 option.onchange()
}
function big(){
 const p=dataset.catalog,alt=val("alt"),b=val("bps"),key="net"+b
 const w=p.screens.broad,a=p.screens[alt],diff=a.diff[b]
 const cashOnly=alt==="liquid"?"volume screen":"same ranking"
 const panels=dataset.carry["broad_"+b],z=dataset.ceiling[b]
 const valid=a.count
 const positive=diff.amount>0
 set({scope:"Public catalog · first 2,000 entries compared with the first 100",
  metric:valid===11?"Wider minus smaller · net":"Partial difference · shared intervals",
  headline:diff.amount!=null?dollars(diff.amount):blank,
  status:valid+" / 11 shared",
  math:"Bars show the difference in net gain per two-hour period. The first 100 ranks use the "+cashOnly+". Each comparison starts afresh.",
  marker:"Fixed tickets · "+(b==="20"?"0.20%":"0.50%")+" each way",
  finding:!valid?"No matched comparison.":positive?"Wider selection did better here.":diff.amount===0?"No measurable difference.":"Wider selection trailed here.",
  costEffect:valid?"The wider list finished ahead "+diff.better+" times in "+valid+" shared comparisons. The sum of differences is separate from a continuous account.":"Missing prices or missing lists prevent calculation of a common result.",
  challenge:"All 11 periods, wider list only. "+(w.total[b]===null?"Total withheld because a period is incomplete.":"The sum is "+dollars(w.total[b])+" vs idle cash. "+w.active+" periods held at least one name."),
  guard:"An idle interval counts as zero. Unknown exits stay missing. Stocks, orders and the $8 wallet are outside this reference-price study.",
  reset:"Restore wider comparison"})
 el("headline").className="huge "+signedColors(diff.amount)
 const mark=i=>time(i*2,"40")
 timeline(w.series.map((row,i)=>{
   const y=a.series[i],v=row[key]==null||y[key]==null?null:row[key]-y[key]
   const note=(k,d)=>k+" "+dollars(d[key])+" ("+d.state+" · "+d.known+"/"+d.tickets+" priced)"
   return {v,start:mark(i),end:mark(i+1),why:note("Wide",row)+" · "+note("Top 100",y)}
 }),x=>x.v!=null,dollars)
 group("facts",[["Wide lots priced",w.matched+" / "+w.slots],["Distinct priced IDs",w.distinct],["Top 100 lots priced",a.matched+" / "+a.slots]])
 set({deeper:"Where did the difference come from?",deeperLabel:"Fixed controls · same ranking",
 aTitle:"Keep a repeat holding?",aIntro:"For the wider list, compare keeping each repeat holding with selling it and buying again. Repeats count each time. Each portfolio starts with $3,100, or $620 per slot.",
 aExplain:"The charge-only check keeps quantities identical using $500 per opening slot and $600 in reserve. Unfunded paths have no final value.",
 bTitle:"What if the ranking were perfect?",bIntro:"Limit the wider list to the same number of names as the first 100. Require a price for every eligible exit.",
 bExplain:!z?"No period had complete evidence.":!z.active?"The smaller screen filled no slots on the matched periods.":"Both lists use future prices for this ideal comparison. The observed difference can be larger if the actual smaller ranking was poor."})
 const amount=x=>x.state==="complete"?dollars(x.net):"Unknown · "+x.slot.slice(0,2)+":"+x.slot.slice(2)
 group("aList",[["Repeat holdings across all visits",panels.renewals],["Keep units · net",amount(panels.carry)],
  ["Sell and repurchase · net",amount(panels.reset)],["Hold first list · net",amount(panels.hold)],
  ["Keep minus repurchase",dollars(panels.delta)],["Charges alone · smaller lots",dollars(panels.matched_delta)]])
 group("bList",[["Shared intervals",(z?.count??0)+" / 11"],["Active same-count trials",z?.active??0],
   ["Actual ranking · wider minus narrow",dollars(z?.diff)],["Perfect ranking · wider minus narrow",dollars(z?.perfect)],
   ["Extra slots at actual ranking",dollars(z?.wider)],["Uniform wider list · net",dollars(z?.uniform)]])
 const available=p.visits.filter(x=>x?.status==="complete")
 set({clockTitle:"How much did the feed cover?",clockNote:available.length+" of 12 visits were complete. A rank in a list is separate from an eligible or selected asset.",clockLabel:"Inspect a visit · UTC"})
 const choice=el("clock")
 choice.replaceChildren()
 for(let i=0;i<12;i++)fill(choice,"option","",mark(i)+" · "+(p.visits[i]?.status||"absent")).value=i
 choice.onchange=()=>{
   const v=p.visits[Number(choice.value)]
   group("meta",[["Positions",v?.positions??blank],["Distinct IDs",v?.identities??blank],["Eligible rows",v?.eligible??blank]])
   put("focus",v?("Read "+v.pages+" pages in "+tidy(v.elapsed," seconds",2)+". Oldest page sync age at finish was "+tidy(v.maxAge," seconds")+". Pages without a sync time · "+v.unsynced+". "+(v.status==="complete"?"Shared IDs in the two same-ranking lists · "+v.overlap+". ":"Shortlist withheld. ")+"Per-coin price age is unknown."):
      "No data for this visit. Intervals touching it have no complete results.")
 }
 choice.onchange()
}
function render(){
 for(const [x,on]of [["mini",mini],["wide",!mini]])el(x).setAttribute("aria-pressed",String(on))
 el("holdCard").hidden=!mini
 el("routeChoice").hidden=!mini
 el("wideChoice").hidden=mini
 if(mini)micro();else big()
 put("live",["metric","headline","status","finding"].map(k=>el(k).textContent).join(". "))
}
el("mini").onclick=()=>{mini=true;render()}
el("wide").onclick=()=>{mini=false;render()}
for(const key of ["period","branch","fee","bps","alt"])el(key).onchange=render
el("reset").onclick=()=>{
 for(const k of mini?["period","branch","fee"]:["bps","alt"])el(k).selectedIndex=0
 render()
}
render()
