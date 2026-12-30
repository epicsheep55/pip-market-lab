function grid() {
 const ceil = (u,v) => (u+v-1n)/v
 const ratio = (a,b) => String(a)+"/"+String(b)
 const examples=[]
 for(const p of [420000n,620000n,723662n]) for (const l of [0n,767350n,1521825n]) for(const h of [false,true]){
   const d=100000n,fee=306450000n, deposit=6129n*l, b=p*d+fee+deposit
   const f=9680325452380952n*(h?99n:100n), N=1000000000000000000n
   const first=ceil(3n*b+5n*fee,5n*d), second=ceil(7n*b+20n*fee,20n*d)
   const flat=(b+fee)/d+1n, safe=(17n*b+20n*fee)/(20n*d)+1n
   const triggered=(f*p/N*d-fee)*20n<=17n*b
   const label=[Number(p),Number(l),h,triggered]
   const gross=[Number(safe),Number(flat),Number(first),Number(second)]
   const cuts=[ratio(safe*N,p*f),ratio(flat*N,p*f),ratio(2n*first*N,p*f),ratio(4n*second*N,p*f)]
   if(first*2n*N*5n*d<6n*b*f||second*4n*N*5n*d<7n*b*f)throw 'bounds'
   examples.push({label,gross,cuts})
 }
 return examples
}
