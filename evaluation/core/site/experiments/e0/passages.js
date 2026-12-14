"use strict";
/* E0: texts and passages. A passage is a set of source sentences of one version of a text. */
const TKI='<svg class="tk" viewBox="0 0 12 12"><path d="M2.5 6.3l2.3 2.3 4.7-5"/></svg><svg class="dh" viewBox="0 0 12 12"><path d="M3 6h6"/></svg>';
const PENI='<svg viewBox="0 0 12 12" class="i12"><path d="M2 10l.5-2.4 5.9-5.9a1 1 0 011.4 0l.6.6a1 1 0 010 1.4L4.5 9.5 2 10zM7.3 2.8l1.9 1.9"/></svg>';
const sidKey=id=>{const m=SID.exec(id);return m?[+m[1],+m[2]]:[0,0]};
const sidCmp=(a,b)=>{const x=sidKey(a),y=sidKey(b);return x[0]-y[0]||x[1]-y[1]};
const passUsed=p=>B.tests.filter(t=>(t.passages||[]).includes(p.uid)).length;
function passCount(ids){const ps=new Set(ids.map(i=>sidKey(i)[0]));return {paras:ps.size,n:ids.length}}
function textOf(uid){return X.texts[uid]||null}
function textVer(t){return t?(t.versions[String(t.version)]||null):null}
/* the name of a new version: the base name plus the next version number ("A", "A2", "A3") */
function nextPassName(from){
 const base=from?passOf(from).name.replace(/\d+$/,""):null;
 if(base==null)return null;
 let n=1;
 B.passages.forEach(p=>{if(p.name.replace(/\d+$/,"")===base){const m=/(\d+)$/.exec(p.name);n=Math.max(n,m?+m[1]:1)}});
 return base+(n+1);
}
function psInit(o){
 const par=o.from?X.passages[o.from]:o.edit?X.passages[o.edit]:null,tx=par?par.text:(o.text||(B.texts[0]&&B.texts[0].uid)||null);
 return {v:"new",uid:o.uid,from:o.from||null,edit:o.edit||null,cut:!!o.cut,text:tx,tv:(o.edit||o.cut)&&par?par.text_v:null,ids:par&&!o.cut?par.sentences.slice():[],title:par?par.title||"":"",auto:!(par&&par.title),last:null,lastP:null,ret:o.ret||null};
}
/* the sentences a pick screen offers: all of the text version, or only those of the passage a part is cut from */
const psAllow=s=>s&&s.cut&&X.passages[s.from]?new Set(X.passages[s.from].sentences):null;
const psCapOk=()=>!!(S.ps&&S.ps.ids.length&&S.ps.text);
/* the text version a window works on: an edited passage keeps the version it was cut from */
function psVerOf(s){const tx=textOf(s.text);return tx?(s.tv?tx.versions[String(s.tv)]||null:textVer(tx)):null}
/* "1, 3, 4, 5" -> "1, 3–5" */
function numRuns(a){const out=[];a.slice().sort((x,y)=>x-y).forEach(n=>{const l=out[out.length-1];if(l&&l[1]===n-1)l[1]=n;else out.push([n,n])});return out.map(r=>r[0]===r[1]?""+r[0]:r[0]+"–"+r[1]).join(", ")}
/* the name a new passage gets from what is chosen: "<text name> · ¶1–2, ¶4 s1–2" */
function psAutoName(s){
 const tx=textOf(s.text),ver=psVerOf(s);if(!tx||!s.ids.length)return "";
 const by=new Map();s.ids.forEach(id=>{const k=sidKey(id);if(!by.has(k[0]))by.set(k[0],[]);by.get(k[0]).push(k[1])});
 const parts=[];let run=null;
 [...by.keys()].sort((a,b)=>a-b).forEach(pn=>{
  const n=ver&&ver.split&&ver.split.source[pn-1]?ver.split.source[pn-1].length:0,got=by.get(pn);
  if(n>0&&got.length===n){if(run&&run[1]===pn-1)run[1]=pn;else{run=[pn,pn];parts.push(run)}}
  else{run=null;parts.push("¶"+pn+" s"+numRuns(got))}
 });
 return tx.name+" · "+parts.map(x=>typeof x==="string"?x:x[0]===x[1]?"¶"+x[0]:"¶"+x[0]+"–"+x[1]).join(", ");
}

/* A target is what a click picks: one source sentence together with its reference sentence, or a whole paragraph
   (a paragraph whose sentences do not pair one to one), or a matched group of several sentences. Both halves of a target carry the same data-tg. */
function psRows(tx,ver,sel,ed,allow){
 if(!ver||!ver.split)return `<p class="prose" style="text-align:center">This text version has no sentence split</p>`;
 const sp=ver.split,rows=[];
 sp.source.forEach((ss,i)=>{
  const pn=i+1,all=ss.map((_,j)=>"p"+pn+".s"+(j+1)),ids=allow?all.filter(x=>allow.has(x)):all;
  if(!ids.length)return;
  const c=ids.filter(id=>sel.has(id)).length,st=c===0?"":c===ids.length?" all":" part";
  const pr=ver.pairs.find(x=>x.p===pn),whole=!pr||pr.pairs==="whole",rf=sp.reference[i]||[];
  const sn=(t,idl,tg,w)=>`<span class="sn${idl.every(x=>sel.has(x))?" in":""}" data-tg="${tg}" data-ids="${idl.join(" ")}"${w?' data-w="1"':""}>${esc(t)}</span>`;
  /* a whole paragraph is one target (one span per side); a paired paragraph has one target per pair or group */
  let left,right;
  if(whole){
   left=sn(ss.join(" "),ids,"p"+pn,1);
   right=rf.length?sn(rf.join(" "),ids,"p"+pn,1):"";
  }else{
   const tg=pr.pairs.map(x=>({x,idl:(x.ids||[x.id]).filter(i=>!allow||allow.has(i))})).filter(o=>o.idl.length);
   left=tg.map(o=>sn(o.x.source,o.idl,o.x.id)).join(" ");
   right=tg.map(o=>sn(o.x.reference,o.idl,o.x.id)).join(" ");
  }
  const gut=ed?`<span class="pgut" data-act="psp" data-p="${pn}" data-tip="Paragraph ${pn}: click to pick or drop all of it. Shift-click picks a range of paragraphs.<br>Click a sentence to pick it together with its reference sentence."><i class="pbx">${TKI}</i></span>`:`<span class="pgut" data-tip="Paragraph ${pn} of the text">${pn}</span>`;
  /* the pencil: only on a pick screen, only where the code could not pair the sentences (whole) or the user matched them by hand */
  const vn=Object.keys(tx&&tx.versions||{}).find(k=>tx.versions[k]===ver),hand=((tx&&tx.align&&tx.align[vn]||{})[pn]||[]).length>0;
  const pen=ed&&!RO()&&vn&&ss.length&&rf.length&&(hand||(whole&&ss.length!==rf.length))?`<span class="pgpen${hand?" on":""}" data-act="mmopen" data-p="${pn}" data-tip="Match sentences by hand">${PENI}</span>`:"";
  rows.push(`<div class="prow${st}" data-p="${pn}"><div class="pgw">${gut}${pen}</div><div class="pl"><p class="pt">${left}</p></div><div class="pc"><p class="pt">${right}</p></div></div>`);
 });
 return rows.join("");
}
const psReader=(tx,ver,sel,ed,allow)=>`<div class="rd${ed?" ed":""}"><div class="chd"><span></span><span data-tip="The text to translate">Source</span><span data-tip="The human translation. Tests are compared with it.">Reference</span></div>${psRows(tx,ver,sel,ed,allow)}</div>`;
function psMeta(tx,c,u,noSrc){
 return (noSrc?"":`<span data-tip="Where the text comes from">${esc(tx?tx.name:"")}${tx&&tx.origin?" · "+esc(tx.origin):""}</span>`)+`<span data-tip="Paragraphs that have a chosen sentence"><b>${c.paras}</b> ${c.paras===1?"paragraph":"paragraphs"}</span><span data-tip="Chosen sentences. A test sends these."><b>${c.n}</b> ${c.n===1?"sentence":"sentences"}</span>`+(u!=null?`<span data-tip="Tests that were made on this passage"><b>${u}</b> ${u===1?"test":"tests"}</span>`:"");
}
const SCI='<svg viewBox="0 0 12 12" class="i12"><circle cx="3" cy="9.2" r="1.6"/><circle cx="9" cy="9.2" r="1.6"/><path d="M4.2 7.9L9.4 1.6M7.8 7.9L2.6 1.6"/></svg>';
const TRI='<svg viewBox="0 0 12 12" class="i12"><path d="M2.3 3.4h7.4M4.7 3.4V2.2h2.6v1.2M3.5 3.4l.4 6.2h4.2l.4-6.2"/></svg>';
const LKI='<svg viewBox="0 0 12 12" class="i12"><path d="M5 7l2-2M4.7 5.1L3.6 6.2a1.7 1.7 0 002.4 2.4l1.1-1.1M7.3 6.9l1.1-1.1A1.7 1.7 0 006 3.4L4.9 4.5"/></svg>';
const pidTag=p=>passDup(p)?`<span class="pid" data-tip="Version ${aq(p.name)}${p.from&&X.passages[p.from]?", made from "+aq(X.passages[p.from].name):""}">${esc(p.name)}</span>`:"";
const webUrl=u=>/^https?:\/\//i.test(u);
/* author and links of one half of a text: a small line, the links open in a new tab */
function metaHalf(tx,half){
 const au=(tx[half+"_author"]||"").trim(),ls=(tx[half+"_links"]||[]).filter(x=>x&&x.trim()),w=half==="source"?"Source":"Reference";
 if(!au&&!ls.length)return "";
 const lk=ls.map(u=>webUrl(u)?`<a class="lkb" href="${aq(u)}" target="_blank" rel="noopener noreferrer" data-act="nop" data-tip="${aq(u)}<br>Opens in a new tab">${LKI}</a>`:`<span class="lkb" data-tip="${aq(u)}">${LKI}</span>`).join("");
 return `<span class="aw" data-tip="${w==="Source"?"Author of the source":"Author of the reference translation"}">${w}${au?" · "+esc(au):""}</span>${lk}`;
}
const metaLine=tx=>{if(!tx)return "";const h=["source","reference"].map(x=>metaHalf(tx,x)).filter(Boolean).join('<i class="aws"></i>');return h?`<div class="au">${h}</div>`:""};
function psList(){
 if(!B.passages.length)return "";
 const th=(x,tip,c)=>`<th class="${c||""}">${x?`<span data-tip="${aq(tip)}">${x}</span>`:""}</th>`;
 const L=B.passages.filter(p=>!p.retired).concat(B.passages.filter(p=>p.retired));
 const ro=RO();
 const rows=L.map(p=>{
  const c=passCount(p.sentences),u=passUsed(p),tx=textOf(p.text),rt=p.retired?` data-tip="Retired: hidden in the New test window. It is kept because ${pPlural(u,"test")} used it."`:"";
  const ren=!ro&&S.ren===p.uid;
  const ttl=ren?`<input class="inp rni" data-ren="${p.uid}" value="${aq(S.renv==null?passTitle(p):S.renv)}">`:ro?`<span${rt}>${esc(passTitle(p))}</span>`:`<span class="rnt" data-act="psren" data-uid="${p.uid}"${rt||' data-tip="Click to rename"'}>${esc(passTitle(p))}</span>`;
  const act=ro?"":`<td class="ra"><div class="mc"><span class="rai" data-act="pscut" data-uid="${p.uid}" data-tip="Take part of this passage as a new one">${SCI}</span>${u?"":`<span class="rai" data-act="psdel" data-uid="${p.uid}" data-tip="Delete this passage. No test uses it.">${TRI}</span>`}</div></td>`;
  return `<tr class="go2${p.retired?" dm0":""}" data-act="psview" data-uid="${p.uid}"><td class="zk"><div class="mc">${ttl}${pidTag(p)}</div></td><td class="zt2"><div class="mc">${esc(tx?tx.name:"")}${metaLine(tx)}</div></td><td class="zr"><div class="mc">${c.paras}</div></td><td class="zr"><div class="mc">${c.n}</div></td><td class="zr"><div class="mc">${u}</div></td>${act}</tr>`}).join("");
 return `<div class="gtt">Passages</div><div class="tw e0t sm"><div class="ts"><table class="lt zt"><thead><tr>`+
  th("Passage","Title of the passage. Click it to rename.","zk")+th("Text","The text the sentences come from, with its author and links")+th("Paragraphs","Paragraphs that have a chosen sentence","zr")+th("Sentences","Chosen sentences. A test sends these.","zr")+th("Used in","Tests made on this passage","zr")+(ro?"":th("","",""))+
  `</tr></thead><tbody>${rows}</tbody></table></div></div>`;
}
/* the label of each half of a text: private stays on this computer, public goes into the export */
function txLabels(tx){
 if(!tx||RO())return "";
 const one=(half,w)=>`<span class="tlb"><span class="tlt">${w}</span>`+hseg([["private","private","Only you see this half. The public export leaves it out."],["public","public","This half goes into the public export."]],tx["label_"+half],"tlabel").replace(/data-act="tlabel"/g,`data-act="tlabel" data-text="${tx.uid}" data-half="${half}"`)+`</span>`;
 return `<div class="psl">${one("source","Source")}${one("reference","Reference")}</div>`;
}
function psView(){
 const p=X.passages[S.ps.uid];if(!p)return "";
 const c=passCount(p.sentences),u=passUsed(p),tx=textOf(p.text),ver=tx&&tx.versions[String(p.text_v)],T=esc(passTitle(p));
 let act="";
 if(!RO()){
  if(p.retired)act+=`<span class="gb" data-act="psrest" data-uid="${p.uid}" data-tip="Show ${aq(passTitle(p))} again in the New test window">Restore</span>`;
  if(u){if(!p.retired)act+=`<span class="gb" data-act="psret" data-uid="${p.uid}" data-tip="Hide ${aq(passTitle(p))} in the New test window. The ${pPlural(u,"test")} that used it keep it.">Retire</span>`}
  else act+=`<span class="gb" data-act="psedit" data-uid="${p.uid}" data-tip="Change the title or the chosen sentences. Possible while no test uses it.">Edit</span><span class="gb" data-act="psdel" data-uid="${p.uid}" data-tip="No test uses it, so it can be removed for good">Delete</span>`;
 }
 return `<div class="psh"><div class="gtt">${T}${pidTag(p)}${p.retired?`<span class="qw" data-tip="Retired: hidden in the New test window. It is kept because ${pPlural(u,"test")} used it.">retired</span>`:""}</div><div class="psm">${psMeta(tx,c,u)}</div>${txLabels(tx)}${metaLine(tx)}<div class="psa">${act}</div></div>`+psReader(tx,ver,new Set(p.sentences),false);
}
/* the read-only reader as a layer over the New test window */
function pvHTML(){
 if(S.pv&&S.pv.mm)return mmHTML();
 const p=S.pv&&X.passages[S.pv.uid];if(!p)return "";
 const c=passCount(p.sentences),tx=textOf(p.text),ver=tx&&tx.versions[String(p.text_v)];
 return `<div class="mbk" data-act="pvclose"></div><div class="modal nt2 pvm"><div class="mhd2"><span></span><span class="mtt">${esc(passTitle(p))}${pidTag(p)}</span><span class="mhr"><span class="mx2" data-act="pvclose" data-tip="Close. Esc or the Back button of the mouse closes it too.">${XIC}</span></span></div><div class="mbd scr"><div class="psh"><div class="psm">${psMeta(tx,c,null)}</div></div>${psReader(tx,ver,new Set(p.sentences),false)}</div></div>`;
}
function psNew(){
 const s=S.ps,tx=textOf(s.text),ver=psVerOf(s),c=passCount(s.ids);
 if(s.cut){const par=X.passages[s.from];return `<div class="psh"><div class="gtt">${esc(par?passTitle(par):"")}</div><div class="psm" id="pcn">${psMeta(tx,c,null,true)}</div></div>`+psReader(tx,ver,new Set(s.ids),true,psAllow(s))}
 return `<div class="psh"><div class="psn"><input class="inp pnm" data-pn="1" placeholder="Passage name" value="${aq(s.title)}"></div><div class="psm" id="pcn">${psMeta(tx,c,null)}</div></div>`+psReader(tx,ver,new Set(s.ids),true);
}
function e0Pass(){return S.ps.v==="view"?psView():S.ps.v==="new"?psNew():psList()}
function psCap(){
 const s=S.ps;
 if(s.v==="list"){
  return `<span class="fdet${B.passages.length?"":nxOn("text")?" nx":""}" data-act="addtext" data-tip="Paste a source text and its reference translation as a new passage">Add passage</span>`;
 }
 if(s.v==="view")return X.passages[s.uid]?`<span class="fdet" data-act="psfrom" data-uid="${s.uid}" data-tip="Start a new version of ${aq(passTitle(X.passages[s.uid]))}: pick other sentences. This one and its tests stay as they are.">New version</span>`:"";
 const ok=psCapOk();
 return `<span class="fdet${ok?(nxOn(s.cut?"cut":"passage")?" nx":""):" off"}" data-act="${ok?"pssave":"nop"}" data-tip="${ok?"Save the chosen sentences as a passage":"Pick at least one sentence"}">${s.cut?"Save as new passage":"Save passage"}</span>`;
}
/* picks change in place: classes flip (they transition), the counts and the capsule follow */
function psPaint(){
 const s=S.ps;if(!s||s.v!=="new")return;
 const sel=new Set(s.ids);
 document.querySelectorAll(".rd .sn[data-ids]").forEach(x=>x.classList.toggle("in",x.dataset.ids.split(" ").every(i=>sel.has(i))));
 document.querySelectorAll(".rd .prow").forEach(r=>{
  const ids=[...new Set([...r.querySelectorAll(".pl .sn[data-ids]")].flatMap(x=>x.dataset.ids.split(" ")))],c=ids.filter(i=>sel.has(i)).length;
  r.classList.toggle("all",ids.length>0&&c===ids.length);r.classList.toggle("part",c>0&&c<ids.length);
 });
 const c=passCount(s.ids),box=$("pcn");
 if(box){const old=box.textContent,nw=psMeta(textOf(s.text),c,null,!!s.cut);box.innerHTML=nw;if(box.textContent!==old)box.querySelectorAll("b").forEach(b=>b.animate([{opacity:.3},{opacity:1}],{duration:220,easing:MEASE}))}
 if(s.auto){s.title=psAutoName(s);const inp=document.querySelector(".pnm");if(inp&&inp.value!==s.title)inp.value=s.title}
 const cp=document.querySelector(".M>.fdet");
 if(cp){const ok=psCapOk();cp.classList.toggle("off",!ok);cp.classList.toggle("nx",ok&&nxOn(s.cut?"cut":"passage"));cp.dataset.act=ok?"pssave":"nop";cp.dataset.tip=ok?"Save the chosen sentences as a passage":"Pick at least one sentence"}
}
let PSBUSY=false;
function psGo(fn){
 if(PSBUSY)return;
 const els=[document.querySelector("#msc .col"),document.querySelector(".M>.fdet")].filter(Boolean);
 let fin=false;const done=()=>{if(fin)return;fin=true;PSBUSY=false;S.ren=null;S.renv=null;els.forEach(x=>x.getAnimations().forEach(a=>a.cancel()));fn();render();
  const n=document.querySelector("#msc .col"),f=document.querySelector(".M>.fdet");
  if(n)n.animate([{opacity:0,transform:"translateY(8px)"},{opacity:1,transform:"none"}],{duration:360,easing:MEASE});
  if(f)f.animate([{opacity:0},{opacity:1}],{duration:300,delay:60,easing:MEASE,fill:"backwards"})};
 if(!els.length){done();return}
 PSBUSY=true;
 els.forEach(x=>x.animate([{opacity:1},{opacity:0}],{duration:150,easing:MOUT,fill:"forwards"}));setTimeout(done,160);
}
function psBack(){
 const s=S.ps;if(!s)return;
 if(s.v==="list")return psGo(()=>{S.ps=null});
 if(s.ret)return psGo(()=>{S.m=s.ret;S.ps=null});
 if(s.v==="new"&&s.cut)return psGo(()=>{S.ps={v:"list"}});
 if(s.v==="new"&&(s.edit||s.from))return psGo(()=>{S.ps={v:"view",uid:s.edit||s.from}});
 psGo(()=>{S.ps={v:"list"}});
}
function psSelect(ids,on){const set=new Set(S.ps.ids);ids.forEach(x=>on?set.add(x):set.delete(x));S.ps.ids=[...set].sort(sidCmp)}
function idsOfPara(pn){const ver=psVerOf(S.ps);return ver&&ver.split&&ver.split.source[pn-1]?ver.split.source[pn-1].map((_,j)=>"p"+pn+".s"+(j+1)):[]}
function psAct(a,d,ev){
 if(mmAct(a,d))return true;
 if(a==="pslist"){psGo(()=>{S.test=null;S.m=null;S.ps={v:"list"}});return true}
 if(a==="back"&&S.ps){psBack();return true}
 if(a==="psview"){psGo(()=>{S.ps={v:"view",uid:d.uid}});return true}
 if(a==="pscut"){psGo(()=>{S.ps=psInit({from:d.uid,cut:true})});return true}
 if(a==="psren"){S.ren=d.uid;S.renv=null;render();const x=document.querySelector(".rni");if(x){x.focus();x.select()}return true}
  if(a==="psedit"){psGo(()=>{S.ps=psInit({edit:d.uid})});return true}
 if(a==="psfrom"){ctxClose();const ret=d.win?S.m:null,go=()=>psGo(()=>{S.ps=psInit({from:d.uid,ret});S.test=null});if(d.win)mdlClose(go);else go();return true}
 if(a==="pcview"){pvOpen(d.uid);return true}
 if(a==="pvclose"){pvClose();return true}
  if(a==="psret"||a==="pcret"){ctxClose();post("/api/passage/retire",{uid:d.uid}).then(j=>{if(j){if(a==="pcret"&&S.m)S.m.pas=S.m.pas.filter(x=>x!==d.uid);toast("Retired "+passTitle(passOf(d.uid)))}});return true}
 if(a==="psrest"){post("/api/passage/restore",{uid:d.uid}).then(j=>{if(j)toast("Restored "+passTitle(passOf(d.uid)))});return true}
 if(a==="psdel"){S.dl={ps:d.uid,reason:""};render();setTimeout(()=>{const x=document.querySelector("#mdl textarea");if(x)x.focus()},380);return true}
 if(a==="pssave"){
  const s=S.ps;if(!psCapOk())return true;
  if(s.cut){
   const known=new Set(B.passages.map(p=>p.uid));
   post("/api/passage/cut",{from:s.from,sentences:s.ids}).then(j=>{
    if(!j)return;
    const np=B.passages.find(p=>!known.has(p.uid));
    psGo(()=>{S.ps={v:"list"}});toast("Saved passage "+(np?passTitle(np):""));
   });
   return true;
  }
  const title=s.title.trim()||psAutoName(s);
  if(s.edit){
   post("/api/passage/edit",{uid:s.edit,title,sentences:s.ids}).then(j=>{if(!j)return;psGo(()=>{S.ps={v:"view",uid:s.edit}});toast("Saved passage")});
   return true;
  }
  const body={text:s.text,sentences:s.ids,title};
  if(s.from){body.from=s.from;const nm=nextPassName(s.from);if(nm)body.name=nm}
  const known=new Set(B.passages.map(p=>p.uid));
  post("/api/passage",body).then(j=>{
   if(!j)return;
   const np=B.passages.find(p=>!known.has(p.uid));
   const r=s.ret;
   if(r&&np)psGo(()=>{r.pas=r.pas.concat(np.uid);S.m=r;S.ps=null});
   else psGo(()=>{S.ps=np?{v:"view",uid:np.uid}:{v:"list"}});
   toast("Saved passage "+(np?passTitle(np):""));
  });
  return true}
 if(a==="psp"&&S.ps&&S.ps.v==="new"){
  const pn=+d.p,all=idsOfPara(pn),sel=new Set(S.ps.ids),full=all.every(x=>sel.has(x));
  if(ev&&ev.shiftKey&&S.ps.lastP!=null){const a0=Math.min(S.ps.lastP,pn),b0=Math.max(S.ps.lastP,pn);let ids=[];for(let k=a0;k<=b0;k++)ids=ids.concat(idsOfPara(k));psSelect(ids,true)}else psSelect(all,!full);
  S.ps.lastP=pn;S.ps.last=all[0];psPaint();return true}
 if(a==="tlabel"){post("/api/text/label",{text:d.text,half:d.half,label:d.v});return true}
 return false;
}
function allIds(){const ver=psVerOf(S.ps);let ids=[];if(ver&&ver.split)ver.split.source.forEach((_,i)=>{ids=ids.concat(idsOfPara(i+1))});return ids}

/* ---- picking by target. The pointer decides, not the spans under it: a point in a line gap, or between two
   sentences of one target, belongs to the nearest sentence, so the light does not flicker and a click always lands. */
const HV={tg:null,x:-1,y:-1,near:14,keep:26};
function hvDist(x,y,el){
 let d=1e9;
 for(const r of el.getClientRects()){
  const dx=x<r.left?r.left-x:x>r.right?x-r.right:0,dy=y<r.top?r.top-y:y>r.bottom?y-r.bottom:0;
  d=Math.min(d,Math.hypot(dx,dy));
 }
 return d;
}
/* the target nearest to the point inside the column under it: {tg,d} or null; col=false when the point is between the columns */
function hvNearest(x,y){
 const at=document.elementFromPoint(x,y),row=at&&at.closest&&at.closest(".rd.ed .prow");
 if(!row)return {row:false};
 const col=at.closest(".pl,.pc");
 if(!col)return {row:true,col:false};
 let best=null;
 col.querySelectorAll(".sn[data-tg]").forEach(sp=>{const d=hvDist(x,y,sp);if(!best||d<best.d)best={tg:sp.dataset.tg,d}});
 return {row:true,col:true,best};
}
function hvSet(tg){
 if(tg===HV.tg)return;
 document.querySelectorAll(".rd .sn.hv").forEach(x=>x.classList.remove("hv"));
 HV.tg=tg;
 const rd=document.querySelector(".rd.ed");if(rd)rd.classList.toggle("hvt",!!tg);
 if(tg)document.querySelectorAll('.rd.ed .sn[data-tg="'+tg+'"]').forEach(x=>x.classList.add("hv"));
}
function hvCalc(x,y,hover){
 const n=hvNearest(x,y);
 if(!n.row)return null;
 if(!n.col)return hover?HV.tg:null;
 const b=n.best;if(!b)return null;
 if(b.d<=HV.near)return b.tg;
 if(hover&&HV.tg&&b.tg===HV.tg&&b.d<=HV.keep)return HV.tg;
 return null;
}
function hvMove(x,y){HV.x=x;HV.y=y;if(!S.ps||S.ps.v!=="new"){if(HV.tg)hvSet(null);return}hvSet(hvCalc(x,y,true))}
document.addEventListener("mousemove",e=>hvMove(e.clientX,e.clientY),{passive:true});
document.documentElement.addEventListener("mouseleave",()=>hvSet(null));
document.addEventListener("scroll",()=>{if(HV.x>=0)hvMove(HV.x,HV.y)},true);
function hvReapply(){const t=HV.tg;HV.tg=null;if(S.ps&&S.ps.v==="new"&&t)hvSet(t);else hvSet(null)}
function psPick(tg,ev){
 const sp=document.querySelector('.rd.ed .sn[data-tg="'+tg+'"]');if(!sp)return;
 const ids=sp.dataset.ids.split(" "),sel=new Set(S.ps.ids),full=ids.every(x=>sel.has(x));
 if(ev&&ev.shiftKey&&S.ps.last){
  const all=allIds(),ix=[all.indexOf(S.ps.last),all.indexOf(ids[0]),all.indexOf(ids[ids.length-1])].filter(i=>i>=0);
  psSelect(all.slice(Math.min.apply(null,ix),Math.max.apply(null,ix)+1),true);
 }else psSelect(ids,!full);
 S.ps.last=ids[0];psPaint();
}
document.addEventListener("click",e=>{
 if(!B||!S.ps||S.ps.v!=="new"||!e.target.closest||e.target.closest("[data-act]"))return;
 if(!e.target.closest(".rd.ed"))return;
 const tg=hvCalc(e.clientX,e.clientY,false);
 if(tg){hvSet(tg);psPick(tg,e)}
});


/* ---- matching sentences by hand: a window over the page (it uses the layer of the read-only passage window).
   S.pv.mm = {text, v, p, a, b}: a / b = the selected run [first, last] of unmatched sentences (1-based) of the source / reference. */
function mmOpen(pn){
 const s=S.ps,tx=s&&textOf(s.text);if(!tx)return;
 const v=s.tv||tx.version;
 ctxClose();thide();S.pv={mm:{text:s.text,v:String(v),p:pn,a:null,b:null,busy:false}};
 try{history.pushState({pv:1},"")}catch(x){}render();
}
function mmData(){
 const m=S.pv&&S.pv.mm,tx=m&&X.texts[m.text],ver=tx&&tx.versions&&tx.versions[m.v],sp=ver&&ver.split;
 if(!sp||!sp.source[m.p-1]||!sp.reference[m.p-1])return null;
 const groups=(((tx.align||{})[m.v]||{})[m.p]||[]).slice().sort((x,y)=>x.src[0]-y.src[0]);
 const ma=new Set(),mb=new Set();
 groups.forEach(g=>{for(let i=g.src[0];i<=g.src[1];i++)ma.add(i);for(let i=g.ref[0];i<=g.ref[1];i++)mb.add(i)});
 return {m,tx,src:sp.source[m.p-1],ref:sp.reference[m.p-1],groups,ma,mb};
}
/* does a live grade, rank or comparison of any test rest on a sentence of the group? (the server checks the same and has the last word) */
function mmRated(d,g){
 const ids=new Set();for(let i=g.src[0];i<=g.src[1];i++)ids.add("p"+d.m.p+".s"+i);
 return B.tests.some(t=>{
  const mine=uid=>{const r=t.requests.find(x=>x.uid===uid),p=r&&X.passages[r.passage];return !!p&&p.text===d.m.text&&String(p.text_v)===d.m.v};
  return (t.grades||[]).some(x=>x.unit==="s"&&ids.has(x.anchor)&&(x.grade!=null||x.rank)&&mine(x.request))
   ||(t.comparisons||[]).some(x=>x.unit==="s"&&ids.has(x.anchor)&&x.score!=null&&mine(x.a));
 });
}
function mmSide(list,matched,sel,side){
 return list.map((t,k)=>{
  const i=k+1;
  if(matched.has(i))return `<span class="ms dm">${esc(t)}</span>`;
  return `<span class="ms${sel&&i>=sel[0]&&i<=sel[1]?" on":""}" data-act="mmsel" data-side="${side}" data-i="${i}">${esc(t)}</span>`;
 }).join(" ");
}
function mmHTML(){
 const d=mmData();if(!d)return "";
 const m=d.m,done=d.ma.size===d.src.length&&d.mb.size===d.ref.length,on=!!(m.a&&m.b);
 const rows=d.groups.map(g=>{
  const rated=mmRated(d,g),tip=rated?"This pair is rated in a test, so it stays":"Take this pair apart";
  return `<div class="mmr" data-g="${g.uid}"><p class="pt">${esc(d.src.slice(g.src[0]-1,g.src[1]).join(" "))}</p><p class="pt">${esc(d.ref.slice(g.ref[0]-1,g.ref[1]).join(" "))}</p><span class="mmu${rated?" rt":""}" data-act="${rated?"nop":"mmundo"}" data-uid="${g.uid}" data-tip="${aq(tip)}">Undo</span></div>`;
 }).join("");
 return `<div class="mbk" data-act="pvclose"></div><div class="modal nt2 pvm mmm"><div class="mhd2"><span></span><span class="mtt">Match sentences</span><span class="mhr"><span class="mx2" data-act="pvclose" data-tip="Close. Esc or the Back button of the mouse closes it too.">${XIC}</span></span></div>`
  +`<div class="mbd scr"><div class="mmw${done?" done":""}"><div class="chd"><span data-tip="The text to translate">Source</span><span data-tip="The human translation. Tests are compared with it.">Reference</span></div>`
  +`<div class="mmt"><p class="pt">${mmSide(d.src,d.ma,m.a,"a")}</p><p class="pt">${mmSide(d.ref,d.mb,m.b,"b")}</p></div>`
  +`<div class="mmg"><span class="mpl main nx${on?" on":""}" data-act="${on?"mmgo":"nop"}">Match</span></div>`
  +`<div class="mml">${rows}</div></div></div></div>`;
}
/* a click on sentence i of one side: extends the run by one at either end, drops a selected end, else starts a new run */
function mmClick(sel,i){
 if(!sel)return [i,i];
 const [lo,hi]=sel;
 if(i>=lo&&i<=hi){
  if(lo===hi)return null;
  if(i===lo)return [lo+1,hi];
  if(i===hi)return [lo,hi-1];
  return [i,i];
 }
 if(i===lo-1)return [i,hi];
 if(i===hi+1)return [lo,i];
 return [i,i];
}
function mmAct(a,d){
 if(a==="mmopen"){mmOpen(+d.p);return true}
 if(!S.pv||!S.pv.mm)return false;
 const m=S.pv.mm;
 if(a==="mmsel"){const k=d.side==="a"?"a":"b";m[k]=mmClick(m[k],+d.i);render();return true}
 if(a==="mmgo"){
  if(!m.a||!m.b||m.busy)return true;
  m.busy=true;
  post("/api/align",{text:m.text,version:+m.v,p:m.p,src:m.a,ref:m.b}).then(j=>{m.busy=false;if(j){m.a=null;m.b=null}if(S.pv&&S.pv.mm===m)render()});
  return true;
 }
 if(a==="mmundo"){post("/api/align/undo",{uid:d.uid}).then(()=>{if(S.pv&&S.pv.mm===m)render()});return true}
 return false;
}
