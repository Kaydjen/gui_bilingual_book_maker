"use strict";
/* E0 pages: the list, Wanted, Got, the test page. */
const pk0=uid=>!!(S.e0pk&&(S.e0pk.all||S.e0pk[uid]));
/* model data while it folds away: still drawn (so it can shrink), but the box is closed */
const pkFold=uid=>!!(S.rvf&&(S.rvf==="all"||S.rvf===uid));
/* the box of model data is always in the page, so a reveal only opens it: nothing else is rebuilt */
const mdBox=(on,inner,c)=>`<div class="mdbox${c?" "+c:""}${on?" on":""}"><div class="mdbi">${inner}</div></div>`;
const VTIP="Hidden for a blind rating. Open the test and click Show model data.";
const VSHOW="Hidden for a blind rating. Open after you have rated: the models can sway your answers.";
const dots=w=>"•".repeat(Math.max(3,Math.min(9,Math.round(w/12))));
const vx=(v,w,m)=>`<span class="vx${m?" "+m:""}"${m==="cov"?` data-tip="${VTIP}"`:""}><span class="vt">${v}</span><span class="vov">${dots(w)}</span></span>`;
const vhd=(act,open,uid,tip)=>`<span class="vhd${open?" op":""}" data-act="${act}"${uid!=null?` data-uid="${uid}"`:""} data-tip="${aq(tip)}"><span>Model data</span>${CHV}</span>`;
function fold(label,meta,html,open){
 const foot=meta?'<div class="swf">'+meta.split(" · ").map(x=>"<span>"+x+"</span>").join("")+"</div>":"";
 return '<div class="sw'+(open?" so":"")+'"><button class="swh" data-sw="1"><b>'+label+'</b><span class="cr"></span></button><div class="swp">'+html+foot+"</div></div>";
}
const para=t=>`<p class="pt">${esc(t)}</p>`;
const QI={q:'<svg viewBox="0 0 16 16" class="ln"><path d="M4.5 2.5h7M4.5 13.5h7"/><path d="M5.5 2.5c0 3.2 5 3.4 5 5.5s-5 2.3-5 5.5M10.5 2.5c0 3.2-5 3.4-5 5.5s5 2.3 5 5.5"/></svg>',p:'<svg viewBox="0 0 16 16" class="ln"><path d="M5.8 4v8M10.2 4v8"/></svg>'};
const qmk=ts=>`<span class="lmk qm" data-tip="${ts==="queued"?"Waiting in the queue":"Paused"}">${ts==="queued"?QI.q:QI.p}</span>`;
const cutmk=n=>`<span class="lmk cut" data-tip="${pPlural(n,"request")} hit the token limit and stop mid-text">${SVG.tri}</span>`;

/* ---- the list: E0 only */
const goalOf=t=>String((t.notes&&t.notes.goal)||"").trim();
const goalTip=t=>aq(goalOf(t)).replace(/\n/g,"<br>");
/* how many requests the test has sent; the tip says how they went */
function reqSentHTML(t){
 const r=t.request_counts;if(!r||r.sent==null)return "";
 const n=r.sent||0,a=r.answered||0,f=r.failed||0;
 return `<span class="rq" data-tip="${n} request${n===1?"":"s"}: ${a} answered, ${f} failed">${n}</span>`;
}
function left(){
 const home=S.test==null&&!S.ps;
 let h=`<div class="xr${home?" sel":""}" data-act="exp"><span class="id">E0</span><span class="nm">Prompt</span>${RO()?"":PLUS}</div>`;
 h+=`<div class="xr run psr${S.ps?" cur":""}" data-act="pslist" data-tip="Your passages: add one, take a part of one, rename, delete"><span class="nm">Passages <span class="d">· ${B.passages.filter(p=>!p.retired).length}</span></span></div>`;
 testList().forEach(t=>{
  const ts=t._.ts,pc=t._.total?Math.round(t._.done/t._.total*100):0;
  const mk=ts==="queued"||ts==="paused"?qmk(ts):t._.cut.length&&!t._.planned.length?cutmk(t._.cut.length):ts==="done"?`<span class="lmk done" data-tip="Done">${SVG.tick}</span>`:"";
  h+=`<div class="xr run${S.test===t.uid&&!S.ps?" cur":""}" data-act="run" data-uid="${t.uid}" data-name="${aq(t.name)}"${goalTip(t)?` data-tip="${goalTip(t)}"`:""}><span class="nm">${esc(t.name)} <span class="d">· ${esc(promptOf(t).name)}</span></span>${reqSentHTML(t)}${mk}${ts==="running"?`<span class="bar live" data-tip="Running"><i style="width:${pc}%"></i></span>`:""}</div>`;
 });
 return h;
}
/* ---- Wanted */
function e0Wanted(){
 const tb=(head,rows)=>`<div class="tw e0t"><div class="ts"><table class="lt zt"><thead><tr>${head.map(x=>`<th class="${x[1]}">${x[0]}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div></div>`;
 const q=B.experiment&&B.experiment.question;
 let h=q?`<div class="lab">Question</div><p class="qtx">${esc(q)}</p>`:"";
 h+=`<div class="lab">Conditions</div>`;
 const rows=B.models.map(m=>{
  const d=m.defaults||{},host=hostOf(m),tk=tokenKey(host),cf=m.host==="cloudflare";
  const tm=d.chat_template_kwargs==null||d.chat_template_kwargs===""?"none":`<span data-tip="${aq(JSON.stringify(d.chat_template_kwargs))}">${cf?"set":"set"}</span>`;
  return `<tr><td class="zk"><div class="mc">${esc(m.name)}</div></td><td><div class="mc">${d.temperature==null?"–":d.temperature}</div></td><td><div class="mc">${tk&&d[tk]!=null?fmt(d[tk]):"–"}</div></td><td><div class="mc">${esc(d.reasoning||d.thinking_level||"default")}</div></td><td><div class="mc">${tm}</div></td><td><div class="mc dim">${esc(host.title)}</div></td></tr>`;
 }).join("");
 h+=B.models.length?tb([["Model","zk"],[`<span data-tip="Randomness of the answer. Higher is freer.">Temperature</span>`,""],[`<span data-tip="Most tokens the answer may have before it is cut.">Max tokens</span>`,""],[`<span data-tip="Cloudflare: reasoning mode. Google: thinking level.">Reasoning</span>`,""],[`<span data-tip="An extra switch that some models accept besides the usual settings (chat_template_kwargs). The value is sent as it is. “none” means nothing extra is sent.">Template</span>`,""],["Host",""]],rows):`<p class="prose" style="text-align:center">No model yet</p>`;
 h+=`<div class="lab">Measured by</div>`+tb([["Measure","zk"],["By","zr"]],
  [["Like, so-so or dislike, best and worst, and a score against the reference, by sentence","you"],["Neurons per request","script"],["Sentences per day","script"]].map(x=>`<tr><td class="zk"><div class="mc">${x[0]}</div></td><td class="zr"><div class="mc dim">${x[1]}</div></td></tr>`).join(""));
 h+=`<div class="lab">Decision rule</div><p class="prose" style="font-size:15px;text-align:center">A model below ${fmt(4000)} sentences per day is dropped, with the reason recorded. For the rest the choice is the owner's judgement; there is no fixed rule.</p>`;
 return h;
}

/* ---- tips of one test: a is the arm (the model with its own settings) */
function settingsOf(t,a){
 const s=armOf(t,a).settings||{},host=hostOf(modelOf(t,a)),tk=tokenKey(host);
 const cf=host.id==="cloudflare";
 return {temp:s.temperature==null?"–":s.temperature,max:tk&&s[tk]!=null?fmt(s[tk]):"–",maxLab:cf||tk==="max_tokens"?"max tokens":"max output",
  reason:s.reasoning||s.thinking_level||"default",reasonLab:cf?"reasoning":"thinking"};
}
const finOf=(t,a)=>a==null?t._.finals:t._.af[a]||[],cutOf=(t,a)=>a==null?t._.cut:t._.ac[a]||[];
function tipsOf(t,a){
 const fn=finOf(t,a),ct=cutOf(t,a),n=fn.length,avg=n>1?`Average over ${n} requests${ct.length?" ("+(ct.length===1?"1 cut request is":ct.length+" cut requests are")+" not counted)":""}. `:"";
 const rgo=spR(t,"tokens_out",a),rgm=spR(t,"ms",a,1,1000);
 const fins={};fn.forEach(x=>{const f=x.finish||x.status;fins[f]=(fins[f]||0)+1});
 const nu=stat(t,"neurons",a);
 const neu=nu.avg==null?"Google does not bill in neurons.":`${nu.avg.toFixed(1)} neurons per request${n>1?" on average":""}.`;
 return {temp:"Randomness of the answer. Higher is freer.",reason:"How much the model thinks before it answers.",max:"Most tokens the answer may have before it is cut.",
  tok:`${avg}Tokens sent to the model and tokens it wrote back.<br>${rgo?"Tokens written, lowest to highest of its requests: "+rgo+".<br>":""}${n?"Finish reasons: "+Object.keys(fins).map(k=>fins[k]+" "+k).join(", ")+".":""}`,
  day:avg+capTip(t,a)+"<br>"+neu,time:`${avg}Time from sending the request to the last token.${rgm?"<br>Lowest to highest of its requests: "+rgm+" s.":""}`};
}
/* the spread over the repeats (lowest to highest) is only in the tooltip of the value */
const spR=(t,k,a,d,div)=>{const s=stat(t,k,a);if(!(t.repeats>1)||s.min==null||s.min===s.max)return "";const f=v=>d?(v/(div||1)).toFixed(d):fmt(v/(div||1));return f(s.min)+"–"+f(s.max)};
const cutTip=(t,a)=>{const ct=cutOf(t,a),all=finOf(t,a).length;return all===1?"The answer hit the token limit and stops mid-text, so it is not rated.":`${ct.length} of ${all} requests hit the token limit and stop mid-text. They are not rated and not counted in the averages.`};
function figs(t,a){
 const ti=stat(t,"tokens_in",a),to=stat(t,"tokens_out",a),ms=stat(t,"ms",a),c=capOf(t,a);
 return {tin:ti.avg==null?"–":fmt(ti.avg),tout:to.avg==null?"–":fmt(to.avg),time:ms.avg==null?"–":(ms.avg/1000).toFixed(1)+" s",
  day:c.per_day==null?"–":fmt(c.per_day),dayN:c.per_day};
}
/* only a cut answer takes a test out of the tables; "dropped" (too few sentences a day) is a mark and hides nothing */
function cutWhy(t,a){
 const c=capOf(t,a),ct=cutOf(t,a),pl=t._.planned.filter(r=>a==null||(r.arm||0)===a);
 return ct.length&&!pl.length&&!c.counted?"Cut at the token limit: the answer is unfinished, so it is not rated.":"";
}
function dropWhy(t,a){const c=capOf(t,a);return cutWhy(t,a)||(c.drop?"Dropped: "+c.drop_reason:"")}

/* ---- Got: one row per arm of every finished test */
const meanTxt=r=>r&&r.n?(r.mean>0?"+":r.mean<0?"\u2212":"")+Math.abs(Math.round(r.mean*100)/100)+" ("+r.n+")":"\u2013";
const armTag=(t,a)=>t.name+(t.arms.length>1?".m"+(a+1):"");
function e0Got(){
 const tests=doneTests(),rowsA=[];
 tests.forEach(t=>t.arms.forEach((_,a)=>{if(t._.af[a].length)rowsA.push({t,a})}));
 const th=(x,tip,c)=>`<th class="${c||""}"><span data-tip="${aq(tip)}">${x}</span></th>`;
 const cell=(v,tip,c)=>`<td class="${c||""}"><div class="mc">${tip?`<span data-tip="${aq(tip)}">${v}</span>`:v}</div></td>`;
 if(!rowsA.length)return `<p class="prose" style="text-align:center">No finished test yet</p>`;
 const rows=rowsA.map(({t,a})=>{
  const mc=gradeCounts(t,a),sr=scoreRef(t,a),f=figs(t,a),sg=settingsOf(t,a),tp=tipsOf(t,a),why=dropWhy(t,a),dm=!!cutWhy(t,a),pv=pk0(t.uid),c=commentsOf(t,a),dash=v=>dm?"—":v;
  const vc=(v,tip,cl,w)=>pv?cell(vx(v,w||26,""),tip,cl):`<td class="${cl||""}"><div class="mc">${vx(v,w||26,"cov")}</div></td>`;
  const ntot=t.passages.length*t.repeats;
  return `<tr class="go2${why?" dm0":""}" data-act="e0t" data-uid="${t.uid}">`+
   `<td class="zk"><div class="mc">${why?`<span data-tip="${aq(why)}">${esc(armTag(t,a))}</span>`:esc(armTag(t,a))}${t._.ac[a].length?`<span class="cutm sm" data-tip="${aq(cutTip(t,a))}">cut</span>`:""}</div></td>`+
   `<td><div class="mc"><span data-pcard="${t.prompt}">${esc(promptOf(t).name)}</span></div></td>`+
   cell(t.passages.length+" × "+t.repeats,`${pPlural(t.passages.length,"passage")} × ${t.repeats===1?"1 repeat":t.repeats+" repeats"} = ${pPlural(ntot,"request")}`,"zr")+
   cell(sg.temp,tp.temp)+cell(sg.max,tp.max)+cell(esc(sg.reason),tp.reason)+
   vc(esc(modelOf(t,a).name),why,"",96)+
   `<td class="zr gs"><div class="mc">${dash(mc.like)}</div></td>`+["so_so","dislike","best","worst"].map(k=>`<td class="zr"><div class="mc">${dash(mc[k])}</div></td>`).join("")+cell(dash(meanTxt(sr)),"","zr")+cell(dash(c),"","zr")+
   vc(f.tin+" / "+f.tout,tp.tok,"zr gs",48)+vc(dm?"—":f.day,tp.day,"zr",34)+vc(f.time,tp.time,"zr",30)+`</tr>`;
 }).join("");
 const GK=["like","so_so","dislike","best","worst"];
 const agg=(keyf,src)=>{const m={},cm=(B.compare||{})[src]||{};rowsA.forEach(({t,a})=>{if(cutWhy(t,a))return;const k=keyf(t,a),x=m[k]=m[k]||{n:0,c:0};x.n++;x.c+=commentsOf(t,a)});
  Object.keys(m).forEach(k=>{const g=cm[k]||{};GK.forEach(q=>m[k][q]=g[q]||0)});return m};
 const sum=(title,col,m,pc)=>`<div class="gtt">${title}</div><div class="tw e0t sm"><div class="ts"><table class="lt zt"><thead><tr><th class="zk">${col}</th>`+
  th("Tests","Tests (one per model of a test) that were rated","zr")+th("Like","Replies marked Good","zr")+th("So-so","Replies marked Not bad","zr")+th("Dislike","Replies marked Bad","zr")+th("Best","Replies marked the best of all replies at their place","zr")+th("Worst","Replies marked the worst of all replies at their place","zr")+th("Comments","Ratings with a comment","zr")+`</tr></thead><tbody>`+
  Object.keys(m).map(k=>{const x=m[k];return `<tr><td class="zk"><div class="mc">${pc?`<span data-pcard="${k}">${esc(promptOf({prompt:k}).name)}</span>`:esc((X.models[k]||{name:"?"}).name)}</div></td><td class="zr"><div class="mc">${x.n}</div></td>`+GK.map(q=>`<td class="zr"><div class="mc">${x[q]}</div></td>`).join("")+`<td class="zr"><div class="mc br">${x.c}</div></td></tr>`}).join("")+`</tbody></table></div></div>`;
 const anyPk=S.e0pk&&(S.e0pk.all||Object.keys(S.e0pk).length),allPk=S.e0pk&&S.e0pk.all;
 let h=`<div class="vrow">${vhd(anyPk?"e0hide":"e0all",anyPk,null,anyPk?"Cover the model data again":VSHOW)}</div>`;
 if(allPk)h+=`<div class="mcw">${sum("Model comparison","Model",agg((t,a)=>armOf(t,a).model,"grades_by_model"))}</div>`+pairTable();
 h+=sum("Prompt comparison","Prompt",agg(t=>t.prompt,"grades_by_prompt"),true);
 const t0=rowsA[0].t,VH="vth"+(anyPk?"":" dimh");
 h+=`<div class="gtt">All tests</div><div class="tw e0t"><div class="ts"><table class="lt zt"><thead><tr>`+
  th("Test","Test number; a test with several models has one line per model (m1, m2, ...)","zk")+th("Prompt","Saved prompt version used")+th("Requests","Passages × repeats of this model","zr")+th("Temperature",tipsOf(t0,0).temp)+th("Max tokens",tipsOf(t0,0).max)+th("Reasoning","Cloudflare: reasoning mode. Google: thinking level.")+th("Model","Model that wrote the translation",VH)+
  th("Like","Sentences and paragraphs marked Good","zr gs")+th("So-so","Marked Not bad","zr")+th("Dislike","Marked Bad","zr")+th("Best","Marked the best of all replies at their place","zr")+th("Worst","Marked the worst of all replies at their place","zr")+th("Vs reference","Mean score against the reference, from -2 to +2 (how many scores)","zr")+th("Comments","Ratings that carry a comment","zr")+
  th("Tokens","Tokens in / out of one request","zr gs "+VH)+th("Sentences / day","How many sentences fit in the daily free limit at this request size","zr "+VH)+th("Time","Time of one request","zr "+VH)+
  `</tr></thead><tbody>${rows}</tbody></table></div></div>`;
 return h;
}

/* pair marks summed over all tests, one row per pair of arms (model + settings); the score is from the first one's side */
function pairTable(){
 const key=(t,a)=>armOf(t,a).model+"|"+JSON.stringify(armOf(t,a).settings||{}),rows={};
 B.tests.forEach(t0=>{const t=X.tests[t0.uid];if(!t||t.arms.length<2)return;(t.comparisons||[]).forEach(p=>{if(p.b==="reference")return;
  let a=t._.rarm[p.a],b=t._.rarm[p.b],sc=p.score;if(a==null||b==null)return;
  let ka=key(t,a),kb=key(t,b);if(ka>kb||(ka===kb&&a>b)){[a,b]=[b,a];[ka,kb]=[kb,ka];sc=-sc}
  const r=rows[ka+"\n"+kb]=rows[ka+"\n"+kb]||{t,a,b,n:0,sum:0,c:{"-2":0,"-1":0,"0":0,"1":0,"2":0},s:0,p:0,bl:0};
  r.n++;r.sum+=sc;r.c[sc]++;r[p.unit==="s"?"s":"p"]++;if(p.blind)r.bl++;
 })});
 const ks=Object.keys(rows);if(!ks.length)return "";
 const lab=(r,a,o)=>{const s=settingsOf(r.t,a),so=settingsOf(r.t,o),d=[];
  if(modelOf(r.t,a).name===modelOf(r.t,o).name){if(s.temp!==so.temp)d.push("t "+s.temp);if(s.max!==so.max)d.push(s.maxLab+" "+s.max);if(s.reason!==so.reason)d.push(s.reason)}
  return esc(modelOf(r.t,a).name)+(d.length?` <span class="d">${esc(d.join(" · "))}</span>`:"")};
 const th=(x,tip,c)=>`<th class="${c||""}"><span data-tip="${aq(tip)}">${x}</span></th>`,td=(x,c,tip)=>`<td class="${c||""}"><div class="mc">${tip?`<span data-tip="${aq(tip)}">${x}</span>`:x}</div></td>`;
 const sg=v=>(v>0?"+":v<0?"−":"")+Math.abs(v).toFixed(1);
 return `<div class="gtt">Model pairs</div><div class="tw e0t sm"><div class="ts"><table class="lt zt"><thead><tr>`+th("First","The reply that was rated","zk")+th("Second","The reply it was compared with")+
  th("Marks","How many pair marks","zr")+th("Mean","Average mark from the first one's side: + means the first was better","zr")+th("Sentences","Marks on sentences","zr")+th("Paragraphs","Marks on paragraphs","zr")+th("Blind","Marks given while the models were hidden","zr")+`</tr></thead><tbody>`+
  ks.map(k=>{const r=rows[k];return `<tr>${td(lab(r,r.a,r.b),"zk")}${td(lab(r,r.b,r.a))}${td(r.n,"zr")}${td(sg(r.sum/r.n),"zr",["-2","-1","0","1","2"].map(v=>(v>0?"+"+v:v.replace("-","−"))+": "+r.c[v]).join(" · "))}${td(r.s,"zr")}${td(r.p,"zr")}${td(r.bl,"zr")}</tr>`}).join("")+`</tbody></table></div></div>`;
}

/* ---- the test page */
function e0Test(){
 const t=X.tests[S.test];if(!t)return "";
 const multi=t.arms.length>1,pv=pk0(t.uid),fin=t._.finals.length>0,pd=pv||pkFold(t.uid),po=pv&&!pkFold(t.uid),bo=pd;
 const nv=k=>(t.notes&&t.notes[k])||"";
 const ntip=(tip,k)=>aq(tip)+"<br>"+(nv(k)?"Your note: "+aq(nv(k)).replace(/\n/g,"<br>"):RO()?"No note":"Click to write a note");
 const nmk=k=>`<i class="nmk${nv(k)?" on":""}">${NOTEI}</i>`;
 const mts=(v,l,tip,k)=>`<div class="sw1"><div class="mt nt" data-act="note" data-nk="${k}" data-tip="${ntip(tip,k)}"><b>${v}${nmk(k)}</b><span>${l}</span></div></div>`;
 const mtv=(v,l,tip,w,k)=>pd?`<div class="sw1"><div class="mt nt vv" data-act="note" data-nk="${k}" data-tip="${ntip(tip,k)}"><b>${vx(v,w,"")}${nmk(k)}</b><span>${l}</span></div></div>`:"";
 let res="",marks="";
 if(fin){
  marks+=cutMarkHTML(t);
  if(!multi){
   const f=figs(t,0),tp=tipsOf(t,0),why=dropWhy(t,0),its=t._.items.filter(i=>i.req);
   res=mtv(f.tin+" / "+f.tout,"tokens in / out",tp.tok,48,"tok")+mtv(f.day,"sentences / day",tp.day,34,"day")+mtv(f.time,"time",tp.time,30,"time");
   if(its.length===1&&its[0].req.status==="ok"){
    const np=replyParas(its[0].req).length,mp=passageParas(passOf(its[0].pu)).length;
    if(np!==mp)marks+=`<span class="qw" data-tip="The answer has ${np} paragraphs for ${mp} in the source. The split paragraph sits next to its reference paragraph.">¶ ${np} for ${mp}</span>`;
   }
   if(why&&!t._.cut.length)marks+=`<span class="qw" data-tip="${aq(why)}">dropped</span>`;
  }else{
   const dr=t.arms.map((_,a)=>dropWhy(t,a)&&!t._.ac[a].length?"m"+(a+1)+": "+dropWhy(t,a):"").filter(Boolean);
   if(dr.length)marks+=`<span class="qw" data-tip="${aq(dr.join("<br>"))}">dropped</span>`;
  }
 }
 let h=goalHTML(t);
 if(!multi){
  const sg=settingsOf(t,0),tp=tipsOf(t,0),M=modelOf(t,0);
  h+=`<div class="thw"><div class="thd"><div class="thg">`+
   mts(sg.temp,"temperature",tp.temp,"temperature")+mts(sg.max,sg.maxLab,tp.max,"max")+mts(esc(sg.reason),sg.reasonLab,tp.reason,"reason")+
   `</div><div class="thm">${mdBox(bo,pd?`<b>${vx(esc(M.name),190,"")}</b>`:"","mdnx")}${marks?`<div class="tmk">${marks}</div>`:""}${fin?vhd("e0pk",po,t.uid,po?"Cover the model data again":VSHOW):""}</div>${mdBox(bo,`<div class="thg">${res}</div>`,"mdgx")}</div>${exportBtn(t)}</div>`;
 }else{
  /* always there (empty until the first answer), so the reading below keeps its place and is not rebuilt when it fills */
  h+=`<div class="thw"><div class="thd mm"><div class="thm">${marks?`<div class="tmk">${marks}</div>`:""}${fin?vhd("e0pk",po,t.uid,po?"Cover the model data again":VSHOW):""}</div></div>${exportBtn(t)}</div>`;
 }
 const P=promptOf(t),nt=B.tests.filter(x=>x.prompt===t.prompt).length;
 h+=`<div class="pfw"><span class="pnb${nv("prompt")?" on":""}" data-act="note" data-nk="prompt" data-tip="${nv("prompt")?"Your note on the prompt:<br>"+aq(nv("prompt")).replace(/\n/g,"<br>"):RO()?"No note on the prompt":"Write a note on the prompt"}">${NOTEI}</span>`+fold("Prompt",`${esc(P.name)} · ${words(P.text)} words · ${P.text.length} characters · used in ${nt} test${nt===1?"":"s"}`,P.text.split("\n").map(x=>`<p>${esc(x)}</p>`).join(""),!!S.sw.prompt)+"</div>";
 return h+readerHTML(t);
}
/* download icon at the right end of the test header: a menu with the two exports (not on the public page) */
function exportBtn(t){
 return RO()?"":`<span class="tex" data-act="exmenu" data-uid="${t.uid}" data-tip="Export this test">${DLIC}</span>`;
}
/* the goal of the test under the top of the page, then the owner's comment on the whole test: two lines each, the rest
   opens on a click; an empty one is a faint label while the top is hovered */
const commentOf=t=>String((t.notes&&t.notes.comment)||"").trim();
function goalHTML(t){
 const g=goalOf(t),c=commentOf(t),ro=RO();
 const full=(k,txt,lab,tip)=>`<div class="gw" data-act="note" data-nk="${k}" data-tip="${ro?tip:tip+". Click to read it whole or to change it"}"><p class="gtx">${lab?`<span class="glb">${lab}</span>`:""}${esc(txt)}</p></div>`;
 let h=g?full("goal",g,"","The goal of this test"):"";
 const em=[!g&&!ro?`<span class="gad" data-act="note" data-nk="goal">Goal</span>`:"",!c&&!ro?`<span class="gad" data-act="note" data-nk="comment">Comment</span>`:""].filter(Boolean);
 if(c)return h+(em.length?`<div class="gw em">${em.join("")}</div>`:"")+full("comment",c,"Comment","Your comment on the whole test");
 return h+(em.length?`<div class="gw em">${em.join("")}</div>`:"");
}
function cutMarkHTML(t){
 if(!t._.cut.length)return "";
 const n=t._.cut.length,all=t._.finals.length;
 let h=`<span class="cutm" data-tip="${aq(cutTip(t))}">${all>1?"cut · "+n+" of "+all:"cut"}</span>`;
 const open=t._.cut.filter(r=>!(t.rerun_cut||{})[r.uid]);
 if(open.length&&!RO()){
  const keyOf=r=>tokenKey(hostOf(modelOf(t,r.arm||0))),key=keyOf(open[0]);
  const capOfR=r=>{const host=hostOf(modelOf(t,r.arm||0)),sc=host.settings_schema.find(x=>x.key===keyOf(r));return sc&&sc.max};
  const cur=open.map(r=>+((r.settings_sent||{})[keyOf(r)])||0),n2=Math.min(...open.map((r,i)=>{const cap=capOfR(r);return cap?Math.min(cur[i]*2,cap):cur[i]*2})),room=open.some((r,i)=>{const cap=capOfR(r);return !cap||cur[i]<cap});
  const same=cur.every(c=>c===cur[0]);
  h+=`<span class="btn sm${room?"":" off"}" data-act="${room?"rerun":"nop"}" data-uid="${t.uid}" data-n="${same?n2:""}" data-tip="${room?"Send the cut requests again with more room. The cut ones stay in the record; the new answers replace them.":"The token limit is already at the largest value the host takes"}">Rerun cut requests with ${key||"max_tokens"} ${n2}</span>`;
 }else if(t._.planned.length)h+=`<span class="qw" data-tip="The new requests run when this test is queued and continued">rerun planned</span>`;
 return h;
}

/* ---- the columns: the reference on the left, one column per model (several models) or per repeat (one model) */
const COLMIN=420,COLMAX=640,STRIP=34,PGW=36;
let LAY={avail:0,fit:0,nd:0,vis:0,cw:0,refw:0,k:""},ARW="",LAYN=0;
/* while the list is hidden its reveal zone (at least RV.minW wide, RV.gap before the text) must not reach the
   reference text: the grid keeps that much room at the left edge */
/* while the list slot (#lw) still slides, the layout is counted for where it ends, so the columns glide there
   in one move (CSS transitions on --cw, --refw, width, margin) instead of jumping when it stops.
   Room #lw takes in the end: pinned 240, hidden 14 - 10 (shell.css #lw) */
function lwLeft(){
 const lw=$("lw");if(!lw)return 0;
 const now=lw.getBoundingClientRect().width+parseFloat(getComputedStyle(lw).marginRight||0);
 return (LM==="pinned"?240:4)-now;
}
function colIndent(){
 if(LM!=="hidden")return 0;const sc=$("msc");if(!sc)return 0;
 const l=sc.getBoundingClientRect().left-siteL()+lwLeft();
 return Math.max(0,Math.ceil(RV.minW+RV.gap-20-l));
}
function colAvail(){const sc=$("msc");if(sc&&sc.clientWidth)return sc.clientWidth-lwLeft()-12-colIndent();return innerWidth-28-(LM==="pinned"?250:14)-12}
function colReflow(){if(S.test!=null&&!S.ps&&document.querySelector(".cgx"))render()}
/* more columns than fit: a strip of PGW px on each side shows the cut edge of the hidden column and pages */
function colLayout(nd){
 const av0=colAvail(),open=!S.refc;
 const calc=av=>{const fit=Math.max(1,Math.floor(av/COLMIN));
  const want=S.col==="auto"?(open?Math.max(1,fit-1):Math.max(1,Math.floor((av-STRIP)/COLMIN))):+S.col;
  return {fit,vis:Math.max(1,Math.min(nd,want))}};
 let c=calc(av0),pg=0;
 if(nd>c.vis){pg=PGW;c=calc(av0-2*pg)}
 const avail=av0-2*pg,vis=c.vis;
 const cw=Math.min(COLMAX,Math.floor(open?avail/(vis+1):(avail-STRIP)/vis)),refw=open?cw:STRIP;
 LAY={avail:av0,fit:c.fit,nd,vis,cw,refw,open,pg,w:refw+vis*cw+2*pg,ind:colIndent()};
 return LAY;
}
/* the models of a test are shown in a shuffled order, fixed per test (seeded by its uid): the order they
   were set up in must not tell which column is which model in a blind rating */
function armOrder(t){
 let h=2166136261;for(const ch of String(t.uid))h=Math.imul(h^ch.charCodeAt(0),16777619)>>>0;
 const o=t.arms.map((_,a)=>a);
 for(let i=o.length-1;i>0;i--){h=Math.imul(h^(h>>>15),2246822519)>>>0;h=(h^(h>>>13))>>>0;const j=h%(i+1);[o[i],o[j]]=[o[j],o[i]]}
 return o;
}
/* the rating block of a reply (owner, review 3): at the left his own impression (like / so-so / dislike, and
   best / worst of all replies, the comment icon), at the right a comparison -2..+2 with the tile he picked
   (the reference tile first, then the columns). The two are independent and both optional. */
const NAMES={"-2":"Much worse than","-1":"Worse than","0":"Same","1":"Better than","2":"Much better than"};
/* the word on a hover: it names the compared reply against this one, so a score for this reply is turned round */
const cmpWord=s=>s==null?"":s===0?"Same":NAMES[-s].replace(/ than$/,"");
const PW={"-2":"Much worse than","-1":"Worse than","0":"The same as","1":"Better than","2":"Much better than"};
const colId=c=>c.arm+"."+c.rep;
/* the tile a column is compared with: -1 = the reference (the default), else the index of a column */
function baseCol(t,cols,ci){
 const k=(S.pbase||{})[t.uid+":"+colId(cols[ci])];
 if(k==null||k==="ref")return -1;
 const bi=cols.findIndex(c=>colId(c)===k);
 return bi>=0&&bi!==ci?bi:-1;
}
const scoreTxt=s=>s==null?"":s>0?"+"+s:s<0?"−"+(-s):"0";
/* ctx: {other: the compared test or null, refn: its name for the tooltips, multi: columns of several models} */
function pairHTML(t,cols,rowsC,ci,pi,ri,unit,anchor,key,ctx){
 const rq=cols[ci].items[pi].req,gg=unit==="s"?anchor:"",other=ctx.other;
 const refReq=other?(()=>{const o=otherItem(other,cols[ci].items[pi]);return o&&o.req&&o.req.status==="ok"?o.req.uid:null})():"reference";
 const unitQ=xi=>{
  const q=cols[xi].items[pi]&&cols[xi].items[pi].req;if(!q||q.status!=="ok")return null;
  if(unit==="s"){const w=rowsC[xi][ri];if(!w||w.whole||!w.units.some(u=>u.id===anchor&&u.out.length))return null}
  return q;
 };
 let bi=ctx.multi?baseCol(t,cols,ci):-1;
 if(bi>=0&&!unitQ(bi))bi=-1;
 const bq=bi<0?refReq:cols[bi].items[pi].req.uid;
 if(!bq)return "";
 const bn=bi<0?ctx.refn:"column "+(bi+1);
 const v=scoreOf(t,rq.uid,bq,unit,anchor);
 const tile=(cls,to,tg,s,tip,click)=>{
  const w=cmpWord(s);
  return `<span class="pdt${cls}${tg?" tg":""}${s!=null?" mk":""}" data-s="pdt${cls}${tg?" tg":""}${s!=null?" mk":""}"${click?` data-act="pdot" data-ci="${ci}"`:""} data-to="${to}" data-k="${key}" data-g="${gg}" data-w="${w}" data-tip="${aq(tip)}"><i>${s==null?(to==="ref"?"R":""):scoreTxt(s)}</i></span>`;
 };
 let dts="";
 {
  const s=refReq?scoreOf(t,rq.uid,refReq,unit,anchor):null,tg=bi<0;
  dts+=tile(" ref"+(refReq?"":" na"),"ref",tg,s,ctx.refn+(s!=null?`<br>Rated: ${PW[s].toLowerCase()} ${ctx.refn}`:"")+(refReq&&!tg?`<br>Click: compare with ${ctx.refn}`:""),!!refReq&&!tg);
 }
 if(ctx.multi)cols.forEach((c,xi)=>{
  const n=xi+1;
  if(xi===ci){dts+=`<span class="pdt own" data-s="pdt own" data-tip="Column ${n}<br>This reply"><i></i></span>`;return}
  const q=unitQ(xi),qq=cols[xi].items[pi]&&cols[xi].items[pi].req,s=qq?scoreOf(t,rq.uid,qq.uid,unit,anchor):null,tg=xi===bi;
  dts+=tile(q?"":" na",xi,tg,s,`Column ${n}`+(s!=null?`<br>Rated: ${PW[s].toLowerCase()} the reply in column ${n}`:"")+(q&&!tg?`<br>Click: compare with column ${n}`:""),!!q&&!tg);
 });
 const digits=[-2,-1,0,1,2].map(s=>{
  const on=v===s,tip=s===0?"Same":`${NAMES[s]} ${bn}`;
  return `<span class="pd${on?" on":""}" data-act="pset" data-q="${rq.uid}" data-b="${bq}" data-u="${unit}" data-a="${anchor}" data-v="${s}" data-tip="${aq(tip)}${on?"<br>Click again to take it back":""}">${scoreTxt(s)}</span>`;
 }).join("");
 return `<span class="psc" data-pk="${key}|${ci}|${unit}|${anchor}" data-v="${v==null?"":v}" data-bt="${bi<0?"ref":bi}" data-k="${key}" data-g="${gg}"><span class="pdr">${dts}</span><span class="pds">${digits}</span></span>`;
}
/* thumbs: like, so-so (the same thumb on its side), dislike; the chosen one is filled */
const THU='<svg viewBox="0 0 24 24" class="thb"><path class="tf" d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/><path d="M7 10v12"/></svg>';
const THM=THU.replace('class="thb"','class="thb mid"');
const THD='<svg viewBox="0 0 24 24" class="thb"><path class="tf" d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/><path d="M17 14V2"/></svg>';
const GTIP={1:"Good",0:"Not bad","-1":"Bad"},RTIP={best:"Best of all replies here",worst:"Worst of all replies here"};
const cmTip=c=>c.tip+(c.c?"<br>Your comment: "+aq(c.c).replace(/\n/g,"<br>"):"");
/* g = the resolved grade of the reply, at = the data attributes that name it, cm = the comment icon:
   {act, at, on, tip, c: the text} */
function gradeHTML(g,at,cm){
 const rt=(v,ic)=>{const on=g.grade===v;return `<span class="rt${on?" on":""}" data-act="grade" data-v="${v}"${at} data-tip="${GTIP[v]}${on?"<br>Click again to take it back":""}">${ic}</span>`};
 const rk=(r,l)=>{const on=g.rank===r;return `<span class="rk${on?" on":""}" data-act="rank" data-r="${r}"${at} data-tip="${RTIP[r]}${on?"<br>Click again to take it back":""}">${l}</span>`};
 const c=`<span class="cmt${cm.on?" on":""}" data-act="${cm.act}"${cm.at} data-tip="${cmTip(cm)}">${BUB}</span>`;
 return `<span class="prb"><span class="prs"><span class="rtg">${rt(1,THU)}${rk("best","Best")}</span><span class="rtg">${rt(0,THM)}${c}</span><span class="rtg">${rt(-1,THD)}${rk("worst","Worst")}</span></span></span>`;
}
/* the public page: what was chosen, nothing to click */
function gradeRO(g){
 if(!hasGrade(g))return "";
 const it=[];
 if(g.grade!==null)it.push(`<span class="rt on" data-tip="${GTIP[g.grade]}">${g.grade===1?THU:g.grade===0?THM:THD}</span>`);
 if(g.rank)it.push(`<span class="rk on" data-tip="${RTIP[g.rank]}">${g.rank==="best"?"Best":"Worst"}</span>`);
 if(g.comment)it.push(`<span class="cmt on" data-tip="Comment: ${aq(g.comment).replace(/\n/g,"<br>")}">${BUB}</span>`);
 return `<div class="pr1 ro"><span class="prb"><span class="prs ro"><span class="rtg">${it.join("")}</span></span></span></div>`;
}
function colsOf(t){
 const cols=[];
 if(t.arms.length>1)armOrder(t).forEach(a=>cols.push({arm:a,rep:Math.min(t.repeats,(S.rp&&S.rp[a])||1)}));
 else for(let k=1;k<=t.repeats;k++)cols.push({arm:0,rep:k});
 return cols.map(c=>Object.assign(c,{items:t.passages.map(pu=>t._.items.find(i=>i.arm===c.arm&&i.pu===pu&&i.rep===c.rep))}));
}
function colState(t,col){
 const ts=t._.ts,st=B.status,run=st&&st.running&&st.running.test===t.uid?(st.running.requests||[st.running.request]):[];
 const its=col.items,fin=its.filter(i=>i.req);
 if(its.some(i=>!i.req&&run.includes(i.name)))return {w:"running",live:1};
 const bad=fin.filter(i=>i.req.status==="error"||i.req.status==="empty");
 if(bad.length)return {w:"error",red:1,tip:bad[0].req.status==="empty"?"The answer is empty":"The request failed"+(bad[0].req.error?": "+bad[0].req.error:"")};
 if(its.some(i=>i.lost))return {w:"lost",red:1,tip:"The server stopped before the answer came back. Run the test again."};
 if(fin.some(i=>i.req.status==="cut"))return {w:"cut",red:1,tip:"The answer hit the token limit and stops mid-text, so it is not rated."};
 if(fin.length===its.length)return {w:""};
 return {w:ts==="queued"?"waiting":ts==="running"?"waiting":ts==="paused"?"paused":ts==="failed"?"failed":"not started",tip:ts==="new"?"Not sent yet":""};
}
const stHTML=(t,col)=>{const s=colState(t,col);return `<span class="cst${s.red?" nx":""}${s.live?" live":""}"${s.tip?` data-tip="${aq(s.tip)}"`:""}>${s.w}</span>`};
const LCN=()=>S.src?"source":S.cmp==="ref"?"reference":"compared";
const chev=(d)=>`<span class="crx ${d}" data-act="refx" data-tip="${d==="cl"?"Show the "+LCN()+" column":"Hide the "+LCN()+" column"}">${CHV}</span>`;
const LNK='<svg viewBox="0 0 12 12"><path d="M5.2 6.8a2 2 0 0 0 2.8 0l1.7-1.7a2 2 0 0 0-2.8-2.8l-.6.6M6.8 5.2a2 2 0 0 0-2.8 0L2.3 6.9a2 2 0 0 0 2.8 2.8l.6-.6"/></svg>';
function colHead(t,col,ci){
 const a=col.arm,pv=pk0(t.uid),pd=pv||pkFold(t.uid),po=pv&&!pkFold(t.uid),bo=pd;
 if(t.arms.length===1)return `<div class="cgh dc" data-ci="${ci}"><span class="cn" data-tip="${t.repeats>1?"Repeat "+col.rep+" of "+t.repeats:"The one request of each passage"}">${col.rep}</span>${stHTML(t,col)}<span class="cvl"></span></div>`;
 const sg=settingsOf(t,a),tp=tipsOf(t,a),f=figs(t,a),fin=t._.af[a].length>0;
 const dots=t.repeats>1?`<span class="seg rdots" data-a="${a}" data-tip="Repeat shown in this column. Click a number, or turn the wheel here, to switch.">${Array.from({length:t.repeats},(_,k)=>`<span class="rpn${k+1===col.rep?" on":""}" data-act="rp" data-a="${a}" data-v="${k+1}">${k+1}</span>`).join("")}</span>`:"";
 const mv=(v,l,tip,w)=>`<span class="cmv" data-tip="${aq(tip)}"><b>${vx(v,w,"")}</b><i>${l}</i></span>`;
 return `<div class="cgh dc" data-ci="${ci}"><div class="cl1"><span class="cmn mdtx${po?" on":""}"${pd?` data-tip="${aq(`Model ${a+1} of this test (m${a+1} in the request names)<br>temperature ${sg.temp} · ${sg.maxLab} ${sg.max} · ${sg.reasonLab} ${sg.reason}`)}"`:""}>${pd?`<i class="an">m${a+1}</i>${vx(esc(modelOf(t,a).name),90,"")}`:""}</span>${stHTML(t,col)}</div>`+
  /* shown data keeps its place before the first answer; hidden data is not drawn at all, its box is closed */
  mdBox(bo,!pd?"":fin?`<div class="cl3">${mv(f.tin+" / "+f.tout,"tokens in / out",tp.tok,48)}${mv(f.day,"sentences / day",tp.day,34)}${mv(f.time,"time",tp.time,30)}</div>`:`<div class="cl3 e"><span class="cmv"><b>–</b><i>tokens in / out</i></span></div>`,"mdhx")+
  (dots?`<div class="cl2"><span class="rsl${S.rsync?" on":""}" data-act="rsync" data-tip="${S.rsync?"Repeats of all columns switch together. Click to switch them one column at a time.":"Switch repeats of all columns together"}">${LNK}</span>${dots}</div>`:"")+`<span class="cvl"></span></div>`;
}
/* the whole reading of the page: one grid, one row per paragraph, the reference first */
function readerHTML(t){
 const other=S.cmp!=="ref"?X.tests[S.cmp]:null,vs=other?other.uid:"reference";
 const cols=colsOf(t),nd=cols.length,L=colLayout(nd),sm=S.tmode==="s";
 S.cpos=Math.max(0,Math.min(S.cpos||0,nd-L.vis));
 const fl=flatUnits(t),cur=sm&&S.si>=0?fl.flat[S.si]:null,multi=t.arms.length>1&&nd>1;
 const ctx={other,multi,refn:other?"the compared text":"the reference"},srcM=!!S.src,cn=other?other.name+(pk0(other.uid)?" · "+modelNames(other):""):"Reference";
 const opts=[["ref","Reference"]].concat(doneTests().filter(x=>x.uid!==t.uid).map(x=>[x.uid,x.name+(pk0(x.uid)?" · "+modelNames(x):"")+" · "+promptOf(x).name]));
 let h=`<div class="tmw">${hseg([["p","Paragraph","Read whole paragraphs side by side"],["s","Sentence","Go one sentence at a time"]],S.tmode,"tmode")}`+
  (nd>1?`<span class="cgs">${hseg([["auto","Auto","As many columns as fit, at least "+COLMIN+" px wide"],["2","2","Two model columns next to the reference"],["3","3","Three model columns next to the reference"],["4","4","Four model columns next to the reference"],["5","5","Five model columns next to the reference"]],S.col,"colsw")}</span>`:"")+`</div>`;
 h+=`<div class="cgx" style="--refw:${L.refw}px;--cw:${L.cw}px;--nd:${nd};--sh:${S.cpos*L.cw-L.pg}px;width:${L.w}px;margin-left:max(${L.ind}px,calc((100% - ${L.w}px) / 2))">`;
 h+=`<div class="cgh cr">`+(L.open?`<span class="cmpb"><span class="seg lsw"><span class="cmpt${srcM?"":" on"}" data-act="cmpm" data-tip="${srcM?"Show "+(other?"the compared test":"the reference")+" on the left":"What the answers are rated against: the reference or another test. Click to choose."}"><b>${esc(cn)}</b></span><span class="${srcM?"on":""}" data-act="srcv" data-tip="Show the original text on the left. Ratings still count against ${other?"the compared test":"the reference"}.">Source</span></span>`+
  (S.dd?`<div class="ddm">${opts.map(o=>`<span class="${String(o[0])===String(S.cmp)?"on":""}" data-act="cmp" data-v="${aq(o[0])}">${esc(o[1])}</span>`).join("")}</div>`:"")+`</span>`:"")+chev(L.open?"op":"cl")+`<span class="cvl"></span></div>`;
 h+=cols.map((c,i)=>colHead(t,c,i)).join("");
 t.passages.forEach((pu,pi)=>{
  const p=passOf(pu);
  if(t.passages.length>1)h+=`<div class="cgt" data-tip="${aq(passTitle(p))}">${esc(passTitle(p))}</div>`;
  const rowsC=cols.map(c=>readRows(t,c.items[pi],other)),rows0=rowsC[0];
  rows0.forEach((row0,ri)=>{
   const pa=row0.pa,key=pi+":"+pa.pn;
   const L0=sm&&!row0.whole?`<p class="pt">${row0.units.map(u=>`<span class="sn${cur&&cur.id===u.id&&cur.pi===pi?" hl":""}" data-act="sa" data-g="${u.id}" data-pi="${pi}">${esc(srcM?(pa.units.find(x=>x.id===u.id)||{}).src||"":u.ref)}</span>`).join(" ")}</p>`:
    para(srcM?pa.srcText:row0.whole?row0.left:row0.units.map(u=>u.ref).join(" "));
   h+=`<div class="prow${sm&&S.si>=0?" hs":""}" data-r="${ri}" data-k="${key}"><div class="cc pl${L.open?"":" cl"}"${L.open?"":` data-act="refx" data-tip="Show the ${LCN()} column"`}>${L.open?L0:""}</div>`;
   cols.forEach((c,ci)=>{
    const it=c.items[pi],rq=it.req,rw=rowsC[ci][ri];
    let body="",bar="";
    if(!rq){body=""}
    else if(rq.status==="error"||rq.status==="empty"){
     body=ri===0?`<span class="qw" data-tip="${aq(rq.error||"")}">${rq.status==="error"?"The request failed":"The answer is empty"}</span>`:"";
    }else{
     const isCut=rq.status==="cut",cm=isCut&&ri===rows0.length-1?'<span class="cutm sm" data-tip="The answer ends here: it hit the token limit">cut</span>':"";
     if(sm&&!rw.whole){
      body=`<p class="pt">${rw.units.map(u=>{
       if(!u.out.length)return "";
       const m=gradeOf(t,rq,"s",u.id),rk=hasGrade(m)?(m.grade===1||m.rank==="best"?" rkb":m.grade===-1||m.rank==="worst"?" rkw":" rkc"):"";
       const tip=rk?[m.rank?RTIP[m.rank]:m.grade!==null?GTIP[m.grade]:""].filter(Boolean).concat(m.comment?["Comment: "+aq(m.comment)]:[]).join("<br>"):"";
       return `<span class="sn o${cur&&cur.id===u.id&&cur.pi===pi?" hl":""}${rk}" data-act="sa" data-ci="${ci}" data-g="${u.id}" data-pi="${pi}"${tip?` data-tip="${tip}"`:""}>${esc(u.out.join(" "))}</span>`}).join(" ")}${cm}</p>`;
     }else body=`<p class="pt">${esc(rw.whole?rw.right:rw.units.map(u=>u.out.join(" ")).join(" "))}${cm}</p>`;
     if(rq.status==="ok"){
      const whole=!sm||rw.whole,unit=whole?"p":"s",aid=whole?"p"+pa.pn:cur&&cur.pi===pi&&rw.units.some(u=>u.id===cur.id)?cur.id:null;
      if(aid){
       const m=gradeOf(t,rq,unit,aid),pk=rq.uid+":"+pa.pn,opn=whole?!!S.pc[pk]:S.scm===rq.uid;
       if(RO())bar=gradeRO(m);
       else{
        const at=` data-q="${rq.uid}" data-u="${unit}" data-a="${aid}"`;
        bar=`<div class="pr1">${gradeHTML(m,at,{act:whole?"pcom":"scm",at:whole?at+` data-k="${pk}"`:at,on:opn||!!m.comment,tip:whole?"Comment on the paragraph":"Comment on the sentence",c:m.comment})}${pairHTML(t,cols,rowsC,ci,pi,ri,unit,aid,key,ctx)}`+
         (opn?`<div class="dcm"><textarea class="field cmi" data-cm="${unit}" data-a="${aid}" data-q="${rq.uid}" placeholder="Comment">${esc(m.comment)}</textarea></div>`:"")+`</div>`;
       }
      }
     }
    }
    h+=`<div class="cc pc dc${rq?"":" ce"}" data-ci="${ci}">${body}${bar}</div>`;
   });
   h+=`</div>`;
  });
 });
 h+=`</div>`;
 const can=[S.cpos>0,S.cpos<nd-L.vis],ar=d=>`<span class="cpa ${d<0?"l":"r"}${can[d<0?0:1]?" on":""}" data-act="cpg" data-d="${d}" data-tip="${d<0?"Show the column before · key ← or A":"Show the next column · key → or D"}"><i class="cpf"><svg viewBox="0 0 12 12"><path d="${d<0?"M7.5 2L3.5 6l4 4":"M4.5 2l4 4-4 4"}"/></svg></i></span>`;
 ARW=nd>L.vis?ar(-1)+ar(1):"";
 if(sm&&fl.flat.length&&!RO()){
  const on=!!cur;
  h+=`<div class="rdock${t._.done<t._.total?" up":""}" data-free="1"><span class="dar" data-act="sstep" data-d="-1" data-tip="Previous sentence (W or Up)">${IC.up}</span><span class="dar" data-act="sstep" data-d="1" data-tip="Next sentence (S or Down)">${IC.down}</span>`+
   `<span class="rn" data-tip="Sentence that is chosen, of all the sentences of this test">${on?S.si+1:"–"} / ${fl.flat.length}</span></div>`;
 }
 return h;
}
/* the sentences of the whole test in reading order; the same for every column */
function flatUnits(t){
 const flat=[];
 (t.passages||[]).forEach((pu,pi)=>passageParas(passOf(pu)).forEach(pa=>{if(!pa.whole)pa.units.forEach(u=>flat.push({id:u.id,pi}))}));
 return {flat,vs:S.cmp!=="ref"&&X.tests[S.cmp]?S.cmp:"reference"};
}

/* ---- the page */
function main(){
 let body,cls="col wide";ARW="";
 if(S.ps){body=e0Pass();cls+=" tp"}
 else if(S.test!=null&&X.tests[S.test]){body=e0Test();cls+=" tp cgp"}
 else{if(S.test!=null)S.test=null;body=S.seg==="got"?e0Got():e0Wanted();if(S.seg==="got")cls+=" e0g"}
 let cap="";
 if(RO())cap="";
 else if(S.ps)cap=psCap();
 else if(S.test==null)cap=`<span class="fdet" data-act="newtest" data-tip="Set up a test and run it">New test</span>`;
 else{
  const t=X.tests[S.test],ts=t._.ts;
  const pz=!!(B.status&&B.status.paused);
  const b=(ts==="queued"||ts==="running")?(pz?["Continue","qcont","Start the queue again"]:["Pause","qpause","Stop after the request that is running. Continue picks the queue up again."]):["Run","trun","Put this test in the queue and start it"];
  const nx=b[1]==="trun"&&nxOn("run");
  if(t._.done<t._.total)cap=`<span class="fdet${nx?" nx":""}" data-act="${b[1]}" data-uid="${t.uid}" data-tip="${b[2]}">${b[0]}</span>`;
 }
 return `<div class="M">${fw(`<div class="sc scr" id="msc"><div class="${cls}${S.seg==="wanted"&&S.test==null&&!S.ps?" wc":""}">${body}</div></div>`)}${cap}${ARW}</div>`;
}
