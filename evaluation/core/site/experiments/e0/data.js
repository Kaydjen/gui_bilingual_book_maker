"use strict";
/* E0: everything the pages need, derived from the bundle. Nothing here is typed in; the bundle is the only source. */
const FINAL=["ok","cut","empty","error"];
const SID=/^p(\d+)\.s(\d+)$/;

function derive(){
 X={hosts:{},models:{},prompts:{},texts:{},passages:{},tests:{},tn:{}};
 B.hosts.forEach(h=>{X.hosts[h.id]=h});
 B.models.forEach(m=>{X.models[m.uid]=m});
 B.prompts.forEach(p=>{X.prompts[p.uid]=p});
 B.texts.forEach(t=>{X.texts[t.uid]=t});
 B.passages.forEach(p=>{X.passages[p.uid]=p});
 B.tests.forEach(t=>{X.tests[t.uid]=t;deriveTest(t)});
 nxSync();
}
/* the name of a request, as the server gives it: "12.A.1" for one arm, "12.m2.A.1" for several */
const reqName=(t,a,pu,k)=>t.name+"."+((t.arms||[]).length>1?"m"+(a+1)+".":"")+passOf(pu).name+"."+k;
function deriveTest(t){
 const arms=t.arms||[],reqs=t.requests||[],live=reqs.filter(r=>!r.replaced),finals=live.filter(r=>FINAL.includes(r.status));
 const items=[],rarm={};
 reqs.forEach(r=>{rarm[r.uid]=r.arm||0});
 arms.forEach((_,a)=>(t.passages||[]).forEach(pu=>{
  for(let k=1;k<=(t.repeats||1);k++){
   const mt=r=>(r.arm||0)===a&&r.passage===pu&&r.repeat===k,rs=finals.filter(mt);
   items.push({arm:a,pu,rep:k,req:rs.length?rs[rs.length-1]:null,lost:!rs.length&&live.some(r=>mt(r)&&r.status==="lost"),name:reqName(t,a,pu,k)});
  }
 }));
 const cut=finals.filter(r=>r.status==="cut"),plan=t.rerun_cut||{};
 t._={items,finals,cut,planned:cut.filter(r=>plan[r.uid]),rarm,
  af:arms.map((_,a)=>finals.filter(r=>(r.arm||0)===a)),ac:arms.map((_,a)=>cut.filter(r=>(r.arm||0)===a)),
  done:items.filter(i=>i.req).length,total:items.length};
 t._.ts=testStatus(t);
}
function testStatus(t){
 const st=B.status;
 if(st&&st.running&&st.running.test===t.uid)return "running";
 if(B.queue&&B.queue.includes(t.uid))return "queued";
 return t.state==="queued"||t.state==="running"?"paused":t.state;
}
const testList=()=>B.tests.slice().sort((a,b)=>(+a.name||0)-(+b.name||0)||String(a.name).localeCompare(String(b.name)));
const doneTests=()=>testList().filter(t=>t._.finals.length&&!["running"].includes(t._.ts));
const armOf=(t,a)=>((t.arms||[])[a||0])||{model:null,settings:{}};
const modelOf=(t,a)=>X.models[armOf(t,a).model]||{name:"?",host:"",defaults:{},limits:{}};
/* the model names of a test, one per arm */
const modelNames=t=>(t.arms||[]).map((x,a)=>modelOf(t,a).name).join(" · ");
const hostOf=m=>X.hosts[m.host]||{title:m.host,settings_schema:[],limit_kind:"",custom_model:false,models:[]};
const promptOf=t=>X.prompts[t.prompt]||{name:"?",text:"",uid:t.prompt};
const passOf=uid=>X.passages[uid]||{name:"?",sentences:[],text:"",text_v:1,uid};
const tokenKey=h=>{const s=h.settings_schema.find(x=>x.key==="max_tokens"||x.key==="max_output_tokens");return s?s.key:null};
/* a passage is shown by its title; the version letter (A, A2) only tells versions of one title apart */
const passTitle=p=>p.title||p.name;
const passDup=p=>B.passages.some(q=>q.uid!==p.uid&&passTitle(q)===passTitle(p));
const reqLabel=(t,r)=>{const p=passOf(r.passage);return passTitle(p)+(t.repeats>1?" · "+r.repeat:"")};

/* a passage cut into its paragraphs, each with its chosen units (taken from the pairs of the text version) */
function versionOf(p){const tx=X.texts[p.text];return tx&&tx.versions?tx.versions[String(p.text_v)]||null:null}
function passageParas(p){
 const v=versionOf(p),byP=new Map();
 (p.sentences||[]).forEach(id=>{const m=SID.exec(id);if(!m)return;const n=+m[1];if(!byP.has(n))byP.set(n,[]);byP.get(n).push(id)});
 return [...byP.keys()].sort((a,b)=>a-b).map(pn=>{
  const ids=byP.get(pn),pr=v&&v.pairs.find(x=>x.p===pn);
  const whole=!pr||pr.pairs==="whole";
  let units=[];
  if(!whole){
   /* one unit per pair; a matched group keeps every source id it holds (ids) and weighs by its sentence count (w),
      so one-to-one pairs share the reply as before */
   const inP=new Set(ids);
   pr.pairs.forEach(x=>{
    const gi=(x.ids||[x.id]).filter(i=>inP.has(i));
    if(gi.length)units.push({id:x.id,ids:gi,src:x.source,ref:x.reference,w:gi.length});
   });
  }
  const refText=v&&v.reference[pn-1]||"",srcText=v&&v.source[pn-1]||"";
  return {pn,ids,whole:whole||!units.length,units,refText,srcText};
 });
}
/* the output of a request: sentences per reply paragraph */
function replyParas(r){
 if(!r)return [];
 if(r.reply_split&&r.reply_split.length)return r.reply_split.map(a=>a.slice());
 return String(r.reply||"").split(/\n\s*\n/).map(s=>s.trim()).filter(Boolean).map(s=>[s]);
}
const cum=a=>{const c=[0];a.forEach(x=>c.push(c[c.length-1]+Math.max(1,x.length)));return c};
/* reply paragraph k belongs to passage paragraph k; with other counts, by share of the text */
function mapParas(reply,paras,cut){
 const n=paras.length,out=paras.map(()=>[]);
 if(!n)return out;
 if(reply.length===n||(cut&&reply.length<n)){reply.forEach((a,i)=>out[i]=a.slice());return out}
 const cr=cum(reply.map(a=>a.join(" "))),cp=cum(paras.map(p=>p.refText||p.srcText)),tr=cr[cr.length-1],tp=cp[cp.length-1];
 reply.forEach((a,i)=>{
  const mid=(cr[i]+cr[i+1])/2/tr*tp;let j=0;while(j<n-1&&mid>cp[j+1])j++;
  out[j]=out[j].concat(a);
 });
 return out;
}
/* a reply sentence may hold two source sentences joined as direct speech and the author's words
   («…?» — сердце …): it is cut there into pieces; a piece after such a cut is "weak" (may be joined back) */
const DLG=/(?<=[?!…»”"])\s+(?=[—–]\s)/;
function pieces(sent){
 const out=[];
 sent.forEach(s=>String(s).split(DLG).forEach((t,k)=>{if(t)out.push({t,weak:k>0})}));
 return out;
}
/* sentences of one paragraph, spread over its units in order. A run of units (one, or several the reply merged)
   takes a run of pieces (maybe none for one unit), chosen so the run lengths best follow the reference lengths of
   the units (refs; the unit weights w = source sentence counts when a reference is missing). Costs: length
   mismatch, an empty unit, a merge of units, a cut inside a reply sentence. Merged units show their text in the
   middle one (the second of two). */
const AL={empty:1.2,merge:0.8,weak:0.25,run:6};
function spread(sent,nu,w,refs){
 const out=Array.from({length:nu},()=>[]);
 if(!nu||!sent.length)return out;
 const pc=pieces(sent),n=pc.length,cl=[0];
 pc.forEach(p=>cl.push(cl[cl.length-1]+Math.max(1,p.t.length)));
 const tot=cl[n],ws=w&&w.length===nu?w:Array.from({length:nu},()=>1);
 const rl=refs&&refs.length===nu&&refs.every(r=>r&&String(r).trim())?refs.map(r=>String(r).length):null;
 const base=rl||ws,bt=base.reduce((a,b)=>a+b,0),cE=[0];
 base.forEach(x=>cE.push(cE[cE.length-1]+x/bt*tot));
 const INF=1e18,f=Array.from({length:nu+1},()=>new Float64Array(n+1).fill(INF)),bk=Array.from({length:nu+1},()=>new Array(n+1));
 f[0][0]=0;
 for(let j=1;j<=nu;j++)for(let i=0;i<=n;i++){
  for(let a=1;a<=Math.min(j,AL.run);a++)for(let b=0;b<=Math.min(i,AL.run);b++){
   if(!b&&a>1)continue;
   const s=i-b,pv=f[j-a][s];if(pv>=INF)continue;
   let c;
   if(!b)c=AL.empty;
   else{const L=cl[i]-cl[s],e=cE[j]-cE[j-a],d=(L-e)/(e+15);c=4*d*d+(a-1)*AL.merge+(s>0&&pc[s].weak?AL.weak:0)}
   if(pv+c<f[j][i]){f[j][i]=pv+c;bk[j][i]=[a,s]}
  }
 }
 if(f[nu][n]>=INF){pc.forEach((p,i)=>out[Math.min(nu-1,i)].push(p.t));return out}
 for(let j=nu,i=n;j>0;){const [a,s]=bk[j][i],h=j-a+Math.floor(a/2);for(let q=s;q<i;q++)out[h].push(pc[q].t);j-=a;i=s}
 return out;
}
/* the whole reading of one request: rows per passage paragraph */
function otherItem(other,item){
 const oi=other._.items;
 return oi.find(i=>i.pu===item.pu&&i.rep===item.rep&&i.arm===item.arm)||oi.find(i=>i.pu===item.pu&&i.rep===item.rep)||oi.find(i=>i.pu===item.pu);
}
function readRows(t,item,other){
 const p=passOf(item.pu),paras=passageParas(p);
 const mine=mapParas(replyParas(item.req),paras,item.req&&item.req.status==="cut");
 let theirs=null;
 if(other){
  const o=otherItem(other,item);
  theirs=o&&o.req?mapParas(replyParas(o.req),paras,o.req.status==="cut"):paras.map(()=>[]);
 }
 return paras.map((pa,i)=>{
  const row={pa,i,whole:pa.whole};
  if(pa.whole){
   row.left=theirs?theirs[i].join(" "):pa.refText;
   row.right=mine[i].join(" ");
   row.units=[{id:"p"+pa.pn,unit:"p",ref:row.left,out:[row.right].filter(Boolean)}];
  }else{
   const wu=pa.units.map(u=>u.w),ru=pa.units.map(u=>u.ref),sm=spread(mine[i],pa.units.length,wu,ru),st=theirs?spread(theirs[i],pa.units.length,wu,ru):null;
   row.units=pa.units.map((u,k)=>({id:u.id,ids:u.ids,unit:"s",ref:st?st[k].join(" "):u.ref,out:sm[k]}));
   row.paraUnit={id:"p"+pa.pn,unit:"p"};
  }
  return row;
 });
}
/* ratings of a test, as the server resolved them: grades {request, unit, anchor, grade -1|0|1|null, rank best|worst|null,
   comment} and comparisons {a, b: request uid | "reference", unit, anchor, score -2..2} */
const NOGRADE={grade:null,rank:null,comment:""};
function gradeIndex(t){
 if(!t._.gx){const ix={};(t.grades||[]).forEach(g=>{ix[[g.request,g.unit,g.anchor].join("|")]=g});t._.gx=ix}
 return t._.gx;
}
const gradeOf=(t,req,unit,anchor)=>gradeIndex(t)[[req.uid,unit,anchor].join("|")]||NOGRADE;
const hasGrade=g=>g.grade!==null||!!g.rank||!!g.comment;
/* the score of reply a against b (a request uid or "reference"); a stored the other way round reads mirrored */
function scoreOf(t,a,b,unit,anchor){
 for(const p of t.comparisons||[]){
  if(p.unit!==unit||p.anchor!==anchor)continue;
  if(p.a===a&&p.b===b)return p.score;
  if(b!=="reference"&&p.a===b&&p.b===a)return -p.score;
 }
 return null;
}

/* capacity and figures, from the bundle summary: a==null is the whole test, a number is one arm */
const NOSUM={per_day:null,reason:"no finished request yet",drop:false,cut:0};
function sumOf(t,a){
 if(a==null)return t.summary||null;
 const s=(t.arm_summaries||[])[a];
 return s||((t.arms||[]).length===1?t.summary:null)||null;
}
const capOf=(t,a)=>(sumOf(t,a)&&sumOf(t,a).capacity)||NOSUM;
function capTip(t,a){
 const c=capOf(t,a);
 if(c.per_day==null)return (c.cut?"A cut answer costs less than a full one, so the figure would be misleading. ":"")+(c.reason||"");
 const per=c.sentences_per_request?" Average "+Math.round(c.sentences_per_request*10)/10+" sentences per request.":"";
 return (c.kind==="neurons_day"?"The daily neuron limit (10,000 when none is typed) divided by neurons per request, times sentences per request.":"The smaller of the daily request limit and the daily token limit, in sentences.")+per+(c.cut?" "+pPlural(c.cut,"cut request")+" not counted.":"");
}
const stat=(t,k,a)=>(sumOf(t,a)&&sumOf(t,a)[k])||{avg:null,min:null,max:null,n:0};
const gradeCounts=(t,a)=>(sumOf(t,a)&&sumOf(t,a).grades)||{like:0,so_so:0,dislike:0,best:0,worst:0};
const scoreRef=(t,a)=>(sumOf(t,a)&&sumOf(t,a).score_ref)||{mean:null,n:0};
const commentsOf=(t,a)=>(t.grades||[]).filter(g=>g.comment&&(a==null||(t._.rarm[g.request]||0)===a)).length;
const reqWord=(s,k)=>s;
