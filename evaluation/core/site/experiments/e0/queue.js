"use strict";
/* E0: the queue panel (bottom right): a pill that opens into a card. The order lives on the server. */
const QROW=32,QHD=40,QFT=50,QW=300;
let qDragged=false,qFirst=true;
const qList=()=>(B&&B.queue||[]).filter(u=>X.tests[u]);
function qInit(){
 if($("qp"))return;
 $("site").insertAdjacentHTML("beforeend",'<div id="qp"><div class="qbox"><div class="qpl" data-act="qtog" data-tip="Tests waiting to run, in order. Click to open."></div><div class="qcd"><div class="qgrip"></div><div class="qhd"><b>Queue</b><span class="qch qad" data-act="qadd" data-tip="Add a test to the end of the queue"><svg viewBox="0 0 12 12"><path d="M6 2.5v7M2.5 6h7"/></svg></span><span class="qch" data-act="qtog" data-tip="Collapse">'+CHV+'</span></div><div class="qlist scr"></div><div class="qft"><span class="btn" data-act="qpall"></span></div></div></div></div>');
}
function qRowsHTML(){
 const st=B.status||{};
 return qList().map((u,k)=>{
  const t=X.tests[u],run=!!(st.running&&st.running.test===u),cut=t._.cut.length;
  return `<div class="qr${run?" run":""}" data-qi="${u}"><span class="ql" data-act="run" data-uid="${u}">${esc(t.name)}</span><span class="qd">${esc(promptOf(t).name)}${pk0(u)?" · "+esc(modelNames(t)):""}${run&&t._.total>1?` · <span data-tip="Request ${Math.min(t._.total,t._.done+1)} of ${t._.total} in this test">request ${Math.min(t._.total,t._.done+1)}/${t._.total}</span>`:""}</span>${cut?`<span class="lmk cut" data-tip="${pPlural(cut,"request")} hit the token limit and stop mid-text">${SVG.tri}</span>`:""}${k===0&&st.paused&&!run?'<span class="qz">paused</span>':""}<span class="qx" data-act="qrm" data-uid="${u}" data-tip="Take out of the queue">${XIC}</span>${run?`<span class="qpr"><i style="width:${t._.total?Math.round(t._.done/t._.total*100):0}%"></i></span>`:""}</div>`}).join("");
}
function qRender(){
 qInit();
 const p=$("qp");if(!p||!B)return;
 const L=qList(),n=L.length,show=n>=1&&!RO(),box=p.firstElementChild,st=B.status||{};
 if(show){
  box.querySelector(".qpl").textContent="Queue · "+n;
  const old=box.querySelector(".qlist"),nl=document.createElement("div");nl.className=old.className;nl.innerHTML=qRowsHTML();morph(old,nl);
  const pb=box.querySelector(".qft .btn");
  const txt=st.paused?"Continue":"Pause",tip=st.paused?"Start the queue again":"Stop after the request that is running; the order is kept";
  if(pb.textContent!==txt)pb.textContent=txt;pb.dataset.tip=tip;
 }
 if(qFirst){qFirst=false;p.classList.add("nt");p.classList.toggle("open",S.open&&show);qLayout();p.classList.toggle("show",show);void p.offsetHeight;setTimeout(()=>p.classList.remove("nt"),60);return}
 p.classList.toggle("show",show);p.classList.toggle("open",S.open&&show);qLayout();
}
function qLayout(){
 const p=$("qp");if(!p||!B||qList().length<1)return;const box=p.firstElementChild,sh=$("site").getBoundingClientRect().height;
 let H=32,W=112;
 if(S.open){W=QW;const hc=QHD+qList().length*QROW+8+QFT;H=S.qh?Math.min(Math.max(S.qh,120),sh-24):Math.min(hc,Math.max(120,sh*.5))}
 box.style.width=W+"px";box.style.height=H+"px";
}
addEventListener("resize",()=>qLayout());
function rowDrag(e,r){
 const rows=[...r.parentNode.querySelectorAll(".qr")],from=rows.indexOf(r),n=rows.length,y0=e.clientY,H=QROW;let on=false,to=from;
 const mv=ev=>{
  const dy=ev.clientY-y0;
  if(!on){if(Math.abs(dy)<4)return;on=true;qDragged=true;thide();r.classList.add("lift");rows.forEach(x=>{if(x!==r)x.style.transition="transform 150ms "+MEASE})}
  const c=Math.max(-from*H,Math.min((n-1-from)*H,dy));
  r.style.transform="translateY("+(c-1)+"px)";
  to=Math.max(0,Math.min(n-1,Math.round(from+c/H)));
  rows.forEach((x,j)=>{if(x===r)return;let s=0;if(from<to&&j>from&&j<=to)s=-H;else if(from>to&&j>=to&&j<from)s=H;x.style.transform=s?"translateY("+s+"px)":""});
 };
 const up=()=>{
  document.removeEventListener("mousemove",mv);document.removeEventListener("mouseup",up);
  if(!on)return;
  r.style.transition="transform 150ms "+MEASE;r.style.transform="translateY("+((to-from)*H-1)+"px)";
  setTimeout(()=>{
   rows.forEach(x=>{x.style.transition="none";x.style.transform="";x.classList.remove("lift")});
   if(to!==from){
    const ids=rows.map(x=>x.dataset.qi),moved=ids.splice(from,1)[0];ids.splice(to,0,moved);
    post("/api/queue/move",{test:moved,after:to===0?null:ids[to-1]});
   }
   rows.forEach(x=>{x.style.transition=""});
  },160);
 };
 document.addEventListener("mousemove",mv);document.addEventListener("mouseup",up);
}
document.addEventListener("mousedown",e=>{
 qDragged=false;
 if(RO()||e.button!==0||!e.target.closest)return;
 const g=e.target.closest("#qp .qgrip");
 if(g){
  e.preventDefault();thide();
  const box=$("qp").firstElementChild,y0=e.clientY,h0=box.offsetHeight,sh=$("site").getBoundingClientRect().height;box.classList.add("drag");
  const mv=ev=>{const H=Math.max(120,Math.min(sh-24,h0+(y0-ev.clientY)));box.style.height=H+"px";S.qh=H};
  const up=()=>{document.removeEventListener("mousemove",mv);document.removeEventListener("mouseup",up);box.classList.remove("drag")};
  document.addEventListener("mousemove",mv);document.addEventListener("mouseup",up);return;
 }
 const r=e.target.closest("#qp .qr");
 if(r&&!e.target.closest(".qx")){e.preventDefault();rowDrag(e,r)}
});
document.addEventListener("click",e=>{if(qDragged){e.stopPropagation();e.preventDefault();qDragged=false}},true);
