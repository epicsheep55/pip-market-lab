// Synthetic identities constrained by the authorized floors-04 aggregate margins.
// SHA256 a9261708308b969e487f4f422057219e69a797498590860edbd0c517f6b3b09b
// Only the first tier is required here. The other observed tier is always five.
// Every synthetic voting row is treated as healthy. No underlying records are used.
const p={"all":{"obs":1955,"assets":530,"pairs":533,"slots":4,"tiers":[{"minimum":1,"observations":115}]},"flagged":{"obs":15,"assets":8,"pairs":8,"slots":4,"tiers":[{"minimum":5,"observations":15}]},"voting":{"obs":1293,"assets":329,"pairs":332,"slots":4,"tiers":[{"minimum":1,"observations":91}]},"tracking":{"obs":662,"assets":201,"pairs":201,"slots":4,"tiers":[{"minimum":1,"observations":24}]},"by_slot":[{"obs":470,"assets":470,"pairs":470,"slots":1,"tiers":[{"minimum":1,"observations":28}]},{"obs":500,"assets":500,"pairs":500,"slots":1,"tiers":[{"minimum":1,"observations":29}]},{"obs":496,"assets":496,"pairs":496,"slots":1,"tiers":[{"minimum":1,"observations":29}]},{"obs":489,"assets":489,"pairs":489,"slots":1,"tiers":[{"minimum":1,"observations":29}]}],"by_team":{"ai":{"obs":114,"assets":29,"pairs":29,"slots":4,"tiers":[{"minimum":5,"observations":114}]},"defi":{"obs":312,"assets":80,"pairs":82,"slots":4,"tiers":[{"minimum":5,"observations":312}]},"gaming":{"obs":112,"assets":28,"pairs":28,"slots":4,"tiers":[{"minimum":1,"observations":4}]},"infrastructure":{"obs":230,"assets":59,"pairs":59,"slots":4,"tiers":[{"minimum":5,"observations":230}]},"majors":{"obs":20,"assets":5,"pairs":5,"slots":4,"tiers":[{"minimum":5,"observations":20}]},"memes":{"obs":87,"assets":22,"pairs":22,"slots":4,"tiers":[{"minimum":1,"observations":83}]},"networks":{"obs":259,"assets":65,"pairs":65,"slots":4,"tiers":[{"minimum":1,"observations":4}]},"other":{"obs":601,"assets":185,"pairs":185,"slots":4,"tiers":[{"minimum":1,"observations":24}]},"payments":{"obs":71,"assets":19,"pairs":19,"slots":4,"tiers":[{"minimum":5,"observations":71}]},"scaling":{"obs":88,"assets":22,"pairs":23,"slots":4,"tiers":[{"minimum":5,"observations":88}]},"stable":{"obs":61,"assets":16,"pairs":16,"slots":4,"tiers":[{"minimum":5,"observations":61}]}},"by_quote":{"USDC":{"obs":11,"assets":5,"pairs":5,"slots":4,"tiers":[{"minimum":5,"observations":11}]},"USDT":{"obs":1944,"assets":528,"pairs":528,"slots":4,"tiers":[{"minimum":1,"observations":115}]}}};
function incidence(rotate){
 const rows=[];
 const add=(team,id,tier,mask,quotes='TTTT')=>{
 for(let t=0;t<4;t++)if(mask[t]==='1'){
 const letter='ABCDEFGH'[id];
 const flags=rotate?['ABCD','ABEF','ABGH','ABC']:['ABCD','EFGH','ABEF','CDG'];
 const asset=team+'_'+id;
 rows.push({team,asset,pair:asset+quotes[t],t,tier,quote:quotes[t]==='T'?'USDT':'USDC',voting:!['stable','other'].includes(team),flag:team==='ai'&&id<8&&flags[t].includes(letter)});
 }};
 const reg=(team,n,miss,low=[],q={})=>{
 let k=n;
 miss.forEach((a,t)=>{while(a-->0){--k;add(team,k,low.includes(k)?1:5,['0111','1011','1101','1110'][t]);}});
 for(let i=0;i<k;i++)add(team,i,low.includes(i)?1:5,'1111',q[i]);};
 const nil=[0,0,0,0];
 reg('ai',29,[0,2,0,0]);
 reg('defi',80,[0,2,3,3],[],{0:'TTCT',1:'TCTT',2:'CCCC'});
 reg('gaming',28,nil,[0]);
 reg('infrastructure',59,[0,1,2,3]);
 reg('majors',5,nil);
 reg('memes',22,[1,0,0,0],Array.from({length:21},(_,i)=>i+1));
 reg('networks',65,[1,0,0,0],[0]);
 reg('payments',19,[0,0,1,4]);
 reg('scaling',22,nil,[],{0:'TTTC',1:'CCCC'});
 reg('stable',16,[1,1,1,0]);
 if(rotate){
 reg('other',161,[39,6,9,13]);
 for(let j=0;j<24;j++)add('other',161+j,1,['1000','0100','0010','0001'][j%4]);
 }else reg('other',185,[57,24,27,31],[0,1,2,3,4,5]);
 return rows;
}
const compare=(rows)=>{
const keys=(x,k)=>new Set(x.map(r=>r[k])).size;
function chk(g,s,k){let got=[g.length,keys(g,'asset'),keys(g,'pair'),keys(g,'t'),g.filter(x=>x.tier===1).length],want=[s.obs,s.assets,s.pairs,s.slots,s.tiers[0].minimum===1?s.tiers[0].observations:0];if(got.join()!=want.join())throw Error(k+' '+got+' '+want);}
chk(rows,p.all,'all');chk(rows.filter(x=>x.flag),p.flagged,'flagged');chk(rows.filter(x=>x.voting),p.voting,'voting');chk(rows.filter(x=>!x.voting),p.tracking,'tracking');
for(let i=0;i<4;i++)chk(rows.filter(x=>x.t===i),p.by_slot[i],i);
for(const [key,obj] of Object.entries(p.by_team))chk(rows.filter(x=>x.team==key),obj,key);
for(const [key,obj] of Object.entries(p.by_quote))chk(rows.filter(x=>x.quote==key),obj,key);
return {tierOnePairs:keys(rows.filter(x=>x.tier===1),'pair'),flagsInAll:[...new Set(rows.filter(x=>x.flag).map(x=>x.asset))].filter(a=>rows.filter(r=>r.asset===a&&r.flag).length===4).length,feasible:rows.filter(x=>x.tier<=.82).length};};
const results=[false,true].map(rotate=>{
 const rows=incidence(rotate);
 if(new Set(rows.map(x=>x.asset+'_'+x.t)).size!==rows.length)throw Error('duplicate');
 if(rows.some(r=>r.flag&&r.tier!==5))throw Error('flagged floor');
 return compare(rows);
});
console.log(JSON.stringify(results));
