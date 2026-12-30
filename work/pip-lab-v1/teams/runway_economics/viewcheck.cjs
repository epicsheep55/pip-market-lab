// Run with the bundled Playwright dependency. Only loads our offline example.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {createHash} = require("node:crypto");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");
const file = name => path.join(__dirname,name);
const parse = name => {
  const [header,...lines]=fs.readFileSync(file(name),"utf8").trimEnd().split(/\r?\n/);
  const keys=header.split(",");
  return lines.map(line=>{
    const cells=line.split(",");
    assert.equal(cells.length,keys.length);
    return Object.fromEntries(keys.map((k,i)=>[k,cells[i]]));
  });
};
const digest = name => createHash("sha256").update(fs.readFileSync(file(name))).digest("hex");
const scenarios = parse("Cases.csv");
const workload = parse("Workload.csv");
const expected = JSON.parse(fs.readFileSync(file("Workload.json"),"utf8"));
const report = {
  html:digest("Hours.html"), script:digest("viewcheck.cjs"), scenarios:digest("Cases.csv"),
  workload:digest("Workload.csv"), offline:true, display:[]
};
async function verifyArithmetic(page) {
  const result=await page.evaluate(({cases,ceilings})=>{
    const failures=[];
    const moneyCents=x=>Math.round(Number(x)*100);
    const off=(a,b)=>Array.from({length:12},(_,i)=>i+1!==a && i+1!==b);
    let synthetic=0, checked=0, edge=0;
    for(const r of cases){
      const c=compute(50_000,5000,70,+r.active_hours_per_month,off(+r.first_empty,+r.second_empty));
      const want=[r.minimum_prefund_usd,r.required_monthly_equivalent_usd,r.annual_income_deficit_usd,
                  r.year_one_unpaid_usd,r.year_one_unspent_usd].map(moneyCents);
      const got=[c.need,c.minimum,c.annualGap,c.missing,c.left];
      if(want.some((v,i)=>got[i]!==v)||c.first!==+r.first_missed_month)failures.push(r.case);
      synthetic++;
    }
    for(const r of ceilings){
      if(r.floor_valid!=="True")continue;
      const d=+r.capped_support_cents;
      const steady=Number(!compute(d,5000,70,100,off(0,0)).missing);
      let restore=0, cap=0;
      for(let a=1;a<=11;a++)for(let b=a+1;b<=12;b++){
        const m=off(a,b);
        restore+=Number(!compute(d,5000,70,120,m).missing);
        cap+=Number(!compute(d,5000,70,100,m).missing);
      }
      if(steady!==+r.steady || restore!==+r.catchup_out_of_66 || cap!==+r.capped_out_of_66)failures.push(r);
      checked+=133;
    }
    // Recreate cash feasibility from whole cents and hundredths of an hour.
    for(const share of [0,1,50000,66666,66667,142082,399999,400000]){
      for(const [rate,util] of [[1,1],[3499,73],[5000,70],[100000,100]]){
        for(const cap of [0,1,100,120,400]){
          for(const months of [off(0,0),off(1,2),off(4,7),off(11,12),Array(12).fill(false)]){
            const c=compute(share,rate,util,cap,months);
            const funded=(d,h,annual)=>{
              const cash=Math.floor(h*rate*util/10000);
              let left=d*12;
              for(const on of months){
                if(on)left+=cash;
                left-=400000;
                if(!annual && left<0)return false;
              }
              return left>=0;
            };
            if(!funded(c.minimum,cap*100,false) || (c.minimum && funded(c.minimum-1,cap*100,false)))failures.push("cent threshold");
            for(const [hours,annual] of [[c.annualHours,true],[c.dueHours,false]]){
              if(Number.isFinite(hours)){
                const h=Math.round(hours*100);
                if(!funded(share,h,annual) || (h && funded(share,h-1,annual)))failures.push("hour threshold");
              }else if(funded(share,48000000000,annual))failures.push("unattainable threshold");
            }
            edge++;
          }
        }
      }
    }
    return {synthetic,checked,edge,failures};
  },{cases:scenarios,ceilings:workload});
  assert.deepEqual(result,{synthetic:133,checked:expected.work_scenarios,edge:800,failures:[]});
  return result;
}
(async()=>{
  const browser=await chromium.launch({channel:"msedge",headless:true});
  try{
    for(const width of [1280,850,761,760,540,375,320]){
      const page=await browser.newPage({viewport:{width,height:1040},offline:true});
      const errors=[];
      page.on("pageerror",err=>errors.push(err.message));
      page.on("request",r=>{if(!r.url().startsWith("file:"))errors.push("external request");});
      await page.goto(pathToFileURL(file("Hours.html")).href);
      const val=id=>page.locator("#"+id).innerText();
      const click=id=>page.locator("#"+id).click();
      const testWidth=()=>page.evaluate(()=>{
        const table=document.querySelector(".table");
        return document.documentElement.scrollWidth<=window.innerWidth && table.scrollWidth<=table.clientWidth+1;
      });
      assert.equal(await val("verdict"),"$2,000.00 unpaid. First miss in month 2.");
      assert.equal(await val("minimum"),"$666.67");
      assert.equal(await val("yearHours"),"120.00 h");
      assert.equal(await val("dueHours"),"Unavailable");
      assert.equal(await val("surplus"),"$2,000.00");
      assert.match(await val("labor"),/\$35\.00 per total hour.*84 paid hours and 36 unpaid hours/);
      assert.equal(await page.locator("#ledger tr").count(),12);
      assert.equal(await testWidth(),true);
      if(process.argv.includes("--proof") && [1280,375].includes(width)){
        await page.screenshot({path:file("proof-"+width+".png"),fullPage:true});
      }
      if(width===1280)report.arithmetic=await verifyArithmetic(page);
      await click("late");
      assert.equal(await val("minimum"),"$500.00");
      assert.equal(await val("dueHours"),"120.00 h");
      assert.equal(await val("verdict"),"All 12 bills fit this workload.");
      await click("early");
      await page.fill("#cap","100");
      assert.equal(await val("minimum"),"$1,083.34");
      assert.equal(await val("verdict"),"$7,000.00 unpaid. First miss in month 2.");
      await click("primary");
      assert.equal(await val("yearHours"),"88.43 h");
      assert.equal(await val("dueHours"),"88.43 h");
      await click("all");
      assert.equal(await val("yearHours"),"73.70 h");
      await click("stress");
      assert.equal(await val("pot"),"$6,255.48");
      await click("none");
      assert.equal(await val("pot"),"$4,467.12");
      await page.fill("#rate","1000");
      await page.fill("#util","100");
      await page.fill("#cap","400");
      assert.equal(await testWidth(),true);
      await page.fill("#rate","0.01");
      await page.fill("#util","1");
      assert.match(await val("labor"),/^\$0\.0001/);
      assert.equal(await testWidth(),true);
      await page.fill("#share","4000");
      await page.fill("#cap","0");
      assert.equal(await val("yearHours"),"0.00 h");
      assert.equal(await val("minimum"),"$4,000.00");
      await page.fill("#rate","0");
      assert.equal(await page.locator("#output").isHidden(),true);
      assert.equal(await page.locator("#warning").isVisible(),true);
      await click("reset");
      assert.equal(await val("minimum"),"$666.67");
      await page.locator("#months button").first().press("Space");
      assert.equal(await val("receipts"),"$46,200.00");
      await page.locator("summary").click();
      assert.equal(await testWidth(),true);
      assert.deepEqual(errors,[]);
      report.display.push({width,controls:true,overflow:false,errors});
      await page.close();
    }
  }finally{
    await browser.close();
  }
  const data=JSON.stringify(report,null,2)+"\n";
  if(process.argv.includes("--record")) fs.writeFileSync(file("ViewCheck.json"),data,{flag:"wx"});
  else if(fs.existsSync(file("ViewCheck.json"))) assert.equal(fs.readFileSync(file("ViewCheck.json"),"utf8"),data);
  console.log(data);
})().catch(e=>{console.error(e);process.exitCode=1;});
