"use strict";
/* EvalHub page shell: state, API client, header, list, tooltips, motion.
   The experiment pages live in experiments/e0/. */
const $=id=>document.getElementById(id);
const esc=s=>String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;");
const aq=s=>String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/"/g,"&quot;");
const nf=n=>Number(n).toLocaleString("en-US");
const fmt=n=>Math.round(n).toLocaleString("en-US");
const words=s=>String(s).split(/\s+/).filter(x=>/[\p{L}\p{N}]/u.test(x)).length;
const pPlural=(n,w)=>n+" "+w+(n===1?"":"s");
const ord=n=>n+(n%100>=11&&n%100<=13?"th":["th","st","nd","rd"][n%10]||"th");
const MEASE="cubic-bezier(.2,.8,.2,1)",MOUT="cubic-bezier(.4,0,1,1)";
const hseg=(items,cur,act)=>`<div class="seg">${items.map(i=>`<span class="${i[0]===cur?"on":""}" data-act="${act}" data-v="${i[0]}"${i[2]?` data-tip="${aq(i[2])}"`:""}>${i[1]}</span>`).join("")}</div>`;
const FDI='<i class="fd t"></i><i class="fd b"></i>';
const fw=(h,c)=>'<div class="fw'+(c?" "+c:"")+'">'+h+FDI+"</div>";
const SVG={panel:'<svg viewBox="0 0 16 16" class="ln"><rect x="2" y="3" width="12" height="10" rx="2"/><path d="M6.2 3v10"/></svg>',
 tick:'<svg viewBox="0 0 16 16" class="ln"><path d="M3 8.5l3.2 3.2L13 4.8"/></svg>',
 tri:'<svg viewBox="0 0 16 16" class="ln"><path d="M8 2L14.5 13.5h-13z"/><path d="M8 6.5v3M8 11.6v.1"/></svg>'};
const NOTEI='<svg viewBox="0 0 12 12" class="i12"><path d="M2.5 1.5h5l2 2v7h-7z"/><path d="M4.3 5.5h3.4M4.3 7.6h2.4"/></svg>';
const BUB='<svg viewBox="0 0 12 12" class="i12"><path d="M2 2.5h8v5.2H6.2L3.6 9.8V7.7H2z"/></svg>';
const DLIC='<svg viewBox="0 0 16 16"><path d="M8 2.5v7.5M5 7.2l3 3 3-3M3 12.8h10"/></svg>';
const XIC='<svg viewBox="0 0 12 12" class="i12"><path d="M3 3l6 6M9 3l-6 6"/></svg>';
const CHV='<svg viewBox="0 0 12 12"><path d="M3 4.5l3 3 3-3"/></svg>';
const PLUS='<span class="plus" data-act="newtest" data-tip="New test"><svg viewBox="0 0 12 12"><path d="M6 2.5v7M2.5 6h7"/></svg></span>';
const IC={up:'<svg viewBox="0 0 12 12" class="i12"><path d="M6 10V2M2.8 5.2L6 2l3.2 3.2"/></svg>',
 down:'<svg viewBox="0 0 12 12" class="i12"><path d="M6 2v8M2.8 6.8L6 10l3.2-3.2"/></svg>'};
const top0=()=>$("body").getBoundingClientRect().top+6;

/* ---- mode: one flag. A static copy of the page sets data-static="1" on <html> and has bundle.json beside it. */
const STATIC=document.documentElement.dataset.static==="1";
const RO=()=>STATIC||!!(B&&B.readonly);

/* ---- next-step marks: "done once" flags live in localStorage; red goes off for good once the step was done */
const NXK="evalhub.next.";
const nxDone=k=>{try{return localStorage.getItem(NXK+k)==="1"}catch(x){return false}};
const nxSet=k=>{try{localStorage.setItem(NXK+k,"1")}catch(x){}};
/* red only on a screen without a problem, and only for a step not done yet */
const nxOn=k=>!RO()&&!nxDone(k)&&!(typeof problemsOf==="function"&&problemsOf().length);
function nxSync(){
 if(!B)return;
 if(B.texts.length)nxSet("text");
 if(B.passages.length)nxSet("passage");
 if(B.passages.some(p=>p.from))nxSet("cut");
 if(B.tests.some(t=>(t.state&&t.state!=="new")||(t.requests||[]).length))nxSet("run");
}

/* ---- client state (nothing of it is saved on the server) */
let B=null,X={};
const S={ps:null,test:null,seg:"got",tmode:"p",cmp:"ref",si:-1,cpos:0,rp:{},col:"auto",refc:false,dd:false,m:null,draft:null,pv:null,dl:null,sw:{},pc:{},scm:false,e0pk:{},stop:false,open:true,tx:null,follow:false,qh:null};

/* ---- API client */
let lastText="",down=false,pollT=0,pinging=false;
/* one live tab: a tab opened by EvalHub.bat tells the older tabs of the same server; they stop and say so.
   A tab reloaded by itself (newer code) does not claim, so it never takes over from the tab just opened. */
let passive=false;
const TABS=(!STATIC&&"BroadcastChannel" in window)?new BroadcastChannel("evalhub-tabs"):null;
function goPassive(){
 passive=true;clearTimeout(pollT);
 const b=$("ban");b.textContent="EvalHub is open in another tab. Close this one";b.dataset.tip="Or click here to use this tab instead";b.classList.add("on","tabs");
}
if(TABS){
 TABS.onmessage=e=>{if(e.data==="claim")goPassive()};
 let auto=false;try{auto=sessionStorage.getItem("evalhub.autoreload")==="1";sessionStorage.removeItem("evalhub.autoreload")}catch(x){}
 if(!auto)TABS.postMessage("claim");
 $("ban").addEventListener("click",()=>{if(passive)location.reload()});
}
function serverDown(){
 if(STATIC||passive)return;
 down=true;const b=$("ban");b.textContent="Server stopped. Start EvalHub.bat";b.classList.add("on");
}
function pageError(e){console.error(e);const b=$("ban");b.textContent="Page error: "+(e&&e.message||e)+". Reload the page";b.classList.add("on")}
function serverUp(){if(!down||passive)return;down=false;$("ban").classList.remove("on")}
function setBundle(text){
 if(text===lastText)return false;
 lastText=text;B=JSON.parse(text);
 const code=B.status&&B.status.code;
 if(code&&setBundle.code&&code!==setBundle.code){try{sessionStorage.setItem("evalhub.autoreload","1")}catch(x){}location.reload();return false}
 if(code)setBundle.code=code;
 if(typeof derive==="function")derive();
 return true;
}
async function getBundle(){
 try{
  const r=await fetch(STATIC?"bundle.json":"/api/bundle",{cache:"no-store"});
  var t=await r.text();serverUp();
 }catch(e){serverDown();return false}
 try{if(setBundle(t))render()}catch(e){pageError(e)}
 return true;
}
async function post(path,body){
 if(RO())return null;
 try{
  const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})});
  const t=await r.text();serverUp();
  let j;try{j=JSON.parse(t)}catch(e){toast("Bad answer ("+r.status+")");return null}
  if(!r.ok||j.error){toast(r.status===404&&j.error==="not found"?"The server runs older code: restart EvalHub":j.error||"Error "+r.status);return null}
  try{if(setBundle(t))render()}catch(e){pageError(e)}
  return j;
 }catch(e){serverDown();return null}
}
function busy(){const s=B&&B.status;return !!(s&&(s.running||(B.queue&&B.queue.length&&!s.paused)))}
const checking=()=>!!(B&&B.hosts&&B.hosts.some(h=>h.check&&h.check.state!=="idle"))
function livePoll(){
 clearTimeout(pollT);
 if(STATIC||passive)return;
 pollT=setTimeout(async()=>{if(!pinging&&!passive)await getBundle();livePoll()},busy()||checking()?2000:down?1500:6000);
}
async function pingLoop(){
 if(STATIC)return;
 setInterval(async()=>{if(passive)return;pinging=true;try{await post("/api/ping",{})}finally{pinging=false}},20000);
}
addEventListener("beforeunload",e=>{if(!STATIC&&busy()){e.preventDefault();e.returnValue=""}});

/* ---- toast, morph */
let UNDO=null;
function toast(t){UNDO=null;const o=$("toast");o.classList.remove("un");o.textContent=t;o.style.display="block";clearTimeout(toast.t);toast.t=setTimeout(()=>o.style.display="none",2600)}
/* a toast with Undo (also Ctrl+Z) for 8 s */
function undoToast(t,fn){
 const o=$("toast");o.classList.add("un");o.innerHTML=`<span>${esc(t)}</span><span class="tun" data-tip="Ctrl+Z">Undo</span>`;o.style.display="flex";
 UNDO=fn;clearTimeout(toast.t);toast.t=setTimeout(()=>{UNDO=null;o.style.display="none"},8000);
}
function runUndo(){const fn=UNDO;if(!fn)return false;UNDO=null;clearTimeout(toast.t);$("toast").style.display="none";fn();return true}
$("toast").addEventListener("click",e=>{if(e.target.closest(".tun"))runUndo()});
document.addEventListener("keydown",e=>{if(UNDO&&(e.ctrlKey||e.metaKey)&&e.code==="KeyZ"&&!(e.target.closest&&e.target.closest("input,textarea"))){e.preventDefault();runUndo()}});
function morph(a,b){
 if(a.nodeType!==b.nodeType||a.nodeName!==b.nodeName){a.replaceWith(b);fadeNew(b);return}
 if(a.nodeType===3){if(a.nodeValue!==b.nodeValue)a.nodeValue=b.nodeValue;return}
 if(a.nodeType!==1)return;
 for(const at of [...a.attributes])if(!b.hasAttribute(at.name))a.removeAttribute(at.name);
 for(const at of [...b.attributes])if(a.getAttribute(at.name)!==at.value)a.setAttribute(at.name,at.value);
 if((a.tagName==="INPUT"||a.tagName==="TEXTAREA")&&document.activeElement!==a){const v=a.tagName==="INPUT"?b.getAttribute("value")||"":b.textContent;if(a.value!==v)a.value=v}
 morphKids(a,b);
}
function morphKids(a,b){
 const ac=[...a.childNodes],bc=[...b.childNodes];
 bc.forEach((n,i)=>{if(i<ac.length)morph(ac[i],n);else{a.appendChild(n);fadeNew(n)}});
 for(let i=bc.length;i<ac.length;i++)ac[i].remove();
}
function fadeNew(n){if(n.nodeType===1)n.animate([{opacity:0},{opacity:1}],{duration:340,delay:60,easing:MEASE,fill:"backwards"})}
function setTipText(el,text){el.textContent="";let prev=null;String(text).split("<br>").forEach((s,i)=>{
 if(s.startsWith("- ")){const d=document.createElement("div");d.className="tb";d.textContent=s.slice(2);el.appendChild(d);prev="b";return}
 if(i&&prev!=="b")el.appendChild(document.createElement("br"));el.appendChild(document.createTextNode(s));prev="t"})}
function fixFn(){}

/* ---- header */
let LM="hidden",PEEK=false,peekT=0;
try{if(localStorage.getItem("evalhub.list")==="pinned")LM="pinned"}catch(x){}
/* a problem: {t: what is wrong, d: what to do, act/lab: a button that helps, if any} */
const HERR={MinuteLimit:"refuses requests for now: its per-minute limit is hit",Throttled:"refuses every request for now",
 DayLimit:"has used up its daily limit",InvalidKey:"does not accept the key",Unavailable:"does not answer",BadRequest:"rejects the request"};
function hostProblem(h){
 const m=/^(\w+): ?(.*)$/.exec(h.models_error||""),kind=m?m[1]:"",msg=m?m[2]:h.models_error;
 const what=HERR[kind]?h.title+" "+HERR[kind]:h.title+": "+msg;
 const d=kind==="InvalidKey"?"Check the key in the settings of the app ("+msg+"), then try again.":
  kind==="MinuteLimit"||kind==="Throttled"?"Wait a few minutes: the page asks again by itself every 2 minutes. If it stays, the key or its project is blocked: check it in "+h.title+".":
  kind==="DayLimit"?"Wait for the next day, or use another key.":"Try again later.";
 return {t:what+". Its model list is empty, so tests on it cannot be added or run.",d,act:"hretry",lab:"Try again"};
}
function problemsOf(){
 const out=[],st=B&&B.status;
 if(!B)return out;
 (B.problems||[]).forEach(p=>out.push({t:p}));
 if(st){
  (st.problems||[]).forEach(p=>out.push({t:p}));
  if(st.google_blocked_by_app)out.push({t:"Google refuses requests from this app. Sending to Google is stopped.",d:"Wait, then continue the queue."});
  if(st.paused&&st.paused_reason&&st.paused_reason!=="paused by you"&&st.paused_reason!=="stopping")out.push({t:"Paused: "+st.paused_reason,act:"qcont",lab:"Continue"});
 }
 B.hosts.forEach(h=>{if(h.models_error)out.push(hostProblem(h))});
 return out;
}
/* the dot on the list button shows only what is inside the list: tests with cut answers */
function tgInfo(){
 const cut=B?testList().filter(t=>t._&&t._.cut.length&&!t._.planned.length):[];
 return {cls:LM==="hidden"&&cut.length?"fail":"",tip:LM==="hidden"?"Show the list"+(cut.length?"<br>"+cut.map(t=>t.name).join(" · ")+": answers cut by the token limit":""):"Hide the list"};
}
function tgUpdate(){const t=$("tg");if(!t)return;const ti=tgInfo();t.dataset.tip=ti.tip;t.querySelector(".dot").className="dot "+ti.cls}
let RST=null; /* the code of the server being restarted: the page reloads once the server answers with another one */
function statusHTML(){
 if(!B||RO())return "";
 const st=B.status||{},pr=problemsOf(),h=[];
 if(st.google_pause_s>0)h.push(`<span class="hmk" data-tip="Sending to Google waits until the free quota is back">Google pause ${Math.ceil(st.google_pause_s/60)} min</span>`);
 if(st.not_pushed>0)h.push(`<span class="hmk" data-tip="Records saved on this computer that are not on the server yet. They go out on the next push.">${st.not_pushed} not pushed</span>`);
 if(RST&&st.code&&st.code!==RST){RST=null;setTimeout(()=>location.reload(),50)}
 if(st.code_stale)h.push(RST?`<span class="hmk" data-tip="The server stops after the request in flight and starts again with the new code. The page reloads by itself.">Restarting…</span>`:`<span class="hmk bad go" data-act="restart" data-tip="EvalHub was updated while it ran: the server still runs the older code, so some clicks fail.<br>Click: restart it. A request in flight finishes first, the queue stays paused.">Restart EvalHub</span>`);
 if(pr.length)h.push(`<span class="hmk bad go" data-act="probs" data-tip="Click: what is wrong and what to do">${pr.length===1?"1 problem":pr.length+" problems"}</span>`);
 h.push(`<span class="btn sm" data-act="stop" data-tip="Leave EvalHub: the server stops. When tests are running, you choose whether they go on.">Exit</span>`);
 return h.join("");
}
function probsHTML(){
 const pr=problemsOf();
 if(!pr.length){S.pb=false;return ""}
 const rows=pr.map(p=>`<div class="prb"><p class="prt">${esc(p.t)}</p>${p.d?`<p class="prd">${esc(p.d)}</p>`:""}${p.act?`<div class="pra"><span class="gb" data-act="${p.act}">${p.lab}</span></div>`:""}</div>`).join("");
 return `<div class="mbk" data-act="mclose"></div><div class="modal dlg nt2 pbm"><div class="mhd2"><span></span><span class="mtt">${pr.length===1?"1 problem":pr.length+" problems"}</span><span class="mhr"><span class="mx2" data-act="mclose" data-tip="Close">${XIC}</span></span></div><div class="mbd scr">${rows}</div></div>`;
}
/* while a host has no model list, ask it again every 2 minutes */
setInterval(()=>{if(B&&!RO()&&!document.hidden&&B.hosts.some(h=>h.models_error))post("/api/hosts/refresh",{})},120000);
function segHTML(){
 if(S.test!=null||S.ps)return "";
 return hseg([["wanted","What we wanted"],["got","What we got"]],S.seg,"seg");
}
function hdrHTML(){
 const ti=tgInfo();
 return `<div class="hl0"><span class="ic tgb" id="tg" data-act="tgl" data-tip="${ti.tip}">${SVG.panel}<i class="dot ${ti.cls}"></i></span></div><div id="hseg">${segHTML()}</div><div class="hst">${statusHTML()}</div>`;
}
function applyList(){
 const b=$("body"),h=LM==="hidden";
 b.classList.toggle("hid",h);b.classList.toggle("peek",h&&PEEK);tgUpdate();
 syncAxis();axisLoop(340);
}
let AXL=0;
function syncAxis(){
 const m=document.querySelector(".M"),hs=$("hseg"),site=$("site"),h0=document.querySelector("#hdr .hl0");if(!m||!hs)return;
 const s=site.getBoundingClientRect(),r=m.getBoundingClientRect();
 hs.style.left=(r.left-s.left)+"px";hs.style.width=r.width+"px";
 const sg=hs.firstElementChild;
 if(h0)h0.style.maxWidth=sg?Math.max(60,(r.left-s.left)+r.width/2-sg.offsetWidth/2-20)+"px":"";
}
function axisLoop(ms){cancelAnimationFrame(AXL);const t0=performance.now();const f=now=>{syncAxis();if(now-t0<ms)AXL=requestAnimationFrame(f)};AXL=requestAnimationFrame(f)}
addEventListener("resize",syncAxis);
function setPeek(v){if(PEEK===v)return;PEEK=v;applyList()}
function toggleList(){
 clearTimeout(peekT);peekT=0;
 /* unpinning leaves the list where it is, as the slid-in list: it goes only by the usual rule, when the pointer leaves it */
 if(LM==="pinned"){LM="hidden";PEEK=true;RV.sup=false;RV.src="unpin";RV.entered=true;RV.openT=performance.now();RV.closeAt=0}else{LM="pinned";PEEK=false}
 try{localStorage.setItem("evalhub.list",LM)}catch(x){}
 applyList();
 if(typeof colReflow==="function")colReflow();
}
/* ---- the list reveal while it is hidden: Zone + Aim with the owner's numbers (mock-up eval_v11, eval_reveal_v2).
   Zone: a strip at the left edge, as wide as RV.zoneW % of the list, narrowed at the top and the bottom and cut
   in front of the text and of the controls that must stay reachable: on each line its right edge is at most
   RV.share of the free room left of the content (owner 2026-12-14: a share of the free space, not fixed pixels),
   never under RV.floor px. Aim: a fast move to the left opens it early. */
const RV={zoneW:80,topFlat:40,topDrop:150,botEnd:65,botFlat:25,botRise:120,openDelay:60,closeDelay:100,share:.75,floor:12,minSpeed:900,lookahead:65,maxAngle:45,minDist:40,quickClose:300,LISTW:254,
 hdrW:56,sup:false,seen:false,pin:false,px:-1,py:-1,zoneSince:0,closeAt:0,openT:0,entered:false,src:"",last:performance.now(),dR:true,dB:true,dP:true,
 rects:[],free:[],coll:0,sct:0,scb:0,bands:new Float32Array(0),nb:0,poly:[],zy:[48,0]};
const rvOff=()=>!!(S&&(S.m||S.tx||S.dl||S.stop||S.pb||S.pv));
const RN=256,RX=new Float64Array(RN),RY=new Float64Array(RN),RT=new Float64Array(RN);let rh=0;
const siteL=()=>$("site").getBoundingClientRect().left;
document.addEventListener("mousemove",e=>{const L=siteL(),i=rh&255;RX[i]=e.clientX-L;RY[i]=e.clientY;RT[i]=performance.now();rh++;RV.px=e.clientX-L;RV.py=e.clientY;RV.pin=true;RV.seen=true},{passive:true});
document.documentElement.addEventListener("mouseleave",()=>{RV.pin=false});
document.documentElement.addEventListener("mouseenter",()=>{RV.pin=true});
const BH=8;
const rvSc=()=>document.querySelector(".M .sc");
function rvCache(){
 const sc=rvSc(),col=document.querySelector(".M .col");RV.rects=[];RV.free=[];if(!sc||!col)return;
 const st=sc.scrollTop,sr=sc.getBoundingClientRect(),L=siteL(),out=[];
 const w=document.createTreeWalker(col,NodeFilter.SHOW_TEXT,{acceptNode:n=>/\S/.test(n.nodeValue)?1:3});
 const rg=document.createRange();let n;
 while(n=w.nextNode()){rg.selectNodeContents(n);for(const r of rg.getClientRects()){if(r.width<1||r.height<1)continue;out.push([r.left-L,r.top+st,r.bottom+st])}}
 col.querySelectorAll(".tw,.card,.it,.ckp,.prow,.inp,.field,.cgx .cc,.cgx .cgh,.cgx .cgt").forEach(e=>{const r=e.getBoundingClientRect();out.push([r.left-L,r.top+st,r.bottom+st])});
 RV.rects=out;
 const cs=getComputedStyle(col);RV.coll=col.getBoundingClientRect().left-L+parseFloat(cs.paddingLeft);RV.sct=sr.top;RV.scb=sr.bottom;
 /* controls that must stay reachable: the zone is cut around them */
 document.querySelectorAll("[data-free],.fdet,#qp.show .qbox").forEach(e=>{const r=e.getBoundingClientRect();if(r.width)RV.free.push({l:r.left-L-12,r:r.right-L+12,t:r.top-12,b:r.bottom+12})});
}
function rvBands(){
 const sc=rvSc();if(!sc)return;const st=sc.scrollTop;RV.nb=Math.ceil(innerHeight/BH)+1;
 if(RV.bands.length!==RV.nb)RV.bands=new Float32Array(RV.nb);RV.bands.fill(Infinity);
 for(const r of RV.rects){let t=r[1]-st,b=r[2]-st;if(t<RV.sct)t=RV.sct;if(b>RV.scb)b=RV.scb;if(b<=t)continue;
  const b0=Math.max(0,Math.floor(t/BH)),b1=Math.min(RV.nb-1,Math.floor((b-.01)/BH));
  for(let i=b0;i<=b1;i++)if(r[0]<RV.bands[i])RV.bands[i]=r[0]}
}
const bandLeft=y=>{const i=Math.floor(y/BH);return i>=0&&i<RV.nb?RV.bands[i]:Infinity};
const rvFreeAt=(x,y)=>{let c=RV.coll;const b=bandLeft(y);if(b!==Infinity)c=b;return x<c};
const zoneW=()=>Math.round(RV.zoneW/100*RV.LISTW);
function shapeX(y,W,y0,y1){
 const tf=Math.min(RV.topFlat,W),bf=Math.min(RV.botFlat,W);
 const a=RV.topDrop>0?Math.min(1,(y-y0)/RV.topDrop):1,b=RV.botRise>0?Math.min(1,(y1-y)/RV.botRise):1;
 return Math.min(tf+a*(W-tf),bf+b*(W-bf));
}
function rEdge(y){const [y0,y1]=RV.zy;if(y<y0||y>=y1)return -1;if(y<48)return RV.hdrW;let r=shapeX(y,zoneW(),48,y1);const c=bandLeft(y);if(c!==Infinity)r=Math.min(r,Math.max(RV.floor,Math.round(c*RV.share)));return Math.max(0,r)}
function rvPoly(){
 /* the strip reaches up to the list button in the header: its icon is inside, and still clickable */
 const tg=$("tg");RV.hdrW=tg?Math.max(56,Math.round(tg.getBoundingClientRect().right-siteL()+14)):56;
 RV.zy=[0,innerHeight-RV.botEnd];const [y0,y1]=RV.zy,pts=[];
 if(y1>y0){for(let b=Math.floor(y0/BH);b*BH<y1;b++){const a=Math.max(b*BH,y0),c=Math.min(b*BH+BH,y1),r=rEdge((a+c)/2);pts.push([r,a],[r,c])}pts.push([0,y1],[0,y0])}
 RV.poly=pts;
}
function inPoly(x,y){
 const P=RV.poly;if(P.length<3||x<0)return false;x=Math.max(x,.01);let ins=false;
 for(let i=0,j=P.length-1;i<P.length;j=i++){const xi=P[i][0],yi=P[i][1],xj=P[j][0],yj=P[j][1];if((yi>y)!==(yj>y)&&x<(xj-xi)*(y-yi)/(yj-yi)+xi)ins=!ins}
 return ins;
}
const inFree=(x,y)=>RV.free.some(r=>x>=r.l&&x<=r.r&&y>=r.t&&y<=r.b);
function rvRefresh(){
 if(RV.dR){rvCache();RV.dR=false;RV.dB=true}
 if(RV.dB){rvBands();RV.dB=false;RV.dP=true}
 if(RV.dP){rvPoly();RV.dP=false}
}
addEventListener("resize",()=>{RV.dR=true});
document.addEventListener("scroll",()=>{RV.dB=true},true);
new MutationObserver(()=>{RV.dR=true}).observe($("site"),{childList:true,subtree:true});
const aim={vx:0,vy:0,px:0,py:0,ok:false};
function aimStep(now,dt){
 let rx=0,ry=0;
 if(rh>0){const n=rh-1;
  if(now-RT[n&255]<=80){let k=n;const lim=Math.max(0,rh-RN+1);while(k>lim&&now-RT[(k-1)&255]<=80)k--;
   const a=k&255,b=n&255,dtm=RT[b]-RT[a];
   if(n>k&&dtm>=6){rx=(RX[b]-RX[a])/dtm*1000;ry=(RY[b]-RY[a])/dtm*1000}else{rx=aim.vx;ry=aim.vy}}}
 const al=1-Math.exp(-dt/25);aim.vx+=(rx-aim.vx)*al;aim.vy+=(ry-aim.vy)*al;
 const sp=Math.hypot(aim.vx,aim.vy);
 aim.px=RV.px+aim.vx*RV.lookahead/1000;aim.py=RV.py+aim.vy*RV.lookahead/1000;
 let ok=false;
 if(RV.pin&&aim.vx<0&&sp>=RV.minSpeed&&rvFreeAt(RV.px,RV.py)){
  const ang=Math.atan2(Math.abs(aim.vy),-aim.vx)*57.29578;
  if(ang<=RV.maxAngle&&aim.px<=0&&aim.py>=RV.zy[0]&&aim.py<=RV.zy[1]&&!inFree(aim.px,aim.py)){
   let k=rh-1;const lim=Math.max(0,rh-RN+1);
   while(k>lim){const c=k&255,p=(k-1)&255;if(RT[c]-RT[p]>120||RX[p]<RX[c]-3)break;k--}
   const o=k&255;ok=Math.hypot(RV.px-RX[o],RV.py-RY[o])>=RV.minDist;
  }
 }
 aim.ok=ok;return ok;
}
function rvPeek(v,src){
 if(PEEK===v)return;
 if(v){RV.openT=performance.now();RV.entered=false;RV.src=src}
 setPeek(v);
}
function rvStep(now){
 const dt=Math.min(100,now-RV.last);RV.last=now;
 if(LM!=="hidden"||!B){RV.zoneSince=0;RV.closeAt=0;return}
 if(rvOff()){RV.zoneSince=0;RV.closeAt=0;if(PEEK)rvPeek(false);return}
 rvRefresh();
 const aimOk=aimStep(now,dt);
 const inZ=RV.pin&&RV.px>=0&&inPoly(RV.px,RV.py)&&!inFree(RV.px,RV.py);
 const inL=PEEK&&RV.pin&&RV.px>=0&&RV.px<=RV.LISTW&&RV.py>=48&&RV.py<=innerHeight-12;
 const tg=$("tg"),tr=tg?tg.getBoundingClientRect():null,L=siteL();
 const onTg=!!tr&&RV.pin&&RV.px+L>=tr.left-6&&RV.px+L<=tr.right+6&&RV.py>=tr.top-6&&RV.py<=tr.bottom+8;
 if(inL)RV.entered=true;
 if(RV.sup){if(!inZ&&!inL)RV.sup=false}
 if(!PEEK){
  if(!RV.sup){
   if(aimOk)rvPeek(true,"aim");
   else if(inZ){if(!RV.zoneSince)RV.zoneSince=now;if(now-RV.zoneSince>=RV.openDelay)rvPeek(true,"zone")}
   else RV.zoneSince=0;
  }
  RV.closeAt=0;
 }else{
  RV.zoneSince=0;
  if(!RV.seen)return;
  if(RV.src==="aim"&&!RV.entered&&now-RV.openT>=RV.quickClose&&!inL&&!inZ&&!onTg&&aim.vx>-150){RV.closeAt=0;rvPeek(false)}
  else{
   if(inL||inZ||onTg||aimOk)RV.closeAt=0;
   else{if(!RV.closeAt)RV.closeAt=now+RV.closeDelay;if(now>=RV.closeAt){RV.closeAt=0;rvPeek(false)}}
  }
 }
}
(function loop(now){requestAnimationFrame(loop);try{rvStep(now||performance.now())}catch(x){window.__rvErr=String(x&&x.stack||x)}})(performance.now());
/* a click on a list row while it is slid in closes it; it stays closed until the pointer leaves the zone */
document.addEventListener("click",e=>{if(PEEK&&LM==="hidden"&&e.target.closest&&e.target.closest("#L [data-act]")){RV.sup=true;setPeek(false)}});

/* ---- render: the live tree is morphed, so focus, scroll and tooltips stay */
function render(){
 if(!B)return;
 const hd=$("hdr"),nh=document.createElement("div");nh.innerHTML=hdrHTML();
 if(!hd.firstChild)hd.innerHTML=nh.innerHTML;else morphKids(hd,nh);
 $("site").classList.toggle("nsg",!segHTML());
 const Lh=$("L"),oi=$("Li");
 const li=document.createElement("div");li.id="Li";li.className="scr";li.innerHTML=left();
 if(!oi){Lh.innerHTML="";Lh.appendChild(li);Lh.insertAdjacentHTML("beforeend",FDI)}else morph(oi,li);
 const old=document.querySelector("#rest>.M"),tmp=document.createElement("div");tmp.innerHTML=main();const nw=tmp.querySelector(".M");
 const sc=$("msc"),st=sc?sc.scrollTop:0;
 if(!old)$("rest").innerHTML=tmp.innerHTML;else morph(old,nw);
 const n=$("msc");if(n)n.scrollTop=st;
 applyList();mdlRender();pvRender();qRender();draftSync();
 if(typeof afterRender==="function")afterRender();
}
function renderHard(){$("rest").innerHTML="";render()}
function mdlClose(after){
 const el=$("mdl"),m=el&&el.querySelector(".modal"),k=el&&el.querySelector(".mbk");
 let done=false;const fin=()=>{if(done)return;done=true;S.m=null;S.dl=null;S.stop=false;S.tx=null;S.pb=false;render();if(after)after()};
 if(!m){fin();return}setTimeout(fin,300);
 k.animate([{opacity:1},{opacity:0}],{duration:220,easing:MOUT,fill:"forwards"});
 m.animate([{opacity:1,transform:"translate(-50%,-50%)"},{opacity:0,transform:"translate(-50%,-49%) scale(.985)"}],{duration:220,easing:MOUT,fill:"forwards"}).onfinish=fin;
}
function mdlRender(){
 const el=$("mdl");if(!el)return;
 const h=mdlHTML(),m0=el.querySelector(".modal");
 if(!h){el.innerHTML="";el.classList.remove("on");return}
 el.classList.add("on");
 if(!m0){
  el.innerHTML=h;const m=el.querySelector(".modal");
  m.animate([{opacity:0,transform:"translate(-50%,-48%) scale(.985)"},{opacity:1,transform:"translate(-50%,-50%)"}],{duration:360,easing:MEASE});
  el.querySelector(".mbk").animate([{opacity:0},{opacity:1}],{duration:360,easing:MEASE});
  mdlPlace();return;
 }
 const hadMenu=!!m0.querySelector(".mdm");
 const tmp=document.createElement("div");tmp.innerHTML=h;
 const bd=m0.querySelector(".mbd"),st=bd?bd.scrollTop:0;
 morph(m0,tmp.querySelector(".modal"));
 if(bd)bd.scrollTop=st;
 mdlPlace();
 const mm=m0.querySelector(".mdm");
 if(mm&&!hadMenu)mm.animate([{opacity:0,transform:"translateY(-4px)"},{opacity:1,transform:"none"}],{duration:220,easing:MEASE});
}
function mdlPlace(){const m=document.querySelector("#mdl .modal .mdm"),t=document.querySelector("#mdl .mchp.op");if(!m||!t)return;const mr=t.closest(".modal").getBoundingClientRect(),r=t.getBoundingClientRect();m.style.left=Math.max(8,r.left-mr.left+r.width/2-m.offsetWidth/2)+"px";m.style.top=(r.bottom-mr.top+6)+"px"}
function ctxClose(){const m=$("ctxm");if(m)m.remove()}
function ctxMenu(x,y,items,above){
 ctxClose();thide();
 const m=document.createElement("div");m.id="ctxm";m.className="ddm";
 m.innerHTML=items.map(i=>i==="-"?'<span class="ddsep"></span>':`<span data-act="${i[0]}" data-id="${aq(i[1])}">${i[2]}</span>`).join("");
 $("site").appendChild(m);const sr=$("site").getBoundingClientRect();
 m.style.left=Math.max(4,Math.min(x-sr.left,sr.width-m.offsetWidth-8))+"px";m.style.top=Math.max(4,Math.min((above?y-m.offsetHeight-6:y)-sr.top,sr.height-m.offsetHeight-8))+"px";
 m.animate([{opacity:0,transform:"translateY(-4px)"},{opacity:1,transform:"none"}],{duration:220,easing:MEASE});
}
document.addEventListener("mousedown",e=>{if(!e.target.closest||!e.target.closest("#ctxm"))ctxClose()},true);
/* ---- the passage layer over the New test window: pushState when it opens, the Back button (popstate) closes it */
function pvOpen(uid){ctxClose();thide();S.pv={uid};try{history.pushState({pv:1},"")}catch(x){}render()}
function pvClose(){
 if(!S.pv)return;
 if(history.state&&history.state.pv){history.back();return}
 S.pv=null;render();
}
addEventListener("popstate",()=>{if(S.pv){S.pv=null;render()}});
function pvRender(){
 let el=$("pvl");
 if(!S.pv||!B||typeof pvHTML!=="function"){if(el)el.remove();return}
 const h=pvHTML();
 if(!h){if(el)el.remove();return}
 const tmp=document.createElement("div");tmp.id="pvl";tmp.innerHTML=h;
 if(!el){
  $("site").appendChild(tmp);
  tmp.querySelector(".modal").animate([{opacity:0,transform:"translate(-50%,-48%) scale(.985)"},{opacity:1,transform:"translate(-50%,-50%)"}],{duration:300,easing:MEASE});
  tmp.querySelector(".mbk").animate([{opacity:0},{opacity:1}],{duration:300,easing:MEASE});
  return;
 }
 const bd=el.querySelector(".mbd"),st=bd?bd.scrollTop:0;
 morphKids(el,tmp);
 const nb=el.querySelector(".mbd");if(nb)nb.scrollTop=st;
}
document.addEventListener("scroll",ctxClose,true);

/* ---- the stop dialog */
function stopAsk(){
 if(RO())return;
 if(!busy()){post("/api/stop",{mode:"pause_stop"}).then(()=>{toast("Stopping")});return}
 S.stop=true;render();
}
function stopHTML(){
 const MX=`<span class="mx2" data-act="mclose" data-tip="Cancel">${XIC}</span>`;
 return `<div class="mbk" data-act="mclose"></div><div class="modal dlg nt2"><div class="mhd2"><span></span><span class="mtt">Exit EvalHub</span><span class="mhr">${MX}</span></div><div class="mfoot c"><span class="mpl" data-act="stopbg" data-tip="Close this page. The tests that are queued go on, and the server stops when they are done.">Close page, keep running</span><span class="mpl main" data-act="stopnow" data-tip="Pause the queue, let the request in flight finish, then stop the server.">Pause and stop</span></div></div>`;
}
const TP={text:440,label:900,stop:34,mTrig:4,mTip:4,gap:6};
let tcur=null,tpend=null,tlx=-1,tly=-1;
const tgrow=(r,m)=>({l:r.left-m,t:r.top-m,r:r.right+m,b:r.bottom+m});
const tinR=(R,x,y)=>x>=R.l&&x<=R.r&&y>=R.t&&y<=R.b;
const tcross=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
function thull(pts){
 pts=pts.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
 const lo=[],up=[];
 for(const p of pts){while(lo.length>=2&&tcross(lo[lo.length-2],lo[lo.length-1],p)<=0)lo.pop();lo.push(p)}
 for(let i=pts.length-1;i>=0;i--){const p=pts[i];while(up.length>=2&&tcross(up[up.length-2],up[up.length-1],p)<=0)up.pop();up.push(p)}
 lo.pop();up.pop();return lo.concat(up);
}
function tinConvex(poly,x,y){let pos=0,neg=0;const p=[x,y];for(let i=0;i<poly.length;i++){const c=tcross(poly[i],poly[(i+1)%poly.length],p);if(c>0)pos++;else if(c<0)neg++;if(pos&&neg)return false}return true}
const tcorners=R=>[[R.l,R.t],[R.r,R.t],[R.r,R.b],[R.l,R.b]];
const trigOf=t=>{if(!t||!t.closest)return null;if(t.closest("#bar,#lp,#tip,#pcard,#selbar"))return null;const own=t.closest("sup.fn")||t.closest("[data-pcard]")||t.closest("[data-tip]");if(own&&!own.matches(".xr .bar"))return own;const row=t.closest("#L .xr");const m=row&&row.querySelector(".fl0[data-tip]");return m||own};
/* the zone of a list mark is its whole row */
const tzEl=el=>el.matches(".fl0")&&el.closest("#L .xr")||el;
function tkind(el){
 if(el.matches("sup.fn"))return "note";
 if(el.dataset&&el.dataset.pcard)return "pcard";
 if(!el.textContent.trim())return "icon";
 if(el.closest(".bt,.pr,.prose,.qtx,.ans,.q,.rtx")&&!el.closest("button"))return "text";
 return "label";
}
/* a tip of a rating bar under the reading goes below the pointer when nothing to read is there, so it covers no text */
function tbelowFree(el,x,y,w,h){
 const bar=el.closest(".cgx .pr1");if(!bar||y+h>innerHeight-8)return false;
 const R={l:x-4,r:x+w+4,t:y-2,b:y+h+4};
 for(const n of document.querySelectorAll(".cgx .pt,.cgx .pr1,.cgx textarea,.cgx .cgt,.cgx .cgh")){
  if(n===bar)continue;const q=n.getBoundingClientRect();
  if(q.width&&q.right>R.l&&q.left<R.r&&q.bottom>R.t&&q.top<R.b)return false;
 }
 return true;
}
function tlayout(){
 if(!tcur)return;
 const el=tcur.el;if(!el.isConnected){thide();return}
 const r=el.getBoundingClientRect(),g=TP.gap;let tr;
 if(tcur.kind==="note"){
  const w=tcur.w,c=tcur.card;c.classList.remove("up");fixFn(w);
  let cr=c.getBoundingClientRect();
  if(cr.bottom>innerHeight-8&&r.top-g-cr.height>=4){c.classList.add("up");cr=c.getBoundingClientRect()}
  tr=cr;
 }else if(tcur.kind==="pcard"){
  const c=tcur.card;c.style.display="block";
  const w=c.offsetWidth,h=c.offsetHeight;
  let y=r.top-h-g;if(y<top0())y=r.bottom+g;
  const sr=$("site").getBoundingClientRect();
  c.style.left=Math.max(sr.left+4,Math.min(r.left+r.width/2-w/2,sr.right-w-8))+"px";c.style.top=y+"px";tr=c.getBoundingClientRect();
 }else{
  const tip=$("tip");tip.style.display="block";
  const w=tip.offsetWidth,h=tip.offsetHeight,inHdr=!!el.closest("#hdr");
  let y=inHdr?r.bottom+g:r.top-h-g;if(y<top0()&&!inHdr)y=r.bottom+g;
  const sr=$("site").getBoundingClientRect(),x=Math.max(sr.left+4,Math.min(r.left+r.width/2-w/2,sr.right-w-8));
  /* a digit sits under the column map: its tooltip goes below it, else above the tiles, never over them */
  if(el.closest(".pd")){const mp=el.closest(".psc").querySelector(".pdr"),yb=r.bottom+g;
   if(!inHdr&&tbelowFree(el,x,yb,w,h))y=yb;else if(mp)y=mp.getBoundingClientRect().top-h-g}
  /* a dot whose column card is slid in: the tooltip goes below, so it does not cover the card's text */
  if(el.closest(".pdt")&&document.querySelector("#hvc.on"))y=r.bottom+g;
  tip.style.left=x+"px";tip.style.top=y+"px";tr=tip.getBoundingClientRect();
 }
 tcur.trig=tgrow(tzEl(el).getBoundingClientRect(),TP.mTrig);
 tcur.poly=tcur.kind==="note"||tcur.kind==="pcard"?thull(tcorners(tcur.trig).concat(tcorners(tgrow(tr,TP.mTip)))):null;
}
function tinZone(x,y){
 if(!tcur)return false;
 if(tcur.kind==="note"||tcur.kind==="pcard")return tcur.poly&&tinConvex(tcur.poly,x,y);
 return tinR(tcur.trig,x,y);
}
function tshow(el){
 tcancel();
 if(tcur&&tcur.el===el){tlayout();return}
 thide();
 const kind=tkind(el);
 if(kind==="note"){const w=el.closest(".fnw");if(!w)return;tcur={el,kind,w,card:w.querySelector(".fcard")};w.classList.add("show");const c=tcur.card;c.style.display="block";tlayout();c.style.display=""}
 else if(kind==="pcard"){const c=$("pcard");c.innerHTML=pcardHTML(el.dataset.pcard);c.classList.remove("open");tcur={el,kind,card:c};pairFit();tlayout()}
 else{tcur={el,kind};setTipText($("tip"),el.dataset.tip||"");tlayout()}
}
function pairFit(){const c=$("pcard");c.classList.toggle("wide",!!c.querySelector(".rcg"));const g=c.querySelector(".rcg");if(g){const o=[...g.querySelectorAll(".rct")].some(e=>e.scrollHeight>e.clientHeight+1);c.classList.toggle("clip",o)}}
document.addEventListener("mouseover",e=>{const x=e.target.closest&&e.target.closest("#pcard .rcx");if(x){const c=$("pcard");if(!c.classList.contains("open")){c.classList.add("open");tlayout()}}});
function thide(){
 if(tcur){if(tcur.kind==="note")tcur.w.classList.remove("show");else if(tcur.kind==="pcard")$("pcard").style.display="none";else $("tip").style.display="none"}
 tcur=null;
}
function tcancel(){if(tpend){clearTimeout(tpend.timer);tpend=null}}
/* the first element met on entering a rating block (the hover chain of the pair scale) waits the full 900 ms */
const tFirst=t=>typeof phFirst==="function"&&phFirst()&&!!t.closest(".pr1");
function tsched(t){
 const first=tFirst(t),kind=tkind(t),d=first?TP.label:kind==="icon"||tzEl(t)!==t?TP.stop:kind==="label"||kind==="pcard"?TP.label:TP.text;
 if(tpend&&tpend.el===t){if(tpend.first)return;if(kind==="icon"&&t===tzEl(t)){clearTimeout(tpend.timer);tpend.timer=setTimeout(fire,d)}return}
 tcancel();
 tpend={el:t,timer:setTimeout(fire,d),first};
 function fire(){const p=tpend;tpend=null;if(p&&p.el.isConnected&&tinR(tgrow(tzEl(p.el).getBoundingClientRect(),TP.mTrig),tlx,tly))tshow(p.el)}
}
document.addEventListener("mousemove",e=>{
 const x=e.clientX,y=e.clientY;tlx=x;tly=y;
 const t=trigOf(e.target);
 if(tcur){
  if(t&&t!==tcur.el){if(tFirst(t)){thide();tsched(t)}else tshow(t);return}
  if(!tinZone(x,y))thide();
  return;
 }
 if(t)tsched(t);
 else if(tpend&&!tinR(tgrow(tzEl(tpend.el).getBoundingClientRect(),TP.mTrig),x,y))tcancel();
},{passive:true});
document.documentElement.addEventListener("mouseleave",()=>{tcancel();thide()});
document.addEventListener("scroll",()=>{if(tcur){tlayout();if(!tinZone(tlx,tly))thide()}},true);
addEventListener("resize",()=>{if(tcur)tlayout()});
document.addEventListener("mousedown",e=>{tcancel();if(tcur&&tcur.kind!=="note"&&!(tcur.kind==="pcard"&&e.target.closest("#pcard")))thide()});
/* a trigger that is not clickable brightens only its own text or icon while the pointer is on it */
let tpoEl=null;
const tpoOk=el=>{const cs=getComputedStyle(el);if(cs.cursor!=="auto"&&cs.cursor!=="default")return false;
 if(cs.boxShadow!=="none"||!/rgba\(\d+, \d+, \d+, 0\)|transparent/.test(cs.backgroundColor))return false;
 for(const k of el.querySelectorAll("*")){const p=getComputedStyle(k).position;if(p==="fixed"||p==="absolute"&&cs.position==="static")return false}return true};
const tpoOff=()=>{const el=tpoEl;tpoEl=null;if(!el)return;el.classList.remove("tpo");el.classList.add("tpx");setTimeout(()=>{if(el!==tpoEl)el.classList.remove("tpx")},200)};
document.addEventListener("mouseover",e=>{let t=trigOf(e.target);if(t&&!t.contains(e.target))t=null;if(t===tpoEl)return;tpoOff();if(t&&tpoOk(t)){tpoEl=t;t.classList.remove("tpx");t.classList.add("tpo")}},{passive:true});
document.documentElement.addEventListener("mouseleave",tpoOff);
