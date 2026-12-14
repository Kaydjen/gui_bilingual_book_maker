"use strict";
/* E0: the windows (New test, Add text, delete, stop), the note card and the prompt card. */
const MX=tip=>`<span class="mx2" data-act="mclose" data-tip="${aq(tip)}">${XIC}</span>`;
const TK='<svg viewBox="0 0 12 12"><path d="M2.5 6.3l2.3 2.3 4.7-5"/></svg>';
const SLAB={temperature:"Temperature",max_tokens:"Max tokens",max_output_tokens:"Max output tokens",reasoning:"Reasoning",chat_template_kwargs:"Template",thinking_level:"Thinking level",thinking_budget:"Thinking budget"};
const STIP={temperature:"Randomness of the answer. Higher is freer. 0 is not allowed.",
 max_tokens:"Most tokens the answer may have before it is cut.",
 max_output_tokens:"Most tokens the answer may have before it is cut. The model's thinking counts in this limit too: with a high thinking level a small limit can cut the answer.",
 reasoning:"How much the model thinks before it answers.",thinking_level:"How much the model thinks before it answers.",
 chat_template_kwargs:"An extra switch that some models accept besides the usual settings (chat_template_kwargs). The value is sent as it is, as JSON. Empty means nothing extra is sent.",
 thinking_budget:"Tokens the model may spend on thinking. Empty leaves it to the model. -1 lets the model decide."};
const LIMS={neurons_day:[["neurons_day","Neurons per day","Sentences per day is counted against it. Empty means 10,000, the free allocation that all Cloudflare models of an account share."]],
 requests_day:[["rpd","Requests per day","The free requests per day of this model"],["tpd","Tokens per day","The free tokens per day of this model. Leave empty when there is no such limit."]]};

/* ---- model choices: saved models, models the hosts list, and a free name where the host takes one */
function modelChoices(){
 const out=[];
 B.hosts.forEach(h=>{
  const items=[];
  B.models.filter(m=>m.host===h.id).forEach(m=>items.push({key:"m:"+m.uid,host:h.id,label:m.name,model:m.model,uid:m.uid,defaults:m.defaults||{},limits:m.limits||{}}));
  (h.models||[]).forEach(m=>{if(!B.models.some(x=>x.host===h.id&&x.model===m.model))items.push({key:"n:"+h.id+"|"+m.model,host:h.id,label:m.name||m.model,model:m.model,uid:null,defaults:m.defaults||{},limits:{}})});
  if(h.custom_model)items.push({key:"c:"+h.id,host:h.id,label:"Other model…",model:"",uid:null,defaults:{},limits:{},custom:true});
  out.push({host:h,items});
 });
 return out;
}
/* a dim row at the bottom of the model list: ask the host which of its models work on these keys */
function checkRows(){
 return B.hosts.filter(h=>h.check).map(h=>{
  const c=h.check,busy=c.state==="queued"||c.state==="running";
  const at=c.at?new Date(c.at).toLocaleString([],{dateStyle:"medium",timeStyle:"short"}):"";
  const tip="Sends one short request per model to see which work on these keys."+(at?"<br>Last check: "+aq(at):"<br>Not checked yet")+(c.error?"<br>Last error: "+aq(c.error):"");
  const lab=busy?"Checking…"+(c.total?" "+(c.done||0)+"/"+c.total:""):"Check models";
  return `<span class="ddsep"></span><span class="ddk${busy?" busy":""}" data-act="hcheck" data-host="${aq(h.id)}" data-tip="${tip}">${lab}</span>`;
 }).join("");
}
const choiceOf=key=>{for(const g of modelChoices())for(const i of g.items)if(i.key===key)return i;return null};
function schemaDefaults(host,defaults){
 const o={};host.settings_schema.forEach(s=>{const v=defaults&&defaults[s.key]!==undefined?defaults[s.key]:s.default;o[s.key]=v==null?"":typeof v==="object"?JSON.stringify(v):String(v)});
 return o;
}
function applyModel(f,key){
 const c=choiceOf(key);if(!c)return;
 const host=B.hosts.find(h=>h.id===c.host);
 f.mk=key;f.set=schemaDefaults(host,c.defaults);f.cm=c.custom?(f.cm||""):"";
 f.lim={};(LIMS[host.limit_kind]||[]).forEach(l=>{const v=c.limits[l[0]];f.lim[l[0]]=v==null?"":String(v)});
}
/* one arm of the form: a model with its own settings and limits */
function newArm(key){const a={mk:null,set:{},lim:{},cm:""};if(key)applyModel(a,key);return a}
const MAXARMS=8;
function newForm(){
 const live=B.passages.filter(p=>!p.retired);
 const f={arms:[],cur:0,goal:"",prompt:B.prompts.length?B.prompts[B.prompts.length-1].uid:null,edit:false,ptext:"",pas:live.length?[live[live.length-1].uid]:[],reps:1,dd:false,cp:false};
 const first=B.models[0]?"m:"+B.models[0].uid:(modelChoices().map(g=>g.items[0]).filter(Boolean)[0]||{}).key;
 f.arms.push(newArm(first));
 f._0=sig(f);
 return f;
}
/* ---- the draft: the whole New test form is kept in the browser until Add test succeeds or it is discarded */
const DKEY="evalhub.draft.e0";
const core=f=>{const o={};Object.keys(f).forEach(k=>{if(!/^(dd|cp|busy|done|_0)$/.test(k))o[k]=f[k]});return o};
const sig=f=>JSON.stringify(core(f));
function draftDrop(){S.draft=null;try{localStorage.removeItem(DKEY)}catch(e){}}
function draftSync(){
 if(typeof B==="undefined"||!B)return;
 if(S.m)S.draft=S.m;
 const f=S.draft;if(!f)return;
 if(f.done)return;
 if(sig(f)===f._0){if(!S.m)draftDrop();else try{localStorage.removeItem(DKEY)}catch(e){}return}
 try{localStorage.setItem(DKEY,JSON.stringify({open:!!S.m,z:f._0,f:core(f)}))}catch(e){}
}
function draftLoad(){
 if(RO())return;
 let r=null;try{r=JSON.parse(localStorage.getItem(DKEY)||"null")}catch(e){}
 if(!r||!r.f||!B.hosts.length)return;
 const f=r.f,n=newForm();
 f.dd=false;f.cp=false;f._0=r.z||n._0;if(f.goal==null)f.goal="";
 f.pas=(f.pas||[]).filter(u=>B.passages.some(p=>p.uid===u&&!p.retired));
 if(f.prompt&&!B.prompts.some(p=>p.uid===f.prompt))f.prompt=n.prompt;
 if(!f.arms&&f.mk!==undefined){f.arms=[{mk:f.mk,set:f.set||{},lim:f.lim||{},cm:f.cm||""}];delete f.mk;delete f.set;delete f.lim;delete f.cm}
 f.arms=(f.arms||[]).filter(a=>a&&choiceOf(a.mk)).slice(0,MAXARMS);
 if(!f.arms.length)f.arms=n.arms;
 f.cur=Math.max(0,Math.min(f.arms.length-1,+f.cur||0));
 S.draft=f;
 if(r.open&&!S.m&&!S.tx&&!S.dl){S.m=f;render()}
}
function fromTest(f,t){
 const arms=[];
 (t.arms||[]).forEach(x=>{
  const key="m:"+x.model;if(!choiceOf(key))return;
  const a=newArm(key),host=hostOf(modelOf({arms:[x]},0));
  a.set=schemaDefaults(host,x.settings);arms.push(a);
 });
 if(arms.length){f.arms=arms.slice(0,MAXARMS);f.cur=0}
 f.goal=(t.notes&&t.notes.goal)||"";f.prompt=t.prompt;if(!f.ptext.trim())f.edit=false;f.pas=t.passages.filter(u=>X.passages[u]&&!X.passages[u].retired);f.reps=t.repeats;
}
function numOrNull(s){const v=String(s).trim();if(v==="")return null;const n=Number(v);return isNaN(n)?NaN:n}
function collectSettings(f,host){
 const out={};
 for(const s of host.settings_schema){
  const raw=String(f.set[s.key]==null?"":f.set[s.key]).trim();
  if(raw===""){if(s.optional)continue;if(s.type==="choice"||s.type==="number"||s.type==="int")return {error:(SLAB[s.key]||s.key)+" is empty"};continue}
  if(s.type==="number"||s.type==="int"){
   const n=Number(raw);
   if(isNaN(n)||(s.type==="int"&&!Number.isInteger(n)))return {error:(SLAB[s.key]||s.key)+" must be a "+(s.type==="int"?"whole ":"")+"number"};
   if(s.min!=null&&n<s.min)return {error:(SLAB[s.key]||s.key)+" must be at least "+s.min};
   if(s.max!=null&&n>s.max)return {error:(SLAB[s.key]||s.key)+" must be at most "+s.max};
   out[s.key]=n;
  }else if(s.type==="json"){try{out[s.key]=JSON.parse(raw)}catch(e){return {error:(SLAB[s.key]||s.key)+" is not valid JSON"}}}
  else out[s.key]=raw;
 }
 return {settings:out};
}
const badNum=(s,v)=>{const raw=String(v==null?"":v).trim();if(raw==="")return !s.optional;const n=Number(raw);return isNaN(n)||(s.type==="int"&&!Number.isInteger(n))||(s.min!=null&&n<s.min)||(s.max!=null&&n>s.max)};

/* ---- New test window */
const DNI='<svg viewBox="0 0 12 12"><path d="M2.5 4.5L6 8l3.5-3.5"/></svg>';
/* more content below the visible part of the window: its bottom edge fades and a round button shows; both go at
   the end of the scroll and never show when everything fits. Called after every render, on scroll and on resize. */
let MORO=null;
function mdlMore(){
 const m=document.querySelector("#mdl .modal.nt2"),bd=m&&m.querySelector(".mbd");
 if(!bd||!m.querySelector(".mdn")){if(MORO){MORO.disconnect();MORO=null}return}
 m.style.setProperty("--sbw",Math.max(0,(bd.offsetWidth-bd.clientWidth)/2)+"px");
 m.classList.toggle("mmore",bd.scrollHeight-bd.clientHeight>2&&bd.scrollTop+bd.clientHeight<bd.scrollHeight-2);
 if(!bd._mo&&window.ResizeObserver){bd._mo=true;if(MORO)MORO.disconnect();MORO=new ResizeObserver(mdlMore);MORO.observe(bd);[...bd.children].forEach(c=>MORO.observe(c))}
}
document.addEventListener("scroll",e=>{if(e.target.classList&&e.target.classList.contains("mbd"))mdlMore()},true);
addEventListener("resize",mdlMore);
function testFormHTML(){
 const f=S.m,A=f.arms[f.cur],ch=choiceOf(A.mk)||{label:"",host:B.hosts[0].id},host=B.hosts.find(h=>h.id===ch.host);
 const row=(l,c,tip)=>`<div class="mrw"><span class="ml"${tip?` data-tip="${aq(tip)}"`:""}>${l}</span><div class="mcl">${c}</div></div>`;
 const hd=l=>`<span class="mshd">${l}</span>`;
 const grow=(l,c,tip)=>`<div class="pgr"><span class="pgl" data-tip="${aq(tip)}">${l}</span><div class="pgc">${c}</div></div>`;
 let b="";
 /* goal: why the test exists, optional */
 b+=`<div class="msec"><span class="mshd" data-tip="What you want to find out with this test, and why. Optional.">Goal</span><div class="pcd gcd"><div class="pbd"><textarea class="field pe gl" data-f="goal">${esc(f.goal||"")}</textarea></div></div></div>`;
 /* prompt */
 const P=f.prompt?B.prompts.find(p=>p.uid===f.prompt):null;
 const ptx=f.edit?`<textarea class="field pe" data-f="ptext"${f.ph?` style="height:${f.ph}px"`:""}>${esc(f.ptext)}</textarea>`:`<div class="ptx"${P&&!RO()?` data-act="ptxed"`:""}>${esc(P?P.text:"")}</div>`;
 const nn=B.prompts.reduce((m,p)=>Math.max(m,/^P(\d+)$/.test(p.name)?+p.name.slice(1):0),0)+1;
 b+=`<div class="msec">${hd("Prompt")}<div class="pcd"><div class="pch"><div class="ptabs">`+B.prompts.map(p=>`<span class="ptb${f.prompt===p.uid&&!f.edit?" on":""}" data-act="mprompt" data-v="${p.uid}" data-tip="Prompt ${esc(p.name)} · ${words(p.text)} words · used in ${B.tests.filter(x=>x.prompt===p.uid).length} tests">${esc(p.name)}</span>`).join("")+
  (f.edit||f.ptext.trim()?`<span class="ptb${f.edit?" on":""}"${f.edit?"":` data-act="mpres"`} data-tip="${f.edit?"Saved as a new version when the test is added. The saved prompts stay unchanged.":"Your new prompt text is kept. Click to go on writing it."}">P${nn}<span class="qw">new</span></span>`:"")+`</div>`+
  (f.edit||f.ptext.trim()?`<span class="gb" data-act="mpcancel" data-tip="Drop the new version and go back to the saved prompts">Discard changes</span>`:P?`<span class="gb" data-act="medit" data-tip="Start a new prompt version from ${esc(P.name)}. ${esc(P.name)} itself stays unchanged."><i class="gpl">+</i><span>New from ${esc(P.name)}</span></span>`:`<span class="gb" data-act="medit" data-tip="Write the first prompt"><i class="gpl">+</i><span>New prompt</span></span>`)+
  `</div><div class="pbd">${ptx}</div></div></div>`;
 /* model and its settings */
 const sg=host.settings_schema.map(s=>{
  const l=SLAB[s.key]||s.key,v=A.set[s.key]==null?"":A.set[s.key],tip=STIP[s.key]||l;
  if(s.type==="choice")return grow(l,hseg(s.choices.map(c=>[c,c]),v,"mset").replace(/data-act="mset"/g,`data-act="mset" data-k="${s.key}"`),tip);
  if(s.key==="temperature"){
   const tv=parseFloat(v),bad=badNum(s,v),mn=s.min||0.01,mx=s.max||2,st=s.step||0.05,sm=Math.round(Math.ceil(mn/st-1e-9)*st*100)/100,tp=Math.max(0,Math.min(100,((isNaN(tv)?sm:tv)-sm)/(mx-sm)*100));
   return grow(l,`<input type="range" class="rng" min="${sm}" max="${mx}" step="${st}" value="${isNaN(tv)?s.default:tv}" data-rk="${s.key}" style="--p:${tp}%"><input class="inp num${bad?" bad":""}" data-f="set" data-k="${s.key}" value="${aq(v)}"${bad?` data-tip="${aq(l)} must be from ${mn} to ${mx}"`:""}>`,tip);
  }
  if(s.type==="json")return grow(l,`<input class="inp mono" data-f="set" data-k="${s.key}" value="${aq(v)}" placeholder="none">`,tip);
  const bad=badNum(s,v),big=/max|token/.test(s.key)&&!/budget/.test(s.key),chips=big?(host.id==="cloudflare"?[["2048","2k"],["4096","4k"],["8192","8k"]]:[["4096","4k"],["8192","8k"],["16384","16k"]]):null;
  return grow(l,(chips?`<span class="seg chips">${chips.map(x=>`<span class="${String(v)===x[0]?"on":""}" data-act="mmax" data-k="${s.key}" data-v="${x[0]}">${x[1]}</span>`).join("")}</span>`:"")+`<input class="inp num${bad?" bad":""}" data-f="set" data-k="${s.key}" value="${aq(v)}"${bad?` data-tip="${aq(l)} must be from ${s.min==null?"":s.min} to ${s.max==null?"":s.max}"`:""}>`,tip);
 }).join("");
 const chipName=x=>{const c=choiceOf(x.mk)||{label:"?"};return c.custom?(x.cm||"Other model…"):c.label};
 const chipHost=x=>{const c=choiceOf(x.mk),h=c&&B.hosts.find(h=>h.id===c.host);return h?h.title:""};
 const many=f.arms.length>1;
 const chips=`<div class="mchips">${f.arms.map((x,i)=>{const on=i===f.cur,tip=(many?"Model "+(i+1)+" of the test: ":"")+chipName(x)+(chipHost(x)?" · "+chipHost(x):"")+". "+(on?"Click to choose another model.":"Click to see and change its settings.");
  return `<span class="mchp${on?" on":""}${on&&f.dd==="set"?" op":""}" data-act="${on?"mdd":"mchip"}" data-i="${i}" data-tip="${aq(tip)}">${many?`<i>m${i+1}</i>`:""}<span class="cn1">${esc(chipName(x))}</span>${on?`<span class="mcar">▾</span>`:""}${many?`<b class="mchx" data-act="mchipx" data-i="${i}" data-tip="Take this model out of the test">${XIC}</b>`:""}</span>`}).join("")}${f.arms.length<MAXARMS?`<span class="mchp add${f.dd==="add"?" op":""}" data-act="mmadd" data-tip="Add another model to the test: every model gets the same passages and repeats">+</span>`:""}</div>`;
 b+=`<div class="msec">${hd("Model")}${chips}`+
  (ch.custom?`<div class="mrw"><span class="ml" data-tip="The model name as the host knows it">Model name</span><div class="mcl"><input class="inp mono" data-f="cm" value="${aq(A.cm)}"></div></div>`:"")+
  `<div class="pg">${sg}`+
  (LIMS[host.limit_kind]||[]).map(l=>grow(l[1],`<input class="inp num lim" data-f="lim" data-k="${l[0]}" value="${aq(A.lim[l[0]]==null?"":A.lim[l[0]])}"${l[0]==="neurons_day"?` placeholder="10000"`:""}>`,l[2])).join("")+`</div></div>`;
 /* passages */
 const pl=B.passages.filter(p=>!p.retired);
 b+=`<div class="msec">${hd("Passages")}<div class="pasl">`+(pl.length?pl.map(p=>{const on=f.pas.includes(p.uid),c=passCount(p.sentences);return `<div class="mrow${on?" on":""}" data-act="mpas" data-v="${p.uid}" data-pid="${p.uid}" data-tip="Right-click: view it, start a new version from it, or retire it"><span class="ckb">${TK}</span><span class="tx">${esc(passTitle(p))}${pidTag(p)}</span><span class="n1">${pPlural(c.paras,"paragraph")}</span><span class="n2">${pPlural(c.n,"sentence")}</span></div>`}).join(""):"")+
  `</div><div class="pasb"><span class="gb${pl.length||RO()||problemsOf().length?"":" nx"}" data-act="mptx" data-tip="Paste a source text and its reference translation as a new passage"><i class="gpl">+</i><span>Add passage</span></span>`+`</div></div>`+
  `<div class="msec mrep"><div class="mset">${row("Repeats",`<span class="mstp"><span class="mlk" data-act="mrep" data-d="-1" data-tip="One repeat less">−</span><b>${f.reps}</b><span class="mlk" data-act="mrep" data-d="1" data-tip="One repeat more">+</span></span>`,`Each chosen passage is sent ${f.reps===1?"once":f.reps+" times"} within this test.`)}</div></div>`;
 const n=f.arms.length*f.pas.length*f.reps;
 let mm="";
 if(f.dd)mm=`<div class="ddm mdm">`+modelChoices().map(g=>`<span class="ddg">${esc(g.host.title)}</span>`+(g.items.length?g.items.map(i=>`<span class="${i.key===A.mk&&f.dd!=="add"?"on":""}" data-act="mmodel" data-v="${aq(i.key)}">${esc(i.label)}</span>`).join(""):"")).join("")+checkRows()+`</div>`;
 const hist=B.tests.filter(x=>x.state!=="new"||true);
 const cm=f.cp?`<div class="ddm cpm">${hist.length?hist.map(x=>`<span data-act="mcp" data-v="${x.uid}">${esc(x.name)} · ${esc(modelNames(x))} · ${esc((X.prompts[x.prompt]||{name:"?"}).name)}</span>`).join(""):`<span>No test yet</span>`}</div>`:"";
 return `<div class="mbk" data-act="mclose"></div><div class="modal nt2 ntf"><div class="mhd2"><span>${B.tests.length?`<span class="gb" data-act="mcopy" data-tip="Start from the settings of a test that was already made">Copy from test</span>`:""}</span><span class="mtt">New test</span><span class="mhr">${MX("Close without adding")}</span></div>`+
  `<div class="mscw"><div class="mbd scr">${b}</div><div class="mfade"></div><span class="mdn" data-act="mdown" data-tip="There is more below. Click to scroll down.">${DNI}</span></div><div class="mfoot c"><span class="mpl main" data-act="mrun" data-tip="${f.arms.length>1?pPlural(f.arms.length,"model")+" × ":""}${pPlural(f.pas.length,"passage")} × ${f.reps===1?"1 repeat":f.reps+" repeats"} = ${pPlural(n,"request")}. Run it from its page.">Add test</span></div>${mm}${cm}</div>`;
}
const newTx=ret=>({name:"",origin:"",src_lang:"en",tgt_lang:"ru",source:"",reference:"",label_source:"private",label_reference:"private",source_author:"",source_links:[],reference_author:"",reference_links:[],ret:ret||null});
function txBack(){const r=S.tx&&S.tx.ret;mdlClose(r?()=>{S.m=r;render()}:undefined)}
function addTextHTML(){
 const t=S.tx;
 const hd=l=>`<span class="mshd">${l}</span>`;
 const grow=(l,c,tip)=>`<div class="pgr"><span class="pgl" data-tip="${aq(tip)}">${l}</span><div class="pgc">${c}</div></div>`;
 const lab=(half,cur)=>hseg([["private","private","Only you see this half. The public export leaves it out."],["public","public","This half goes into the public export."]],cur,"txl").replace(/data-act="txl"/g,`data-act="txl" data-half="${half}"`);
 const meta=half=>`<div class="txm"><input class="inp txi txau" data-tx="${half}_author" value="${aq(t[half+"_author"])}" placeholder="${half==="source"?"Author":"Translator"} (optional)">`+t[half+"_links"].map((u,i)=>`<span class="txk"><input class="inp txi" data-txl="${half}" data-i="${i}" value="${aq(u)}" placeholder="https://"><span class="lkx" data-act="txlx" data-half="${half}" data-i="${i}" data-tip="Remove this link">${XIC}</span></span>`).join("")+`<span class="gb" data-act="txla" data-half="${half}" data-tip="Add a link about the ${half}, for example a page of the book or of the translation"><i class="gpl">+</i><span>Link</span></span></div>`;
 const card=(half,ph,tip)=>`<div class="pcd txc"><div class="pch"><span class="txh" data-tip="${aq(tip)}">${half==="source"?"Source":"Reference"}</span>${lab(half,t["label_"+half])}</div><div class="pbd"><textarea class="field pe txa" data-tx="${half}" placeholder="${ph}">${esc(t[half])}</textarea>${meta(half)}</div></div>`;
 const b=`<div class="msec">${hd("Text")}<div class="pg">`+
  grow("Name",`<input class="inp txi" data-tx="name" value="${aq(t.name)}">`,"Short name of the passage and of its text")+
  grow("Origin",`<input class="inp txi" data-tx="origin" value="${aq(t.origin)}" placeholder="optional">`,"Where the text comes from: a book, a link")+
  grow("Languages",`<input class="inp num" data-tx="src_lang" value="${aq(t.src_lang)}"><span class="dim">→</span><input class="inp num" data-tx="tgt_lang" value="${aq(t.tgt_lang)}">`,"Source language, then reference language")+`</div></div>`+
  `<div class="msec">${hd("Halves")}${card("source","Paste the source text","The text to translate. Private: only you see it, the public export leaves it out. Public: it goes into the export.")}`+
  `${card("reference","Paste the reference translation","The human translation the tests are compared with. Private: only you see it, the public export leaves it out. Public: it goes into the export.")}</div>`;
 const ok=t.name.trim()&&t.source.trim()&&t.reference.trim();
 return `<div class="mbk" data-act="mclose"></div><div class="modal nt2"><div class="mhd2"><span></span><span class="mtt">Add passage</span><span class="mhr">${MX("Close without adding")}</span></div><div class="mbd scr">${b}</div><div class="mfoot c"><span class="mpl main${ok?"":" off"}" data-act="${ok?"txadd":"nop"}" data-tip="${ok?"Save the passage. Its sentences are split and paired with the reference.":"A name, a source and a reference are needed"}">Add passage</span></div></div>`;
}
function deleteHTML(){
 const d=S.dl,what=d.ps?"passage "+esc(passTitle(passOf(d.ps))):"test "+esc(X.tests[d.test]?X.tests[d.test].name:"");
 return `<div class="mbk" data-act="mclose"></div><div class="modal dlg nt2"><div class="mhd2"><span></span><span class="mtt">Delete ${what}?</span><span class="mhr">${MX("Close without deleting")}</span></div><div class="mbd scr"><textarea class="field" data-dr="1" placeholder="Reason (optional)">${esc(d.reason)}</textarea></div><div class="mfoot c"><span class="mpl main" data-act="ddel" data-tip="${d.ps?"The passage leaves the list. No test uses it. A reason, if you write one, is kept with the record.":"The test leaves the list and the queue. A reason, if you write one, is kept with the record."}">Delete</span></div></div>`;
}
function mdlHTML(){
 if(S.stop)return stopHTML();
 if(S.pb)return probsHTML();
 if(S.dl)return deleteHTML();
 if(S.tx)return addTextHTML();
 if(S.m)return testFormHTML();
 return "";
}

/* ---- window actions */
async function addTest(){
 const f=S.m;if(!f||f.busy)return;
 /* check every model of the test first: nothing is saved while one of them is wrong */
 const prep=[];
 for(let i=0;i<f.arms.length;i++){
  const A=f.arms[i],ch=choiceOf(A.mk),tag=f.arms.length>1?"Model "+(i+1)+": ":"";
  if(!ch)return toast("Choose a model");
  const host=B.hosts.find(h=>h.id===ch.host),cs=collectSettings(A,host);
  if(cs.error)return toast(tag+cs.error);
  const lim={};let limBad=false;
  (LIMS[host.limit_kind]||[]).forEach(l=>{const v=numOrNull(A.lim[l[0]]);if(v!=null){if(isNaN(v)||v<0)limBad=true;else lim[l[0]]=v}});
  if(limBad)return toast(tag+"A limit must be a number");
  if(ch.custom&&!A.cm.trim())return toast(tag+"Write the model name");
  prep.push({A,ch,cs,lim});
 }
 if(!f.pas.length)return toast("Choose at least one passage");
 if(f.edit&&!f.ptext.trim())return toast("The new prompt is empty");
 if(!f.edit&&!f.prompt)return toast("Choose a prompt");
 f.busy=true;
 try{
  const arms=[];
  for(const p of prep){
   const ch=p.ch;let muid=ch.uid;
   if(!muid){
    const model=ch.custom?p.A.cm.trim():ch.model;
    const have=B.models.find(m=>m.host===ch.host&&m.model===model);
    if(have)muid=have.uid;
    else{
     const known=new Set(B.models.map(m=>m.uid));
     const j=await post("/api/model",{host:ch.host,model,name:model,limits:p.lim});
     if(!j)return;
     const nm=B.models.find(m=>!known.has(m.uid));if(!nm)return;muid=nm.uid;
    }
   }else{
    const old=JSON.stringify((X.models[muid]||ch).limits||{});
    if(JSON.stringify(p.lim)!==old&&!(Object.keys(p.lim).length===0&&old==="{}")){if(!await post("/api/model/limits",{uid:muid,limits:p.lim}))return}
   }
   arms.push({model:muid,settings:p.cs.settings});
  }
  let puid=f.prompt;
  if(f.edit){
   const known=new Set(B.prompts.map(p=>p.uid));
   const j=await post("/api/prompt",{text:f.ptext,from:f.prompt||undefined});
   if(!j)return;
   const np=B.prompts.find(p=>!known.has(p.uid));if(!np)return;puid=np.uid;
  }
  const known=new Set(B.tests.map(t=>t.uid));
  const goal=(f.goal||"").trim(),j=await post("/api/test",Object.assign({arms,prompt:puid,passages:f.pas,repeats:f.reps},goal?{goal}:{}));
  if(!j)return;
  const nt=B.tests.find(t=>!known.has(t.uid));
  f.done=true;draftDrop();
  mdlClose(()=>{if(nt){S.ps=null;S.test=nt.uid;resetReader();render()}});
 }finally{f.busy=false}
}
async function addText(){
 const t=S.tx;if(!t||t.busy)return;
 t.busy=true;
 try{
  const body={name:t.name.trim(),source:t.source,reference:t.reference,src_lang:t.src_lang.trim()||undefined,tgt_lang:t.tgt_lang.trim()||undefined,label_source:t.label_source,label_reference:t.label_reference,origin:t.origin.trim()};
  ["source","reference"].forEach(h=>{
   const au=t[h+"_author"].trim(),ls=t[h+"_links"].map(x=>x.trim()).filter(Boolean);
   if(au)body[h+"_author"]=au;if(ls.length)body[h+"_links"]=ls;
  });
  const known=new Set(B.passages.map(p=>p.uid));
  const j=await post("/api/passage/new",body);
  if(j){const r=t.ret,np=B.passages.find(p=>!known.has(p.uid));mdlClose(()=>{toast("Passage added");if(r){if(np&&!r.pas.includes(np.uid))r.pas=r.pas.concat(np.uid);S.m=r;render()}})}
 }finally{t.busy=false}
}

/* ---- the note card: one field of one test, saved when the text changes */
let NC=null,NCT=0;
function ncOpen(uid,k,el){
 const t=X.tests[uid];if(!t)return;
 ncClose(true);
 const c=document.createElement("div");c.id="ncard";
 c.innerHTML=`<textarea class="field" rows="4" ${RO()?"readonly":""} placeholder="${k==="goal"?"Goal":k==="comment"?"Comment":"Your note"}">${esc((t.notes||{})[k]||"")}</textarea>`;
 $("site").appendChild(c);
 const sr=$("site").getBoundingClientRect(),r=el.getBoundingClientRect();
 c.style.left=Math.max(8,Math.min(r.left-sr.left+r.width/2-c.offsetWidth/2,sr.width-c.offsetWidth-8))+"px";
 c.style.top=Math.min(r.bottom-sr.top+8,sr.height-c.offsetHeight-8)+"px";
 c.animate([{opacity:0,transform:"translateY(-4px)"},{opacity:1,transform:"none"}],{duration:220,easing:MEASE});
 const ta=c.firstChild;NC={uid,k,ta};
 if(!RO()){
  ta.addEventListener("input",()=>{clearTimeout(NCT);NCT=setTimeout(()=>ncSave(),500)});
  ta.focus();
 }
}
function ncSave(){
 clearTimeout(NCT);NCT=0;
 if(!NC||RO())return;
 const t=X.tests[NC.uid],v=NC.ta.value;
 if(t&&((t.notes||{})[NC.k]||"")!==v)post("/api/test/note",{uid:NC.uid,field:NC.k,text:v});
}
function ncClose(quick){
 ncSave();
 const c=$("ncard");NC=null;if(!c)return;
 if(quick){c.remove();return}
 c.animate([{opacity:1},{opacity:0}],{duration:160,fill:"forwards"}).onfinish=()=>c.remove();
}
document.addEventListener("mousedown",e=>{if(NC&&!e.target.closest("#ncard")&&!e.target.closest(".nt,.pnb,.gw"))ncClose()},true);

/* ---- the prompt card (tooltip with the full text) */
function pcardHTML(id){
 const p=X.prompts[id];if(!p)return "";
 const used=B.tests.filter(t=>t.prompt===id).length;
 return `<div class="pch"><b>${esc(p.name)}</b><span>${words(p.text)} words · used in ${used} test${used===1?"":"s"}</span></div><div class="pcb">${p.text.split("\n").map(x=>`<p>${esc(x)}</p>`).join("")}</div>`+(RO()?"":`<div class="pca"><span class="btn sm" data-act="newtestp" data-p="${id}">New test with this prompt</span></div>`);
}
