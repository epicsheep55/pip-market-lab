const stamp=i=>["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][i%12]+" "+(2016+Math.floor(i/12))
function inspect(line,bar,y){
 const field=pick("cursor"),data=pick("chart")
 const stem=document.createElement("i");stem.className="stem"
 const dot=document.createElement("i");dot.className="dot"
 data.append(stem,dot)
 const full=current==="invest" && value("span")==="126"
 const middle=[...line].sort((a,b)=>a-b)[Math.floor(line.length/2)]
 const end=line.length-1
 field.min=full?1:0
 field.max=end
 field.value=bar?2:full?end:line.indexOf(middle)
 field.oninput=()=>{
  const i=Number(field.value),x=100*(bar?(i+.5)/(end+1):i/end)
  stem.style.left=x+"%";dot.style.left=x+"%";dot.style.top=(100*y(line[i])/180)+"%"
  let desc=""
  if(bar){
   const gross=currentWork.months[i][0]
   desc="Month "+(i+1)+" · cash "+money(gross,2)+" · after time "+money(line[i],2)
  }else if(full){
   desc=stamp(i-1)+" · "+money(line[i],2)+" against "+money(40000+i*4000)
  }else{
   desc=stamp(i)+" – "+stamp(i+Number(value("span"))-1)+" · "+money(line[i],2)
  }
  put("selected",desc)
  field.setAttribute("aria-valuetext",desc)
 }
 data.onclick=e=>{
   const bounds=data.getBoundingClientRect()
   const u=(e.clientX-bounds.left)/bounds.width
   field.value=bar?Math.floor(u*(end+1)):Math.round(u*end)
   field.oninput()
 }
 field.oninput()
}
let currentWork=null
const pick=id=>document.getElementById(id)
const value=id=>pick(id).value
const put=(id,x)=>{pick(id).textContent=x}
const show=(id,yes)=>{pick(id).hidden=!yes}
const money=(x,digits=0)=>(x<0?"−":"")+"$"+Math.abs(x).toLocaleString("en-US",{minimumFractionDigits:digits,maximumFractionDigits:digits})
const signed=x=>(x>0?"+":"")+money(x)
const percent=x=>Number(x).toFixed(2)+"%"
let current="invest"
const pages=["invest","spend","earn"]
const svg=(n,props)=>{
 const t=document.createElementNS("http://www.w3.org/2000/svg",n)
 for(const [k,v] of Object.entries(props))t.setAttribute(k,String(v))
 return t
}
function shape(line,goal,zero=0,bar=false){
 const root=pick("chart")
 root.replaceChildren()
 root.className="line"
 const hi=Math.max(...goal,...line,zero),lo=Math.min(...goal,...line,zero)
 const pad=Math.max(1,(hi-lo)*.08),bottom=lo-pad,top=hi+pad
 const y=n=>+(180-180*(n-bottom)/(top-bottom)).toFixed(3)
 const el=svg("svg",{viewBox:"0 0 800 180",preserveAspectRatio:"none",width:"100%",height:"100%"})
 const wx=(i,n)=>+(800*i/(n-1)).toFixed(3)
 function path(series){return "M"+series.map((n,i)=>wx(i,series.length)+","+y(n)).join(" L")}
 function stroke(d,cl){el.append(svg("path",{d,class:cl,fill:"none","vector-effect":"non-scaling-stroke"}))}
 for(let j=0;j<=4;j++)stroke("M0,"+45*j+" H800","grid")
 if(bar){
  line.forEach((a,i)=>el.append(svg("rect",{x:800*(i+.165)/12,y:Math.min(y(a),y(0)),width:800*.67/12,height:Math.abs(y(a)-y(0)),rx:3,class:a<0?"neg":"pos"})))
 }else{
  const gradient=svg("linearGradient",{id:"fillChart",x1:0,y1:0,x2:0,y2:1})
  for(const [v,o]of [[0,.25],[1,.005]])gradient.append(svg("stop",{offset:v,"stop-color":"#7ceec6","stop-opacity":o}))
  el.append(gradient)
  el.append(svg("path",{d:path(line)+" L800,180 L0,180 Z",fill:"url(#fillChart)"}))
  stroke(path(line),"series")
 }
 stroke("M0,"+y(zero)+" H800","origin")
 stroke(path(goal),"goal")
 root.append(el)
 const mark=(price,cl)=>{
   const p=document.createElement("span")
   p.className=cl
   p.textContent=(cl==="aim"?"Goal ":"")+money(price)
   p.style.top=Math.max(6,Math.min(94,100*y(price)/180))+"%"
   root.append(p)
 }
 mark(goal.at(-1),"aim")
 if(Math.abs(y(goal.at(-1))-y(zero))>=30)mark(zero,"zero")
 inspect(line,bar,y)
}
function numbers(...ar){
 ar.forEach(([label,v],i)=>{put("l"+"abc"[i],label);put("n"+"abc"[i],v)})
}
function panel(obj){
 for(const [k,v] of Object.entries(obj))put(k,v)
 put("announce",obj.metric+" "+obj.amount+". "+obj.subtitle+" "+obj.takeaway)
}
function investing(){
 const n=Number(value("span")),rule=value("stock")
 const r=dataset.hist[rule+"_"+value("cost")],vs=r[String(n)].map(v=>v/100)
 const full=n===126,goal=40000+4000*n
 const sorted=[...vs].sort((a,b)=>a-b)
 const hits=full?Number(vs.at(-1)>=goal):vs.filter(v=>v>=goal).length
 const bal=full?vs.at(-1):sorted[Math.floor(sorted.length/2)]
 const [won,red,decline,worstday,worst]=r.full
 const doubts={
  screen:"For each of five leaders, remove its best prior day when ranking it. Keep 20% per survivor. Simply using the original rank at the same count matched 30 of 31 picks.",
  original:"Keeping Micron’s 2026 allocation in cash cut the sole 16-month hit from $105,964 to $80,602 at standard costs. The largest gains came late.",
  dilute:"Keep the same target stock exposure as the one-day test and spread it across all five. Trading dates and daily drift still change actual exposure.",
  qqq:"Buy one growth fund at the start and hold it. A separate check found a possible missing 2020 dividend. These figures use the original archived prices.",
  cash:"One idle balance earns zero interest. The nominal amount stays intact before any withdrawals. Inflation is excluded."
 }
 const lastDate=n===12?"Jul 2025":"Mar 2025"
 const isCash=rule==="cash"
 const takeaway=full?(bal>=goal?"The full period cleared the hurdle.":"The full period fell short."):
   hits===0?"No fresh start hit the target.":"Only "+hits+" start"+(hits===1?"":"s")+" cleared the target."
 const gap=goal-bal
 panel({metric:full?"Ending balance from $40,000":"Median ending balance from $40,000",amount:money(bal),
        kind:full?"One historical path":"Historical · "+vs.length+" starts",
        subtitle:full?signed((bal-40000)/n)+" per month on average. No withdrawals.":money(Math.abs(gap))+(gap>=0?" below":" above")+" the "+money(goal)+" target over "+n+" months.",
        begin:"Jan 2016",axis:full?"Account by month":"Start month",end:full?"Jun 2026":lastDate,
        decision:"Growth · before tax",takeaway,
        meaning:full?won+" months gained at least $4,000. "+red+" lost money. "+(isCash?"There were no orders.":"Worst month was "+money(worst/100)+" in "+worstday+"."):
          (vs.filter(x=>x<40000).length)+" of "+vs.length+" starts lost money. Each point is a new account. The periods overlap, so they share many of the same days.",
        counter:doubts[rule],
        note:isCash?"Cash is the zero-return comparison. No purchase or sale charges apply.":"The company archive uses today’s survivors. Missing companies and disputed corporate actions can change the rankings. No dependable income has been shown.",
        detail:"From January 2016 to June 2026. The target adds $4,000 for each month invested, with profits retained. The company rankings use each prior calendar year. Midyear starts use that January’s list. Stocks use fractional adjusted units with a $25 order minimum and a charge for each trade, including the final sale. The historical $8 pilot cannot place those orders."})
 shape(full?[40000,...vs]:vs,full?[40000,goal]:[goal,goal],40000)
 if(full)numbers(["Target",money(goal)],["Peak decline",percent(decline)],["Losing months",red+" / 126"])
 else numbers(["Lowest",money(sorted[0])],["Highest",money(sorted.at(-1))],["Hit target",hits+" / "+vs.length])
}
function spending(){
 const f=value("fund"),late=value("delay")==="10",cost=value("fundcost")
 const a=dataset.bills[f+"_"+cost],b=a.delay
 const grid=pick("chart");grid.replaceChildren();grid.className="gridBills"
 const counts=late?[6]:a.series
 let recap=[]
 counts.forEach((count,i)=>{
  const year=document.createElement("div");year.className="year"
  const y=document.createElement("span")
  y.textContent=late?"2026":String(2021+i);year.append(y)
  recap.push(y.textContent+" ("+count+")")
  for(let m=1;m<=(late?6:12);m++){
   const h=document.createElement("b")
   h.className=m<=count?"paid":"missed"
   h.textContent=m<=count?"✓":"–"
   h.title=y.textContent+" · "+m+" "+(m<=count?"funded":"missed")
   year.append(h)
  }
  if(late)year.classList.add("compact")
  grid.append(year)
 })
 const many=counts.reduce((x,y)=>x+y,0),months=late?6:60
 const starting=late?b.before:a.start,finish=late?b.total:a.total,delta=late?b.change:a.change
 const rounding=f==="MTUM"&&!late&&cost==="base"
 panel({metric:"Modeled $4,000 bills covered",amount:(rounding?"16–17":many)+" of "+months,
  kind:late?"6 months observed":"5 years observed",
  subtitle:rounding?"17 on displayed inputs. Published rounding can remove one payment.":money(4000*many)+" spent after "+(late?"ten":"five")+" years of reinvestment.",
  begin:"✓ Funded",axis:late?"Jan – Jun 2026":"– Missed",end:late?"Jul – Dec untested":"Jan – Dec",
  decision:"Spending · $40,000 start",
  takeaway:late?"Only half a year is visible.":"Spending began after five years.",
  meaning:"Savings reached "+money(starting)+" before spending. After "+months+" months of bills, wealth was "+money(Math.abs(delta))+(delta>=0?" above":" below")+" that starting point."+(late?" The June balance includes the remaining $24,000 cash reserve.":""),
  counter:late?"This test was added after the strong period was visible. Each fund fell below its December savings at some point in those six months.":"The investment fell to "+money(a.low)+" at one year-end. "+money(a.depleted_savings)+" of the spending used up earlier savings over five years.",
  note:"The model sells fund shares to cover bills. Money allocated to bills can include earlier savings. A longer wait leaves a shorter spending test.",
  detail:"The model keeps fund distributions invested while saving. Each December, sell enough for up to twelve full $4,000 bills while leaving $40,000 after the sale and a possible later exit. Cash earns zero. The fund can still lose money. Only full payments count. Fund costs are included in reported returns. The grid uses the displayed returns. Observed payments by year were "+recap.join(", ")+". Figures are approximate."})
 numbers([late?"Dec 2025":"Dec 2020",money(starting)],["Paid out",money(4000*many)],[late?"Jun 2026":"Dec 2025",money(finish)])
}
function earning(){
 const t=value("condition")
 const zero=t==="idle"||t==="no_inquiries"
 const k=zero?(t==="idle"?"0_0_idle":"500_0_no_inquiries"):[value("price"),value("jobs"),t].join("_")
 const r=dataset.work[k]
 for(const opt of ["price","jobs"]){pick(opt).disabled=zero;pick(opt).closest("div").hidden=zero}
 currentWork=r
 const fits=r.within_time
 const hit=r.year_net>=48000 && fits
 const gap=48000-r.year_net
 panel({
  metric:"First year after costs and owner time",amount:money(r.year_net),
  kind:"Hypothetical · no clients",
  subtitle:money(Math.abs(gap))+(gap>0?" short of":" above")+" the $48,000 yearly goal. "+r.year_hits+" months cleared $4,000.",
  begin:"Month 1",axis:"After time costs",end:"Month 12",
  decision:"Work · before tax",
  takeaway:!fits?"This needs over 80 hours a month.":hit?"The arithmetic works. The price is unproven.":t==="idle"?"Doing nothing costs nothing.":"This offer misses the goal.",
  meaning:r.orders+" jobs started. "+r.collected+" paid in year one. After fees and expenses there was "+money(r.year_cash)+" in cash. "+r.year_hours+" hours at $40 take another "+money(r.year_hours*40)+" off the result.",
  counter:!fits?"The busiest month took "+r.peak_hours+" hours. Don’t count an infeasible workload.":hit?"One missing payment leaves $48,360. Missing one in each of ten collected batches leaves $39,540. Evidence of eight buyers a month at $1,250 is missing.":"Two public examples show buyers paid for dashboard work. Neither establishes demand at the prices and volume needed here.",
  note:"One proposed service repairs a sales spreadsheet. The $40,000 stays outside the service. All prices, customers and time requirements here are assumptions.",
  detail:"The first month is setup. Base delivery is six hours. Slow delivery is nine hours. After that, each active month allows 20 inquiries, 15 minutes per inquiry, 10 admin hours and the applicable project time. A month with no inquiries has no inquiry time. Budget $15 monthly plus $5 per job. Deduct 20% of the price and 2% of the remainder. Uncollected amounts stay out. A separate no-effort comparison uses no time or money. Combined setbacks halve jobs won, lose one payment per positive batch, increase delivery to nine hours and delay collection a month. The 16-month study needs up to "+money(r.float16)+" before collections for this case. No income was received."})
 shape(r.months.map(m=>m[1]),[4000,4000],0,true)
 numbers(["Year cash",money(r.year_cash)],["Time",r.year_hours+" h"],["Peak month",r.peak_hours+" h"])
}
function draw(){
 const ids=["invBox","billBox","jobBox"]
 pages.forEach((k,i)=>{const on=k===current;pick(k).setAttribute("aria-pressed",String(on));show(ids[i],on)
 document.querySelectorAll("#links ."+k).forEach(a=>a.hidden=!on)})
 show("workBtns",current==="earn")
 show("inspect",current!=="spend")
 pick("chart").onclick=null
 const fn={invest:investing,spend:spending,earn:earning}
 fn[current]()
}
pages.forEach(k=>pick(k).onclick=()=>{current=k;draw()})
document.querySelectorAll("select").forEach(x=>x.onchange=draw)
pick("high").onclick=()=>{pick("condition").value="standard";pick("price").value="1250";pick("jobs").value="8";draw()}
pick("loss").onclick=()=>{pick("condition").value="one_unpaid";draw()}
function filter(k){
 let n=0
 document.querySelectorAll(".sorts button").forEach(v=>v.setAttribute("aria-pressed",String(v.id===k)))
 document.querySelectorAll(".idea").forEach(card=>{
  card.hidden=!(k==="all"||card.dataset.kind===k)
  n+=Number(!card.hidden)
 })
 put("count",n+" proposals · Each has a specific test or reason to stop. No live trades or customer contact.")
}
document.querySelectorAll(".sorts button").forEach(v=>v.onclick=()=>filter(v.id))
draw();filter("all")
