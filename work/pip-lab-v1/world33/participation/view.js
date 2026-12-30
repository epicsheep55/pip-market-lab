"use strict";
(() => {
  const by = key => document.getElementById(key);
  const put = (key, value) => { by(key).textContent = value; };
  const inputs = [...by("inputs").querySelectorAll("input,select")];
  const fields = () => Object.fromEntries(inputs.map(x => [x.id, x.value]));
  const initial = fields();
  const plot = by("plot");
  let result, selected = 12, priorStop = "none", points = [];
  const groupDigits = v => v.replace(/\B(?=(\d{3})+(?!\d))/g,",");
  function money(text) {
    const sign = text.startsWith("-") ? "−" : "";
    const [whole, part=""] = text.replace("-","").split(".");
    const units = BigInt(whole) * USD + BigInt(part.padEnd(14,"0"));
    if (units > 0n && units < CENT) return sign + "<$0.01";
    const cents = (units + CENT / 2n) / CENT;
    return sign + "$" + groupDigits(String(cents / 100n)) + "." + String(cents % 100n).padStart(2,"0");
  }
  function display(key, amount) {
    put(key, money(amount));
    by(key).title = amount + " USD";
  }
  function month(n) {
    if (!result) return;
    selected = Math.max(1, Math.min(12, n));
    const i = selected - 1, x = 100 * i, y = points[i];
    by("cursor").setAttribute("d", "M"+x+" 6V161");
    by("marker").style.left = (100 * i / 11) + "%";
    by("marker").style.top = (by("chart").getBoundingClientRect().height * y / 170) + "px";
    [...by("monthLabels").children].forEach((el,j) => el.classList.toggle("on",i===j));
    put("period","Month " + selected);
    put("thisMonth",money(result.monthly[i]) + " paid");
    put("soFar",money(result.series[i]) + " total");
    plot.setAttribute("aria-valuenow",selected);
    plot.setAttribute("aria-valuetext","Month "+selected+", "+result.monthly[i]+" dollars paid, "+result.series[i]+" dollars total");
  }
  function chart() {
    // Only geometry uses floating point. Cash and comparisons stay exact.
    const maximum = Math.max(Number(result.cash), Number(result.outlay));
    const level = value => 161 - 141 * Number(value) / maximum;
    points = result.series.map(level);
    const line = points.map((y,i) => i ? "H"+i*100+" V"+y : "M0 "+y).join(" ");
    by("trace").setAttribute("d",line);
    by("area").setAttribute("d",line+" L1100 161 H0 Z");
    by("threshold").setAttribute("d","M0 "+level(result.outlay)+" H1100");
    display("lineAmount",result.outlay);
    month(selected);
    by("ledger").replaceChildren();
    result.series.forEach((value,i) => {
      const tr = document.createElement("tr");
      [i+1,result.monthly[i],value].forEach(item => {
        const td = document.createElement("td");
        td.textContent = item;
        tr.append(td);
      });
      by("ledger").append(tr);
    });
    put("exact","Exact USD amounts. Upfront "+result.outlay+", collected "+result.cash+
      ", net change "+result.net+". Gross payments "+result.gross+", cap left "+result.capLeft+".");
  }
  function render() {
    const v = fields();
    inputs.forEach(el => el.removeAttribute("aria-invalid"));
    try { result = calculate(v); }
    catch (error) {
      if (!error.field) throw error;
      result = null;
      document.body.classList.add("invalid");
      by(error.field).setAttribute("aria-invalid","true");
      by("error").hidden = false;
      put("error",error.message);
      for (const key of ["cash","net","outlay","recovered"]) {
        put(key,"—");
        by(key).removeAttribute("title");
      }
      put("payments",""); put("breakeven","Check the highlighted field");
      put("detail","No calculation until all nine inputs are valid.");
      put("limit","");
      put("loss","The full upfront payment could be lost.");
      by("test").disabled = true;
      return;
    }
    document.body.classList.remove("invalid");
    by("error").hidden = true;
    by("test").disabled = false;
    for (const key of ["cash","outlay","recovered","group","individual"]) display(key,result[key]);
    display("firstPaid",result.monthly.find(x => x !== "0") || "0");
    const short = result.gap !== "0";
    put("payments",result.count + (result.count === 1 ? " payment" : " payments"));
    display("net",short ? result.gap : result.profit);
    put("outcome",short ? "Still unrecovered" : "Profit after fees");
    by("net").classList.toggle("down",short);
    by("breakeven").classList.toggle("down",short);
    put("breakeven",short ? "Below upfront cost" : "Cost covered in month " + result.breakEven);
    const feeText = money(result.entryFee)+" entry fee · "+money(result.fee)+" collection fees";
    put("detail",feeText+(short ? " · $0 profit" : ""));
    put("percent",result.salesPct+"% of sales before fees");
    let status;
    if (v.stop === "1") status = "No payments arrive.";
    else if (v.delay === "12") status = "All receipts fall after month 12.";
    else if (result.individual === "0") status = "These sales and shares produce no payout.";
    else if (result.capLeft === "0") status = "The gross cap has been reached.";
    else if (v.stop !== "none") status = "Payments stop in month "+v.stop+".";
    else status = "The first receipt arrives in month "+(Number(v.delay)+1)+".";
    put("capNote",status+" "+money(result.gross)+" of the "+money(v.cap)+" gross cap is used.");
    const units = value => {
      const [w,f=""] = value.split(".");
      return BigInt(w)*USD+BigInt(f.padEnd(14,"0"));
    };
    const tooLow = units(result.capCash) < units(result.outlay);
    by("limit").classList.toggle("down", tooLow);
    put("limit","The lifetime cap allows at most "+money(result.capCash)+" after collection fees."+
      (tooLow ? " Even full payment falls short of the upfront cost." : " This amount is never guaranteed."));
    put("loss","With no receipts, the full "+money(result.outlay)+" remains unrecovered.");
    put("test",v.stop === "1" ? "Restore payments" : "Test no payments");
    chart();
  }
  by("reset").addEventListener("click",() => {
    inputs.forEach(el => { el.value = initial[el.id]; });
    selected = 12; priorStop = "none"; render();
  });
  by("test").addEventListener("click",() => {
    const stop = by("stop");
    if (stop.value === "1") stop.value = priorStop;
    else {priorStop=stop.value;stop.value="1";}
    render();
    by("summary").scrollIntoView({block:"center"});
  });
  for (const el of inputs) el.addEventListener("input",() => {
    if (el.id === "stop") priorStop = "none";
    selected=12;render();
  });
  function selectPosition(event) {
    const bounds = plot.getBoundingClientRect();
    month(1+Math.round(11*(event.clientX-bounds.left)/bounds.width));
  }
  plot.addEventListener("pointermove",selectPosition);
  plot.addEventListener("pointerdown",selectPosition);
  plot.addEventListener("keydown",event => {
    const map={ArrowRight:selected+1,ArrowUp:selected+1,ArrowLeft:selected-1,ArrowDown:selected-1,Home:1,End:12};
    if (Object.hasOwn(map,event.key)) { event.preventDefault();month(map[event.key]); }
  });
  window.addEventListener("resize",() => month(selected));
  render();
})();
