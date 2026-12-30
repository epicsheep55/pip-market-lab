// Local offline rendering tests. Use the bundled Playwright dependency.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");
(async () => {
  const browser = await chromium.launch({channel:"msedge",headless:true});
  try {
    const report=[];
    for(const width of [1100,375]){
      const page=await browser.newPage({viewport:{width,height:940},offline:true});
      const errors=[];
      page.on("pageerror",e=>errors.push(e.toString()));
      await page.goto(pathToFileURL(path.join(__dirname,"Receipts.html")).href);
      const label = id=>page.locator("#"+id).innerText();
      assert.equal(await label("count"),"0 of 30");
      assert.equal(await label("total"),"₪414,834.21");
      assert.equal(await label("low"),"₪11,557.63");
      assert.equal(await page.locator("#chart circle").count(),30);
      assert.equal(await page.locator("#ledger tr").count(),30);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
      if(process.argv.includes("--proof"))await page.screenshot({path:path.join(__dirname,"proof-"+width+".png"),fullPage:true});
      await page.fill("#goal","11000");
      assert.equal(await label("count"),"30 of 30");
      await page.fill("#goal","14000");
      const middle=await label("count");
      assert.equal(middle,"17 of 30");
      await page.selectOption("#cost","none");
      assert.equal(await label("total"),"₪417,440.61");
      await page.selectOption("#cost","high");
      assert.equal(await label("total"),"₪411,716.46");
      await page.fill("#goal","1000000");
      assert.equal(await label("count"),"0 of 30");
      await page.fill("#goal","0");
      assert.equal(await page.locator("#output").isHidden(),true);
      await page.click("#reset");
      assert.equal(await label("count"),"0 of 30");
      assert.equal(await label("total"),"₪414,834.21");
      await page.click("summary");
      assert.equal(await page.locator("#ledger").isVisible(),true);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
      assert.deepEqual(errors,[]);
      report.push({width,checked_paid_months:30,coverage_at_14000:middle,default_and_alternate_costs:true,reset:true,overflow:false,errors});
      await page.close();
    }
    console.log(JSON.stringify(report));
    fs.writeFileSync(path.join(__dirname,"ViewCheck.json"),JSON.stringify(report,null,2)+"\n");
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
