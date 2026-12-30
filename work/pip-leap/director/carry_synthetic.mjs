// Self-contained arithmetic with fixed historical cost assumptions. Synthetic movements only.
function runCostStudy() {
  const P=723662n, R=1000000n, B=998000n, charge=6129n
  const band=420000n
  const factor=B*B/R
  const ceil=(v,d)=>(v+d-1n)/d
  function check(b,label) { if (!b) throw Error(label) }
  function scenario(x,y) {
    // x and y are signed changes in parts per million.
    const a=R+x, b=R+y
    check(a>0n && b>0n, 'positive price ratio')
    const first=P*factor*a/(R*R)
    const second=P*factor*b/(R*R)
    const held=P*factor*a*b/(R*R*R)
    // Half-micro cash units preserve 3064.5 micro fixed fee per side.
    const reset=2n*(first+second-2n*(P+charge))
    const carry=2n*(held-P-charge)
    const correction=x>0n?P*factor*x/(R*R):-ceil(P*(-x),R)
    const netted=2n*(second-P-charge+correction)-(x===0n?0n:charge)
    const d=R*R*R
    const neutral=P*(R-factor)+charge*R
    const expectedCarry=2n*(neutral*R*R+P*factor*x*y)
    const errorCarry=(carry-reset)*d-expectedCarry
    check(errorCarry > -2n*d && errorCarry < 4n*d,'carry floor bounds')
    const expectedNet=2n*P*(R-factor)*(a<R?a:R)+(x===0n?2n:1n)*charge*R*R
    const errorNet=(netted-reset)*R*R-expectedNet
    check(errorNet > -2n*R*R && errorNet < 2n*R*R,'netting floor bounds')
    const nominal=x>0n ? P*B*x/(R*R) : -correction
    const money=v=>Number(v)/2
    return {
      first_pct:Number(x)/10000, second_pct:Number(y)/10000,
      reset_net:money(reset), carry_net:money(carry), netted_net:money(netted),
      carry_minus_reset:money(carry-reset), netted_minus_reset:money(netted-reset),
      hypothetical_adjustment_micro:Number(nominal),
      action:x===0n?'none':x<0n?'buy deficit':'sell surplus',
      above_hypothetical_floor:x===0n?null:nominal>=band
    }
  }
  const breakProduct=Number(P*(R-factor)+charge*R)/Number(P*factor)
  const down=(band-1n)*R/P+1n
  const up=ceil(band*R*R,P*B)
  check(scenario(-down,0n).above_hypothetical_floor && !scenario(1n-down,0n).above_hypothetical_floor,'buy boundary')
  check(scenario(up,0n).above_hypothetical_floor && !scenario(up-1n,0n).above_hypothetical_floor,'sell boundary')
  const examples=[[0,0],[10,-10],[20,-20],[-20,20],[-60,20],[60,-20],[10,10]].map(([a,b])=>scenario(BigInt(a)*10000n,BigInt(b)*10000n))
  check(examples[0].carry_net===-9021 && examples[0].reset_net===-18042,'flat')
  check(examples[1].carry_minus_reset>0 && examples[2].carry_minus_reset<0,'sign reversal')
  let probes=0
  for(let i=-99;i<=100;i+=1) for(let j=-95;j<=100;j+=5) {
      scenario(BigInt(i)*10000n, BigInt(j)*10000n)
      probes++
  }
  return {
    status:'Synthetic only. No route, trade or attainable price is inferred.',
    principal_micro:Number(P), fee_each_micro:Number(charge)/2, haircut_each_bp:20,
    units:'Monetary values in micro USD at parity. No deposit refunds or token quantity assumptions.',
    reversal_product_boundary_without_rounding:breakProduct,
    equal_opposite_movement_pct:100*Math.sqrt(breakProduct),
    hypothetical_order_floor_micro:Number(band),
    first_sell_adjustment_move_pct:Number(up)/10000,
    first_buy_adjustment_drop_pct:Number(down)/10000,
    probes,examples
  }
}

console.log(JSON.stringify(runCostStudy(),null,2))
