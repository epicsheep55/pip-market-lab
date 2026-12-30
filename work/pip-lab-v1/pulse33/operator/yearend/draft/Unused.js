// Rejected before any reading. Lacked nested status checks. Never use as a data source.
async function capture(slot, symbols, api, now) {
  const newsStart = "2026-12-31T09:00:00Z"
  if (!["opening","later"].includes(slot)) throw Error("invalid slot")
  const begin = Date.parse("2026-12-31T"+(slot==="opening"?"15":"20")+":00:00Z")
  function readTime(){
    const t=now()
    if(!Number.isSafeInteger(t)|| t < begin || t >= begin+180000) throw Error("time window")
    return new Date(t).toISOString()
  }
  function good(x) { return !!x && typeof x==="object" && !Array.isArray(x) }
  function enforce(ok,what) { if(!ok) throw Error(what) }
  function fields(obj,name){
    const raw=obj?.structuredContent
    enforce(!obj?.isError && good(raw)&&good(raw.data) && raw._alpaca_mcp_security?.tool_name===name,"unverified tool")
    const data=raw.data
    for(const k of ["error","errors","message","code","exception","errorCode","isError","failed","fault"])enforce(!(k in data),"provider failure")
    if("success" in data)enforce(data.success===true,"reply refused")
    return data
  }
  function keepTime(t){return typeof t==="string" && /^[0-9T:.Z+\-]{19,38}$/.test(t)?t:null}
  enforce(Array.isArray(symbols)&&symbols.length===21&&new Set(symbols).size===21&&symbols.every(x=>/^[A-Z]{1,5}$/.test(x)),"bad roster")
  let d={slot,orders:0,research_only:true,symbols,feed:"iex",currency:"USD",started:readTime()}
  let r=await api.clock({})
  d.checked=readTime()
  r=fields(r,'get_clock')
  d.provider=keepTime(r.timestamp)
  enforce(r.is_open===true&&d.provider&&Math.abs(Date.parse(d.checked)-Date.parse(d.provider))<30000,"clock refused")
  d.open=true
  if(slot==="opening"){
    d.news_start=newsStart
    readTime()
    let n=await api.news({symbols:symbols.join(","),start:newsStart,limit:50,sort:"desc",include_content:false})
    d.news_seen=readTime()
    n=fields(n,"get_news")
    enforce(Array.isArray(n.news)&&n.news.length<=50&&(n.next_page_token==null||typeof n.next_page_token==="string"),"unverified news")
    const articles=n.news.map(a=>{
      enforce(good(a)&&!["error","errors","message","code"].some(x=>x in a),"news failure")
      const id=Number.isSafeInteger(a.id)&&a.id>0?a.id:null
      const source=typeof a.source==="string"&&/^[A-Za-z0-9.-]{1,30}$/.test(a.source)?a.source:null
      const tags=Array.isArray(a.symbols)&&a.symbols.length<=256&&a.symbols.every(x=>typeof x==="string"&&/^[A-Z0-9.:-]{1,18}$/.test(x))?a.symbols:null
      return {id,source,symbols:tags,created_at:keepTime(a.created_at),updated_at:keepTime(a.updated_at)}
    })
    d.news_page={news:articles,more:n.next_page_token!=null||articles.length===50}
  }
  d.requested=readTime()
  let qs=await api.quotes({symbols:symbols.join(","),feed:"iex",currency:"USD"})
  d.seen=readTime()
  qs=fields(qs,"get_stock_latest_quote")
  enforce(good(qs.quotes)&&Object.keys(qs.quotes).every(k=>symbols.includes(k)),"unrecognized symbols")
  for(let [k,v]of Object.entries({feed:"iex",currency:"USD",country:"US",venue:"IEX"}))enforce(!(k in qs)||qs[k]===v,"source mismatch")
  let quotes={}
  for(const [ticket,q] of Object.entries(qs.quotes)){
    enforce(good(q)&&!["error","errors","message","code"].some(x=>x in q),"quote failure")
    const out={}
    for(const k of ['ap','bp','as','bs'])out[k]=Number.isFinite(q[k])&&Math.abs(q[k])<1e12?q[k]:null
    for(const k of ['ax','bx','z','primary','currency','feed','S','symbol','country','venue']){
      if(k in q)out[k]=typeof q[k]==="string"&&/^[A-Za-z0-9_.-]{1,12}$/.test(q[k])?q[k]:null
    }
    out.c=Array.isArray(q.c)&&q.c.length<=8&&q.c.every(c=>typeof c==="string"&&/^[A-Za-z0-9 ]{1,3}$/.test(c))?q.c:null
    out.t=keepTime(q.t)
    quotes[ticket]=out
  }
  d.quote_page={quotes}
  return d
}
